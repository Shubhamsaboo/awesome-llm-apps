"""Route guards of server.py with a fake store: no ffmpeg, Chroma data or model call."""
import asyncio
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

FRAME = os.path.join("frames", "v1", "frame_0001.jpg")


class FakeStore:
    """Records every call and whether it ran on the event loop thread."""

    def __init__(self):
        self.calls = []

    def _record(self, name):
        try:
            asyncio.get_running_loop()
            on_loop = True
        except RuntimeError:
            on_loop = False
        self.calls.append((name, on_loop))

    def ingest_video(self, video_path, filename, fps=1.0):
        self._record("ingest_video")
        return {"video_id": "v1", "filename": filename, "fps": fps}

    def find_moment(self, image_data, mime_type="image/jpeg", top_k=5, video_id=None):
        self._record("find_moment")
        return [{"frame_path": FRAME}]

    def find_moment_by_text(self, query, top_k=5, video_id=None):
        self._record("find_moment_by_text")
        return [{"frame_path": FRAME}]

    def describe_moment(self, frame_path):
        self._record("describe_moment")
        return "a frame"

    def list_videos(self):
        self._record("list_videos")
        return [{"video_id": "v1", "filename": "clip.mp4", "total_frames": 1}]

    def delete_video(self, video_id):
        self._record("delete_video")
        if video_id == "in-use":
            raise PermissionError("frame in use")
        return video_id == "v1"


class ServerGuardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous = os.getcwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, previous)
        self.store = FakeStore()
        spec = importlib.util.spec_from_file_location(
            "video_guard_server", Path(__file__).with_name("server.py")
        )
        self.server = importlib.util.module_from_spec(spec)
        with patch("video_store.VideoStore", return_value=self.store):
            spec.loader.exec_module(self.server)
        self.client = TestClient(self.server.app)
        self.addCleanup(self.client.close)

    def upload(self, content=b"video", **form):
        return self.client.post("/upload-video", data=form, files={
            "file": ("clip.mp4", content, "video/mp4"),
        })

    def find(self, content=b"image", **form):
        return self.client.post("/find-moment", data=form, files={
            "image": ("query.jpg", content, "image/jpeg"),
        })

    def test_store_work_runs_off_the_event_loop(self):
        self.upload()
        self.find()
        self.client.post("/find-moment-text", json={"query": "a dog"})
        self.client.get("/videos")
        self.client.delete("/videos/v1")
        self.client.get("/health")
        self.assertEqual({name for name, _ in self.store.calls}, {
            "ingest_video", "find_moment", "find_moment_by_text",
            "describe_moment", "list_videos", "delete_video",
        })
        self.assertEqual([call for call in self.store.calls if call[1]], [])

    def test_failed_delete_is_not_reported_as_an_unknown_video(self):
        self.assertEqual(self.client.delete("/videos/in-use").status_code, 500)
        self.assertEqual(self.client.delete("/videos/unknown").status_code, 404)
        self.assertEqual(self.client.delete("/videos/v1").status_code, 200)

    def test_oversized_video_is_refused_and_never_ingested(self):
        with patch.object(self.server, "MAX_VIDEO_BYTES", 10):
            response = self.upload(b"x" * 11)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.calls, [])
        self.assertEqual(list(Path("uploads").iterdir()), [])

    def test_oversized_query_image_is_refused_and_never_embedded(self):
        with patch.object(self.server, "MAX_IMAGE_BYTES", 10):
            response = self.find(b"x" * 11)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.store.calls, [])

    def test_out_of_range_fps_and_top_k_are_refused_before_any_paid_call(self):
        requests = [
            lambda: self.upload(fps="0"),
            lambda: self.upload(fps="-1"),
            lambda: self.upload(fps="1000"),
            lambda: self.find(top_k="0"),
            lambda: self.find(top_k="100000"),
            lambda: self.client.post("/find-moment-text", json={"query": "q", "top_k": 0}),
            lambda: self.client.post("/find-moment-text", json={"query": "q", "top_k": 100000}),
        ]
        for index, send in enumerate(requests):
            self.assertEqual(send().status_code, 422, index)
        self.assertEqual(self.store.calls, [])

    def test_other_websites_cannot_call_the_api_from_a_browser(self):
        cases = [("http://localhost:3000", "http://localhost:3000"), ("https://evil.example", None)]
        for origin, allowed in cases:
            response = self.client.get("/health", headers={"Origin": origin})
            self.assertEqual(response.headers.get("access-control-allow-origin"), allowed, origin)
            self.assertNotIn("access-control-allow-credentials", response.headers)


if __name__ == "__main__":
    unittest.main()
