"""Upload/playback regressions with real ffmpeg, Chroma, and FastAPI routes."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from google import genai
from PIL import Image

from video_store import VideoStore


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                     "ffmpeg and ffprobe are required")
class VideoUploadTests(unittest.TestCase):
    def setUp(self):
        self.reject_embeddings = False
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous = os.getcwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, previous)
        transport = httpx.MockTransport(self.embed)
        model_client = genai.Client(api_key="test-key", http_options={
            "client_args": {"transport": transport, "trust_env": False},
            "async_client_args": {"transport": transport, "trust_env": False},
        })
        self.addCleanup(model_client.close)
        spec = importlib.util.spec_from_file_location(
            "video_upload_server", Path(__file__).with_name("server.py")
        )
        self.server = importlib.util.module_from_spec(spec)
        with patch("video_store.genai.Client", return_value=model_client):
            store = VideoStore(str(Path(directory.name) / "chroma"))
        # Chroma caches clients by path, so each server fixture needs its own
        # absolute database path rather than the production relative default.
        with patch("video_store.VideoStore", return_value=store):
            spec.loader.exec_module(self.server)
        self.client = TestClient(self.server.app)
        self.addCleanup(self.client.close)

    def embed(self, request):
        if self.reject_embeddings:
            return httpx.Response(400, json={"error": {"message": "embedding quota exhausted"}})
        vectors = []
        for entry in json.loads(request.content)["requests"]:
            encoded = entry["content"]["parts"][0]["inline_data"]["data"]
            with Image.open(io.BytesIO(base64.urlsafe_b64decode(encoded))) as image:
                vectors.append({"values": [float(image.getpixel((0, 0))[0]), 1.0]})
        return httpx.Response(200, json={"embeddings": vectors})

    def video(self, color):
        path = Path(f"source-{color}.mp4")
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
            "-i", f"color=c={color}:s=32x32:d=1:r=5", "-c:v", "mpeg4", "-y", str(path),
        ], check=True, capture_output=True, timeout=15)
        return path.read_bytes()

    def upload(self, filename, content):
        return self.client.post("/upload-video", files={
            "file": (filename, content, "video/mp4"),
        })

    def listed(self):
        response = self.client.get("/videos")
        self.assertEqual(response.status_code, 200)
        return {row["video_id"]: row for row in response.json()["videos"]}

    def assert_playback(self, row, content):
        response = self.client.get(row["video_url"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(hashlib.sha256(response.content).hexdigest(),
                         hashlib.sha256(content).hexdigest())

    def test_same_named_uploads_keep_their_own_playable_video(self):
        originals = [self.video("red"), self.video("blue")]
        ids = []
        for data in originals:
            response = self.upload("clip.mp4", data)
            self.assertEqual(response.status_code, 200, response.text)
            ids.append(response.json()["video_id"])
        self.assertNotEqual(*ids)
        videos = self.listed()
        self.assertEqual(len(videos), 2)
        self.assertEqual(self.server.store.collection.count(), 2)
        for video_id, original in zip(ids, originals):
            self.assertEqual(videos[video_id]["filename"], "clip.mp4")
            self.assert_playback(videos[video_id], original)
        self.assertNotEqual(videos[ids[0]]["video_url"], videos[ids[1]]["video_url"])

    def test_failed_same_named_upload_preserves_the_previous_video(self):
        original = self.video("red")
        response = self.upload("clip.mp4", original)
        self.assertEqual(response.status_code, 200, response.text)
        video_id = response.json()["video_id"]
        before = set(Path("uploads").iterdir())
        failed = self.upload("clip.mp4", b"not a video")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(set(Path("uploads").iterdir()), before)
        self.assert_playback(self.listed()[video_id], original)

    def frame_files(self):
        return sorted(str(path) for path in Path("frames").rglob("*"))

    def test_failed_embedding_removes_the_new_public_frames_only(self):
        original = self.video("red")
        response = self.upload("clip.mp4", original)
        self.assertEqual(response.status_code, 200, response.text)
        video_id = response.json()["video_id"]
        frames, uploads = self.frame_files(), set(Path("uploads").iterdir())
        self.assertEqual(len(frames), 2, frames)  # one directory holding one frame

        self.reject_embeddings = True
        with self.assertRaises(Exception) as raised:
            self.upload("clip.mp4", self.video("blue"))
        self.assertIn("embedding quota exhausted", str(raised.exception))

        self.assertEqual(self.frame_files(), frames)
        self.assertEqual(set(Path("uploads").iterdir()), uploads)
        self.assertEqual(self.server.store.collection.count(), 1)
        self.assertEqual(self.client.get(f"/frames/{video_id}/frame_0001.jpg").status_code, 200)
        self.assert_playback(self.listed()[video_id], original)

    def test_failed_indexing_removes_the_new_public_frames(self):
        with patch.object(self.server.store.collection, "add",
                          side_effect=RuntimeError("index unavailable")):
            with self.assertRaisesRegex(RuntimeError, "index unavailable"):
                self.upload("clip.mp4", self.video("red"))
        self.assertEqual(self.frame_files(), [])
        self.assertEqual(list(Path("uploads").iterdir()), [])
        self.assertEqual(self.server.store.collection.count(), 0)

    def failing_ffmpeg(self):
        """Put an ffmpeg on PATH that runs the real one and then reports failure."""
        shim = Path("shims").resolve()
        shim.mkdir()
        script = shim / "ffmpeg"
        script.write_text(f'#!/bin/sh\n"{shutil.which("ffmpeg")}" "$@"\nexit 1\n')
        script.chmod(0o755)
        return patch.dict(os.environ, PATH=f"{shim}{os.pathsep}{os.environ['PATH']}")

    def test_ffmpeg_failure_after_writing_frames_is_not_indexed(self):
        original = self.video("red")
        response = self.upload("clip.mp4", original)
        self.assertEqual(response.status_code, 200, response.text)
        video_id = response.json()["video_id"]
        frames, uploads = self.frame_files(), set(Path("uploads").iterdir())
        written = []
        discard = self.server.store._discard_ingestion

        def record_then_discard(failed_id):
            written.extend(Path("frames", failed_id).glob("frame_*.jpg"))
            return discard(failed_id)

        partial = self.video("blue")
        with self.failing_ffmpeg(), self.assertLogs("video_store", "WARNING"), \
                patch.object(self.server.store, "_discard_ingestion", record_then_discard):
            failed = self.upload("clip.mp4", partial)

        # The real ffmpeg did write a frame before the non-zero exit.
        self.assertEqual(len(written), 1)
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed.json()["detail"], "ffmpeg could not process the video (exit status 1)")
        self.assertEqual(self.frame_files(), frames)
        self.assertEqual(set(Path("uploads").iterdir()), uploads)
        self.assertEqual(self.server.store.collection.count(), 1)
        self.assertEqual(list(self.listed()), [video_id])
        self.assert_playback(self.listed()[video_id], original)

    def test_unreadable_video_leaves_no_frame_directory(self):
        with self.assertLogs("video_store", "WARNING"):
            failed = self.upload("clip.mp4", b"not a video")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed.json()["detail"], "ffprobe could not process the video (exit status 1)")
        self.assertEqual(self.frame_files(), [])
        self.assertEqual(list(Path("uploads").iterdir()), [])

    def test_display_filename_can_contain_unicode_and_url_fragment_characters(self):
        original = self.video("red")
        filename = "旅程 #1.mp4"
        response = self.upload(filename, original)
        self.assertEqual(response.status_code, 200, response.text)
        row = self.listed()[response.json()["video_id"]]
        self.assertEqual(row["filename"], filename)
        self.assert_playback(row, original)

    def test_legacy_index_rows_keep_their_original_upload_url(self):
        original = self.video("red")
        Path("uploads/legacy clip.mp4").write_bytes(original)
        self.server.store.collection.add(
            ids=["legacy_f0001"], embeddings=[[1.0, 1.0]], metadatas=[{
                "video_id": "legacy", "video_filename": "legacy clip.mp4",
                "duration": 1.0, "total_frames": 1, "fps": 1.0,
            }],
        )
        self.assert_playback(self.listed()["legacy"], original)


if __name__ == "__main__":
    unittest.main()
