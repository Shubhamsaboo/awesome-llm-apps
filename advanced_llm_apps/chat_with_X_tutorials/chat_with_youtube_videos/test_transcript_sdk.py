"""Offline integration checks for the transcript SDK installed by requirements.txt."""

import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import MagicMock, patch

import requests


class TranscriptSdkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ui = MagicMock()
        ui.text_input.return_value = ""
        # Embedchain is not involved until the fetched transcript is indexed.
        with patch.dict("sys.modules", {"streamlit": ui, "embedchain": MagicMock()}):
            cls.app = runpy.run_path(str(Path(__file__).with_name("chat_youtube.py")))

    def fetch(self, languages, expected_language=None):
        caption_requests = []
        video_id = "9bZkp7q19f0"

        def respond(session, request, **kwargs):
            response = requests.Response()
            response.status_code = 200
            response.url = request.url
            response.request = request
            response.encoding = "utf-8"
            if request.url == f"https://www.youtube.com/watch?v={video_id}":
                content = '{"INNERTUBE_API_KEY": "fixture_key"}'
            elif request.url.startswith("https://www.youtube.com/youtubei/v1/player?"):
                self.assertEqual(json.loads(request.body)["videoId"], video_id)
                data = {"playabilityStatus": {"status": "OK"}}
                if languages:
                    data["captions"] = {"playerCaptionsTracklistRenderer": {"captionTracks": [
                        {"baseUrl": f"https://captions.example.test/{lang}",
                         "name": {"runs": [{"text": lang}]}, "languageCode": lang}
                        for lang in languages
                    ]}}
                content = json.dumps(data)
            elif request.url.startswith("https://captions.example.test/"):
                language = request.url.rsplit("/", 1)[1]
                caption_requests.append(language)
                content = (
                    '<transcript><text start="0" dur="1">Hello &amp; welcome</text>'
                    f'<text start="1" dur="2">{language} captions</text></transcript>'
                )
            else:
                raise AssertionError(f"Unexpected network request: {request.url}")
            response._content = content.encode()
            return response

        with patch.object(requests.Session, "send", autospec=True, side_effect=respond):
            result = self.app["fetch_video_data"](f"https://www.youtube.com/watch?v={video_id}")
        if expected_language:
            self.assertEqual(result, ("Unknown", f"Hello & welcome {expected_language} captions"))
            self.assertEqual(caption_requests, [expected_language])
        else:
            self.assertEqual(result, ("Unknown", "No transcript available for this video."))
            self.assertEqual(caption_requests, [])

    def test_fetches_english_snippets_with_the_installed_sdk(self):
        self.fetch(["es", "en"], "en")

    def test_falls_back_to_an_available_language(self):
        self.fetch(["es"], "es")

    def test_missing_captions_keep_the_existing_failure_result(self):
        self.fetch([])


if __name__ == "__main__":
    unittest.main()
