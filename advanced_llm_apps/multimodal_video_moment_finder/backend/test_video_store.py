"""Offline regressions using the real Gemini request serializer and Chroma store."""
import base64
import builtins
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import httpx
from google import genai
from PIL import Image

from video_store import VideoStore


class VideoStoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        previous = os.getcwd()
        os.chdir(directory.name)
        self.addCleanup(os.chdir, previous)
        self.batches = []
        self.empty_response = False
        transport = httpx.MockTransport(self.respond)
        client = genai.Client(api_key="test-key", http_options={
            "client_args": {"transport": transport, "trust_env": False},
            "async_client_args": {"transport": transport, "trust_env": False},
        })
        self.addCleanup(client.close)
        with patch("video_store.genai.Client", return_value=client):
            self.store = VideoStore(str(Path(directory.name) / "chroma"))

    def respond(self, request):
        entries = json.loads(request.content)["requests"]
        self.batches.append(len(entries))
        vectors = []
        for entry in entries:
            data = base64.urlsafe_b64decode(entry["content"]["parts"][0]["inline_data"]["data"])
            with Image.open(io.BytesIO(data)) as image:
                vectors.append({"values": [float(image.getpixel((0, 0))[0]), 1.0]})
        return httpx.Response(200, json={"embeddings": [] if self.empty_response else vectors})

    def frames(self, count=7):
        folder = self.store.frames_dir / "a123bcde"
        folder.mkdir()
        frames = []
        for index in range(count):
            path = folder / f"frame_{index + 1:04d}.jpg"
            Image.new("RGB", (1, 1), (index,) * 3).save(path)
            frames.append({"path": str(path), "frame_num": index + 1,
                           "timestamp": index, "video_id": folder.name})
        return frames, count, folder.name

    def test_ingestion_keeps_one_vector_per_frame_across_batches(self):
        progress = []
        with patch.object(self.store, "extract_frames", return_value=self.frames()), \
                patch.object(self.store, "chroma") as client, \
                patch.object(self.store.collection, "add", wraps=self.store.collection.add) as add:
            # Force a storage boundary different from Gemini's six-frame limit.
            client.get_max_batch_size.return_value = 4
            client.max_batch_size = 4  # Chroma 0.5.0
            result = self.store.ingest_video("unused.mp4", "clip.mp4",
                                             on_progress=lambda *args: progress.append(args))
        self.assertEqual([len(call.kwargs["ids"]) for call in add.call_args_list], [4, 3])
        rows = self.store.collection.get(include=["embeddings", "metadatas"])
        self.assertEqual(result["frames_extracted"], 7)
        self.assertEqual(self.batches, [6, 1])
        self.assertEqual(progress, [(6, 7), (7, 7)])
        self.assertEqual(len(rows["ids"]), 7)
        for vector, metadata in zip(rows["embeddings"], rows["metadatas"]):
            self.assertAlmostEqual(vector[0], metadata["frame_num"] - 1, places=5)
            self.assertAlmostEqual(vector[1], 1.0, places=5)

    def test_incomplete_embedding_response_does_not_write_index_rows(self):
        self.empty_response = True
        with patch.object(self.store, "extract_frames", return_value=self.frames(2)):
            with self.assertRaisesRegex(ValueError, "one vector per frame"):
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assertEqual(self.store.collection.count(), 0)

    def other_video(self):
        """A previously ingested video whose frames and index rows must survive."""
        folder = self.store.frames_dir / "b123cdef"
        folder.mkdir()
        (folder / "frame_0001.jpg").write_bytes(b"other video")
        self.store.collection.add(ids=["b123cdef_f0001"], embeddings=[[9.0, 1.0]],
                                  metadatas=[{"video_id": "b123cdef"}])
        return folder / "frame_0001.jpg"

    def assert_only_other_video_remains(self, other):
        self.assertEqual([path.name for path in self.store.frames_dir.iterdir()], ["b123cdef"])
        self.assertEqual(other.read_bytes(), b"other video")
        self.assertEqual(self.store.collection.get()["ids"], ["b123cdef_f0001"])

    def test_embedding_failure_removes_the_extracted_frames(self):
        other = self.other_video()
        self.empty_response = True
        with patch.object(self.store, "extract_frames", return_value=self.frames(2)):
            with self.assertRaisesRegex(ValueError, "one vector per frame"):
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assert_only_other_video_remains(other)

    def test_embedding_failure_in_a_later_batch_removes_every_frame(self):
        other = self.other_video()
        respond = self.respond

        def fail_second_batch(request):
            if self.batches:
                return httpx.Response(400, json={"error": {"message": "quota"}})
            return respond(request)

        self.respond = fail_second_batch
        transport = httpx.MockTransport(lambda request: self.respond(request))
        client = genai.Client(api_key="test-key", http_options={
            "client_args": {"transport": transport, "trust_env": False},
        })
        self.addCleanup(client.close)
        self.store.client = client
        with patch.object(self.store, "extract_frames", return_value=self.frames(7)):
            with self.assertRaises(Exception) as raised:
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assertIn("quota", str(raised.exception))
        self.assertEqual(self.batches, [6])
        self.assert_only_other_video_remains(other)

    def test_index_failure_removes_frames_and_partial_rows(self):
        other = self.other_video()
        add = self.store.collection.add

        def partial_add(*, ids, embeddings, documents, metadatas):
            add(ids=ids[:1], embeddings=embeddings[:1], documents=documents[:1],
                metadatas=metadatas[:1])
            raise RuntimeError("index unavailable")

        with patch.object(self.store, "extract_frames", return_value=self.frames(3)), \
                patch.object(self.store.collection, "add", side_effect=partial_add):
            with self.assertRaisesRegex(RuntimeError, "index unavailable"):
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assert_only_other_video_remains(other)

    def test_progress_callback_failure_removes_the_frames(self):
        other = self.other_video()

        def stop(done, total):
            raise KeyboardInterrupt()

        with patch.object(self.store, "extract_frames", return_value=self.frames(2)):
            with self.assertRaises(KeyboardInterrupt):
                self.store.ingest_video("unused.mp4", "clip.mp4", on_progress=stop)
        self.assert_only_other_video_remains(other)

    def test_cleanup_failure_keeps_the_original_error_and_still_removes_frames(self):
        self.empty_response = True
        with patch.object(self.store, "extract_frames", return_value=self.frames(2)), \
                patch.object(self.store.collection, "delete",
                             side_effect=RuntimeError("cleanup unavailable")), \
                self.assertLogs("video_store", "ERROR") as logs:
            with self.assertRaisesRegex(ValueError, "one vector per frame"):
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assertEqual(list(self.store.frames_dir.iterdir()), [])
        self.assertEqual(len(logs.records), 1)
        self.assertIn("Could not remove index rows of failed video ingestion a123bcde", logs.output[0])
        self.assertIn("cleanup unavailable", logs.output[0])

    def test_frames_that_cannot_be_removed_are_reported_with_the_original_error(self):
        self.empty_response = True
        frames = self.frames(2)
        with patch.object(self.store, "extract_frames", return_value=frames), \
                patch("video_store.shutil.rmtree", side_effect=PermissionError("read-only volume")), \
                self.assertLogs("video_store", "ERROR") as logs:
            with self.assertRaisesRegex(ValueError, "one vector per frame"):
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assertEqual(len(logs.records), 1)
        self.assertIn("Could not remove frames of failed video ingestion a123bcde", logs.output[0])
        self.assertIn(str(self.store.frames_dir / "a123bcde"), logs.output[0])
        self.assertIn("read-only volume", logs.output[0])
        self.assertEqual(self.store.collection.count(), 0)

    def tools(self, ffprobe=(0, "1.0\n"), ffmpeg_status=0, frames=1):
        """Stand-ins for ffprobe and ffmpeg; ffmpeg writes real frames before it exits."""
        commands = []

        def run(command, **kwargs):
            commands.append(command[0])
            if command[0] == "ffprobe":
                return subprocess.CompletedProcess(command, ffprobe[0], ffprobe[1], "")
            pattern = next(part for part in command if part.endswith("frame_%04d.jpg"))
            for index in range(frames):
                Image.new("RGB", (1, 1), (index,) * 3).save(pattern % (index + 1))
            return subprocess.CompletedProcess(command, ffmpeg_status, "", "Invalid data found\n")

        return commands, patch("video_store.subprocess.run", side_effect=run)

    def test_ffmpeg_that_writes_a_frame_and_then_fails_is_not_indexed(self):
        other = self.other_video()
        for status in (1, 187, -9):
            with self.subTest(status=status):
                commands, tools = self.tools(ffmpeg_status=status, frames=1)
                with tools, self.assertLogs("video_store", "WARNING") as logs:
                    result = self.store.ingest_video("partial.mp4", "clip.mp4")
                self.assertEqual(commands, ["ffprobe", "ffmpeg"])
                self.assertEqual(result, {
                    "error": f"ffmpeg could not process the video (exit status {status})"})
                self.assertIn("Invalid data found", logs.output[0])
                self.assertEqual(self.batches, [])
                self.assert_only_other_video_remains(other)

    def test_failed_probe_stops_before_extraction(self):
        other = self.other_video()
        commands, tools = self.tools(ffprobe=(1, ""))
        with tools, self.assertLogs("video_store", "WARNING"):
            result = self.store.ingest_video("unreadable.mp4", "clip.mp4")
        self.assertEqual(commands, ["ffprobe"])
        self.assertEqual(result, {"error": "ffprobe could not process the video (exit status 1)"})
        self.assert_only_other_video_remains(other)

    def test_successful_tools_index_every_extracted_frame(self):
        for probed, duration in (("2.5\n", 2.5), ("", 0), ("N/A\n", 0)):
            with self.subTest(probed=probed):
                commands, tools = self.tools(ffprobe=(0, probed), frames=2)
                with tools:
                    result = self.store.ingest_video("whole.mp4", "clip.mp4")
                self.assertEqual((result["frames_extracted"], result["duration"]), (2, duration))
                rows = self.store.collection.get(where={"video_id": result["video_id"]})
                self.assertEqual(len(rows["ids"]), 2)
                self.assertEqual(
                    len(list((self.store.frames_dir / result["video_id"]).iterdir())), 2)

    def test_video_without_frames_leaves_no_directory(self):
        folder = self.store.frames_dir / "a123bcde"
        folder.mkdir()
        with patch.object(self.store, "extract_frames", return_value=([], 0, folder.name)):
            result = self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assertEqual(result["error"], "No frames extracted")
        self.assertEqual(list(self.store.frames_dir.iterdir()), [])

    def test_failed_extraction_leaves_no_directory(self):
        other = self.other_video()
        with patch("video_store.subprocess.run", side_effect=OSError("ffprobe missing")):
            with self.assertRaisesRegex(OSError, "ffprobe missing"):
                self.store.ingest_video("unused.mp4", "clip.mp4")
        self.assert_only_other_video_remains(other)

    def test_new_video_never_reuses_an_existing_video_id(self):
        other = self.other_video()
        orphan_rows = "c123def0"  # index rows whose frame directory is already gone
        self.store.collection.add(ids=["orphan"], embeddings=[[1.0, 1.0]],
                                  metadatas=[{"video_id": orphan_rows}])
        taken = [other.parent.name, orphan_rows, "d123ef01"]
        with patch("video_store.uuid.uuid4",
                   side_effect=[type("Id", (), {"hex": name + "0" * 24}) for name in taken]):
            folder = self.store._new_frame_directory()
        self.assertEqual(folder.name, "d123ef01")
        self.assertEqual(other.read_bytes(), b"other video")

    def test_ingestion_reads_only_the_batch_being_embedded(self):
        extracted = self.frames(13)
        frame_paths = {frame["path"] for frame in extracted[0]}
        opened = []
        reads_at_progress = []
        real_open = builtins.open

        def open_frame(path, *args, **kwargs):
            if str(path) in frame_paths:
                opened.append(str(path))
            return real_open(path, *args, **kwargs)

        with patch.object(self.store, "extract_frames", return_value=extracted):
            with patch("builtins.open", side_effect=open_frame):
                self.store.ingest_video(
                    "unused.mp4", "clip.mp4",
                    on_progress=lambda *_: reads_at_progress.append(len(opened)),
                )

        self.assertEqual(reads_at_progress, [6, 12, 13])
        self.assertEqual(opened, [frame["path"] for frame in extracted[0]])
        self.assertEqual(self.batches, [6, 6, 1])
        self.assertEqual(self.store.collection.count(), 13)

    def test_empty_batch_makes_no_model_request(self):
        self.assertEqual(self.store._embed_images_batch([]), [])
        self.assertEqual(self.batches, [])

    def indexed_video(self):
        frames, _, video_id = self.frames(1)
        self.store.collection.add(ids=["frame"], embeddings=[[1.0, 1.0]],
                                  metadatas=[{"video_id": video_id}])
        return Path(frames[0]["path"])

    def test_deleting_video_removes_its_index_and_frames_only(self):
        selected = self.indexed_video()
        other = self.store.frames_dir / "b123cdef"
        other.mkdir()
        (other / "frame.jpg").write_bytes(b"other video")
        self.assertTrue(self.store.delete_video("a123bcde"))
        self.assertEqual(self.store.collection.count(), 0)
        self.assertFalse(selected.parent.exists())
        self.assertEqual((other / "frame.jpg").read_bytes(), b"other video")

    def test_unknown_video_does_not_delete_an_unindexed_directory(self):
        frames, _, video_id = self.frames(1)
        self.assertFalse(self.store.delete_video(video_id))
        self.assertTrue(Path(frames[0]["path"]).exists())

    def test_failed_index_deletion_preserves_frames(self):
        selected = self.indexed_video()
        with patch.object(self.store.collection, "delete", side_effect=RuntimeError("unavailable")):
            self.assertFalse(self.store.delete_video("a123bcde"))
        self.assertTrue(selected.exists())
        self.assertEqual(self.store.collection.count(), 1)

    def test_index_failure_restores_playback_and_retry_removes_both(self):
        frame = self.indexed_video()
        upload = Path("uploads/video-selected.mp4")
        upload.parent.mkdir()
        upload.write_bytes(b"playback")
        self.store.collection.update(
            ids=["frame"], metadatas=[{"video_id": "a123bcde", "video_storage_name": upload.name}]
        )
        with patch.object(self.store.collection, "delete", side_effect=RuntimeError("unavailable")):
            self.assertFalse(self.store.delete_video("a123bcde"))
        self.assertEqual(upload.read_bytes(), b"playback")
        self.assertTrue(frame.exists())
        self.assertTrue(self.store.delete_video("a123bcde"))
        self.assertFalse(upload.exists())
        self.assertFalse(frame.exists())

    def test_missing_frame_directory_does_not_block_index_deletion(self):
        selected = self.indexed_video()
        selected.unlink()
        selected.parent.rmdir()
        self.assertTrue(self.store.delete_video("a123bcde"))
        self.assertEqual(self.store.collection.count(), 0)


if __name__ == "__main__":
    unittest.main()
