"""Offline recording-to-feedback tests. No API keys or model downloads required."""

import json
import sys
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import imageio_ffmpeg
import pytest
import requests
from agno.models.together import Together
from fastapi.testclient import TestClient
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

import main
from agents.feedback_agent import Scores
from agents.tools import voice_analysis_tool as voice

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
TRANSCRIPT = "Practice makes presentations clearer."
SCORES = dict(
    content_organization=4,
    delivery_vocal_quality=3,
    body_language_eye_contact=5,
    audience_engagement=4,
    language_clarity=4,
)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TOGETHER_API_KEY", "offline-key")
    monkeypatch.setenv("TOGETHER_MODEL", "offline-model")
    monkeypatch.delenv("SPEECH_EXPRESSIONS", raising=False)
    with TestClient(main.app) as client:
        yield client


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("video") / "sample.mp4"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=160x120:r=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440",
            "-t",
            "2",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )
    return path.read_bytes()


def open_ui(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND))
    return AppTest.from_file(str(FRONTEND / "Home.py"), default_timeout=180).run()


def test_recording_to_feedback(client, monkeypatch, clip):
    calls = []
    content = {"grammar_corrections": [], "filler_words": {}, "suggestions": ["Open with a story."]}
    feedback = {
        "scores": SCORES,
        "interpretation": "Developing",
        "feedback_summary": "Your opening is clear.",
        "strengths": ["Clear opening"],
        "weaknesses": ["Pace"],
        "suggestions": ["Pause after the first sentence."],
    }

    def respond(request):
        body = json.loads(request.content)
        calls.append(body)
        answer = content if len(calls) == 1 else feedback
        return httpx.Response(
            200,
            json={
                "id": "offline",
                "object": "chat.completion",
                "model": "offline-model",
                "created": 1,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(answer)},
                    }
                ],
            },
        )

    def post(url, *, files, timeout):
        assert url.endswith("/analyze") and files["video"][1] == clip
        response = client.post("/analyze", files=files)
        assert response.status_code == 200, response.text
        return SimpleNamespace(ok=True, json=response.json)

    model = SimpleNamespace(transcribe=lambda _: ([SimpleNamespace(text=TRANSCRIPT)], None))
    monkeypatch.setattr(voice, "load_whisper_model", lambda: model)
    monkeypatch.setattr(requests, "post", post)
    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        client_params = Together._get_client_params
        monkeypatch.setattr(
            Together,
            "_get_client_params",
            lambda self: {
                **client_params(self),
                "http_client": transport,
            },
        )
        ui = open_ui(monkeypatch)
        ui.file_uploader[0].upload("talk.mp4", clip, "video/mp4").run()
        ui.button[0].click().run()
        assert not ui.exception and not ui.error
        assert ui.text[0].value == TRANSCRIPT
        assert len(calls) == 2
        assert all(call["model"] == "offline-model" for call in calls)
        assert TRANSCRIPT in str(calls[0]["messages"])
        assert "Open with a story." in str(calls[1]["messages"])
        assert "speech.mp4" not in str(calls)
        assert (
            ui.session_state["response"]["feedback_response"]["scores"]["body_language_eye_contact"]
            is None
        )
        ui.switch_page("pages/1 - Feedback.py").run()
        assert not ui.exception
        assert "Your opening is clear." in ui.info[0].value
        assert any("15/20" in item.value for item in ui.markdown)


def test_feedback_before_upload(monkeypatch):
    ui = open_ui(monkeypatch).switch_page("pages/1 - Feedback.py").run()
    assert not ui.exception
    assert "Upload" in ui.info[0].value


def test_upload_checks(client, monkeypatch):
    assert client.post("/analyze", json={"video_url": "file.mp4"}).status_code == 422
    assert client.post("/analyze", files={"video": ("file.txt", b"abc")}).status_code == 415
    assert client.post("/analyze", files={"video": ("file.mp4", b"")}).status_code == 422
    monkeypatch.setattr(main, "MAX_UPLOAD", 2)
    assert client.post("/analyze", files={"video": ("file.mp4", b"abc")}).status_code == 413
    monkeypatch.delenv("TOGETHER_API_KEY")
    assert client.post("/analyze", files={"video": ("file.mp4", b"a")}).status_code == 503


def test_cleanup_after_provider_failure(client, monkeypatch):
    paths = []

    def fail(path):
        paths.append(Path(path))
        assert Path(path).read_bytes() == b"fixture"
        raise RuntimeError("private transcript")

    monkeypatch.setattr(main, "analyze_recording", fail)
    response = client.post("/analyze", files={"video": ("../../name.mp4", b"fixture")})
    assert response.status_code == 502
    assert "private transcript" not in response.text
    assert paths and not paths[0].exists()


@pytest.mark.parametrize("bad", [0, 6, "5", True])
def test_out_of_range_or_invalid_score_is_rejected(bad):
    with pytest.raises(ValidationError):
        Scores(**{**SCORES, "language_clarity": bad})


def test_silent_clip_stops_before_review(client, clip, monkeypatch):
    model = SimpleNamespace(transcribe=lambda _: ([], None))
    monkeypatch.setattr(voice, "load_whisper_model", lambda: model)
    response = client.post("/analyze", files={"video": ("silent.mp4", clip)})
    assert response.status_code == 422
    assert "No speech" in response.json()["detail"]


def test_invalid_video(client):
    response = client.post("/analyze", files={"video": ("broken.mp4", b"corrupt")})
    assert response.status_code == 422


def test_optional_expression_sampling(client, tmp_path, clip, monkeypatch):
    from agents.tools import facial_expression_tool as vision

    path = tmp_path / "recording.mp4"
    path.write_bytes(clip)
    detector = SimpleNamespace(
        empty=lambda: False, detectMultiScale=lambda *a, **k: [(0, 0, 40, 40)]
    )
    expression = SimpleNamespace(analyze=lambda *a, **k: [{"dominant_emotion": "happy"}])
    monkeypatch.setattr(vision.cv2, "CascadeClassifier", lambda _: detector)
    monkeypatch.setenv("SPEECH_EXPRESSIONS", "1")
    monkeypatch.setitem(sys.modules, "deepface", SimpleNamespace(DeepFace=expression))
    data = vision.analyze_facial_expressions(str(path))
    assert data["sampled_frames"] == data["visible_frames"] == 2
    assert [item["timestamp"] for item in data["emotion_timeline"]] == [0, 1]


def test_provider_timeout_does_not_leave_old_feedback(monkeypatch, clip):
    def timeout(*args, **kwargs):
        raise requests.Timeout()

    monkeypatch.setattr(requests, "post", timeout)
    ui = open_ui(monkeypatch)
    ui.file_uploader[0].upload("talk.mp4", clip, "video/mp4").run()
    ui.session_state["response"] = {"old": True}
    ui.button[0].click().run()
    assert not ui.exception
    assert "timed out" in ui.error[0].value
    assert "response" not in ui.session_state
