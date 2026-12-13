"""Exercise transcript selection without downloading captions or audio."""

import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# The tested path uses neither HTTP nor GenAI. Keep SDK imports offline.
genai = ModuleType("google.genai")
genai.types = ModuleType("google.genai.types")
with patch.dict(sys.modules, {"requests": ModuleType("requests"), "google.genai": genai}):
    from earnings_call_analyst_agent import youtube_ingest
    from earnings_call_analyst_agent.live_demo import server
    from earnings_call_analyst_agent.schemas import ResearchPack, VideoMetadata


class TranscriptFallbackTests(unittest.TestCase):
    def setUp(self):
        self.segment = youtube_ingest.TranscriptSegment(
            start=0, duration=5, text="Revenue grew this quarter."
        )

    def test_empty_captions_use_audio_fallback(self):
        with patch.object(youtube_ingest, "fetch_transcript", return_value=[]), patch.object(
            youtube_ingest, "transcribe_audio_with_adk", return_value=[self.segment]
        ) as audio:
            self.assertEqual(
                youtube_ingest.load_transcript("abcDEF12345"),
                ([self.segment], "adk_audio"),
            )
        audio.assert_called_once_with("abcDEF12345")

    def test_nonempty_captions_do_not_download_audio(self):
        with patch.object(youtube_ingest, "fetch_transcript", return_value=[self.segment]), patch.object(
            youtube_ingest, "transcribe_audio_with_adk"
        ) as audio:
            self.assertEqual(
                youtube_ingest.load_transcript("abcDEF12345"),
                ([self.segment], "youtube_captions"),
            )
        audio.assert_not_called()

    def test_empty_captions_report_fallback_failure(self):
        failure = RuntimeError("Audio provider is unavailable")
        with patch.object(youtube_ingest, "fetch_transcript", return_value=[]), patch.object(
            youtube_ingest, "transcribe_audio_with_adk", side_effect=failure
        ), self.assertRaises(RuntimeError) as caught:
            youtube_ingest.load_transcript("abcDEF12345")
        self.assertIn("no transcript segments", str(caught.exception))
        self.assertIn("Audio provider is unavailable", str(caught.exception))
        self.assertIs(caught.exception.__cause__, failure)

    def test_caption_errors_still_use_audio_fallback(self):
        with patch.object(youtube_ingest, "fetch_transcript", side_effect=RuntimeError("No captions")), patch.object(
            youtube_ingest, "transcribe_audio_with_adk", return_value=[self.segment]
        ):
            self.assertEqual(youtube_ingest.load_transcript("abcDEF12345")[1], "adk_audio")


class ServerTranscriptFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def run_session(self, captions, *, audio_result=None, audio_error=None):
        segment = youtube_ingest.TranscriptSegment(
            start=0, duration=5, text="Revenue grew this quarter."
        )
        runtime = server.RuntimeSession(
            session_id="offline-test", youtube_url="https://youtu.be/abcDEF12345"
        )
        progress_updates = []

        def transcribe(video_id, progress):
            self.assertEqual(video_id, "abcDEF12345")
            progress(37, "Transcribing test audio")
            progress_updates.append((runtime.progress, runtime.message))
            if audio_error:
                raise audio_error
            return [segment] if audio_result is None else audio_result

        with patch.dict(server.sessions, {runtime.session_id: runtime}, clear=True), patch.object(
            server, "fetch_video_metadata", return_value=VideoMetadata(video_id="abcDEF12345")
        ), patch.object(server, "fetch_transcript", return_value=captions), patch.object(
            server, "transcribe_audio_with_adk", side_effect=transcribe
        ) as audio, patch.object(
            server, "build_research_pack", return_value=ResearchPack()
        ) as research, patch.object(server, "generate_insights", return_value=[]):
            await server._run_session(runtime.session_id)
        return runtime, audio, research, progress_updates

    async def test_server_empty_captions_use_audio_and_keep_progress_callback(self):
        runtime, audio, _, updates = await self.run_session([])
        self.assertEqual(runtime.status, "ready", runtime.error)
        self.assertEqual(runtime.data.diagnostics["transcript_source"], "adk_audio")
        self.assertEqual(runtime.data.transcript[0].text, "Revenue grew this quarter.")
        self.assertTrue(runtime.data.chunks)
        audio.assert_called_once()
        self.assertEqual(updates, [(37, "Transcribing test audio")])

    async def test_server_nonempty_captions_skip_audio(self):
        captions = [youtube_ingest.TranscriptSegment(start=0, duration=5, text="Captions")]
        runtime, audio, _, _ = await self.run_session(captions)
        self.assertEqual(runtime.status, "ready", runtime.error)
        self.assertEqual(runtime.data.diagnostics["transcript_source"], "youtube_captions")
        self.assertEqual(runtime.data.transcript, captions)
        audio.assert_not_called()

    async def test_server_audio_failure_is_reported_before_research(self):
        runtime, audio, research, _ = await self.run_session(
            [], audio_error=RuntimeError("Audio provider is unavailable")
        )
        self.assertEqual(runtime.status, "error")
        self.assertIn("Audio provider is unavailable", runtime.error)
        audio.assert_called_once()
        research.assert_not_called()

    async def test_server_empty_audio_is_still_rejected(self):
        runtime, audio, research, _ = await self.run_session([], audio_result=[])
        self.assertEqual(runtime.status, "error")
        self.assertIn("usable transcript segments", runtime.error)
        audio.assert_called_once()
        research.assert_not_called()


if __name__ == "__main__":
    unittest.main()
