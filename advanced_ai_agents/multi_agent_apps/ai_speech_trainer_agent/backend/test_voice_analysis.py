import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
import soundfile

from agents.tools import voice_analysis_tool as voice


@pytest.fixture
def audio_file(tmp_path):
    path = tmp_path / "speech.wav"
    path.write_bytes(b"audio")
    return path


def test_model_load_failure_reaches_the_caller(monkeypatch, audio_file):
    def unavailable(*args, **kwargs):
        raise RuntimeError("model is unavailable")

    monkeypatch.setattr(voice, "WhisperModel", unavailable)
    with pytest.raises(RuntimeError, match="model is unavailable"):
        voice.transcribe_audio(str(audio_file))


def test_lazy_transcription_failure_is_not_speech(monkeypatch, audio_file):
    def segments():
        yield SimpleNamespace(text="partial speech")
        raise RuntimeError("decoder failed")

    model = SimpleNamespace(transcribe=lambda _: (segments(), None))
    monkeypatch.setattr(voice, "load_whisper_model", lambda: model)
    with pytest.raises(RuntimeError, match="decoder failed"):
        voice.transcribe_audio(str(audio_file))


def test_missing_audio_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        voice.transcribe_audio(str(tmp_path / "missing.wav"))


def test_silence_has_no_transcribed_words(monkeypatch, audio_file):
    model = SimpleNamespace(transcribe=lambda _: (iter([]), None))
    monkeypatch.setattr(voice, "load_whisper_model", lambda: model)
    assert voice.transcribe_audio(str(audio_file)) == ""


def stub_audio_metrics(monkeypatch, duration):
    monkeypatch.setattr(voice.librosa, "load", lambda *a, **k: (np.ones(16), 16000))
    monkeypatch.setattr(voice.librosa, "get_duration", lambda **k: duration)
    monkeypatch.setattr(
        voice.librosa, "pyin",
        lambda *a, **k: (np.array([np.nan, 200.0]), np.array([False, True]), None),
    )
    monkeypatch.setattr(voice.librosa.feature, "rms", lambda **k: np.array([[0.5, 0.5]]))


def test_silent_recording_reports_zero_speech_rate(monkeypatch, audio_file):
    model = SimpleNamespace(transcribe=lambda _: (iter([]), None))
    monkeypatch.setattr(voice, "load_whisper_model", lambda: model)
    stub_audio_metrics(monkeypatch, 60.0)
    result = json.loads(voice.analyze_voice_attributes.entrypoint(str(audio_file)))
    assert result["transcription"] == ""
    assert float(result["speech_rate_wpm"]) == 0.0
    assert float(result["pitch_variation"]) == 0.0
    assert audio_file.exists()


def test_successful_transcription_preserves_pace(monkeypatch, audio_file):
    model = SimpleNamespace(transcribe=lambda _: (iter([
        SimpleNamespace(text=" one two "), SimpleNamespace(text="three four ")
    ]), None))
    monkeypatch.setattr(voice, "load_whisper_model", lambda: model)
    soundfile.write(audio_file, np.sin(2 * np.pi * 440 * np.arange(32000) / 16000), 16000)
    result = json.loads(voice.analyze_voice_attributes.entrypoint(str(audio_file)))
    assert result["transcription"].split() == ["one", "two", "three", "four"]
    assert float(result["speech_rate_wpm"]) == 120.0
    assert float(result["pitch_variation"]) < 2.0  # The test tone is steady.
    assert audio_file.exists()


@pytest.mark.parametrize("duration", [0.0, float("nan"), float("inf")])
def test_invalid_duration_does_not_produce_metrics(monkeypatch, audio_file, duration):
    monkeypatch.setattr(voice, "transcribe_audio", lambda _: "one two")
    stub_audio_metrics(monkeypatch, duration)
    with pytest.raises(ValueError, match="duration"):
        voice.analyze_voice_attributes.entrypoint(str(audio_file))


@pytest.mark.parametrize("failure_stage", ["extraction", "transcription"])
def test_video_temporary_audio_is_removed_after_failure(monkeypatch, tmp_path, failure_stage):
    monkeypatch.setattr(voice.tempfile, "tempdir", str(tmp_path))
    stub_audio_metrics(monkeypatch, 2.0)
    extracted = []

    def extract(video_path, audio_path):
        from pathlib import Path
        path = Path(audio_path)
        path.write_bytes(b"partial audio")
        extracted.append(path)
        if failure_stage == "extraction":
            raise RuntimeError("extraction failed")
        return audio_path

    def transcribe(audio_path):
        raise RuntimeError("transcription failed")

    monkeypatch.setattr(voice, "extract_audio_from_video", extract)
    monkeypatch.setattr(voice, "transcribe_audio", transcribe)
    with pytest.raises(RuntimeError, match=f"{failure_stage} failed"):
        voice.analyze_voice_attributes.entrypoint(str(tmp_path / "speech.mp4"))
    assert extracted
    assert all(not path.exists() for path in extracted)


def test_video_clip_is_closed_when_audio_write_fails(monkeypatch, tmp_path):
    video = MagicMock()
    video.duration = 2.0
    video.__enter__.return_value = video
    video.audio.write_audiofile.side_effect = RuntimeError("encoder failed")
    monkeypatch.setattr(voice, "VideoFileClip", lambda _: video)
    with pytest.raises(RuntimeError, match="encoder failed"):
        voice.extract_audio_from_video("speech.mp4", str(tmp_path / "speech.mp3"))
    assert video.__exit__.called or video.close.called
