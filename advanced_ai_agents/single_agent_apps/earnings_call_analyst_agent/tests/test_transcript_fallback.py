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


if __name__ == "__main__":
    unittest.main()
