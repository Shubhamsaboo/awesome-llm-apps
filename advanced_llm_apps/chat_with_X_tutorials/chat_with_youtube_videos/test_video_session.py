import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


class Session(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class VideoSessionTest(unittest.TestCase):
    def setUp(self):
        self.ui = MagicMock()
        self.ui.columns.return_value = MagicMock(), MagicMock()
        self.ui.button.return_value = False
        self.state = self.ui.session_state = Session()
        self.factory = MagicMock()
        self.api = MagicMock()
        self.api.list.side_effect = lambda video: [
            SimpleNamespace(language_code="en", fetch=lambda: [SimpleNamespace(text=video)])
        ]
        modules = {
            "streamlit": self.ui,
            "embedchain": SimpleNamespace(App=SimpleNamespace(from_config=self.factory)),
            "youtube_transcript_api": SimpleNamespace(YouTubeTranscriptApi=lambda: self.api),
        }
        for mock in (patch.dict(sys.modules, modules), patch("tempfile.mkdtemp", return_value="fixture")):
            mock.start()
            self.addCleanup(mock.stop)

    def render(self, video, question=None):
        self.ui.text_input.side_effect = ["key", video, question]
        self.ui.chat_input.return_value = question
        runpy.run_path(str(Path(__file__).with_name("chat_youtube.py")))

    def test_failed_switch_does_not_mix_indexes_or_replay_questions(self):
        first, second = MagicMock(), MagicMock()
        self.factory.side_effect = [first, second]
        self.render("https://youtube.com/watch?v=aaaaaaaaaaa", "first?")
        self.ui.text_input.call_args_list[1].kwargs.get("on_change", lambda: None)()
        self.render("invalid")
        self.assertIsNone(self.state.app)
        self.assertEqual(self.state.chat_history, [])
        self.render("https://youtube.com/watch?v=bbbbbbbbbbb")
        first.add.assert_called_once()
        second.add.assert_called_once()
        second.chat.assert_not_called()
        self.assertIs(self.state.app, second)

    def test_clear_empties_the_widget_and_does_not_reindex(self):
        self.state.video_url = "https://youtube.com/watch?v=aaaaaaaaaaa"
        self.render(self.state.video_url)
        self.ui.button.call_args.kwargs.get("on_click", lambda: None)()
        self.render(self.state.video_url)
        self.assertEqual(self.state.video_url, "")
        self.assertIsNone(self.state.app)
        self.factory.assert_called_once()

    def test_tries_each_listed_track_once_until_nonempty(self):
        failed = MagicMock(side_effect=RuntimeError("unavailable"))
        empty = MagicMock(return_value=[SimpleNamespace(text=" ")])
        fallback = MagicMock(return_value=[SimpleNamespace(text="bonjour")])
        self.api.list.side_effect = None
        self.api.list.return_value = [
            SimpleNamespace(language_code="fr", fetch=fallback),
            SimpleNamespace(language_code="en", fetch=failed),
            SimpleNamespace(language_code="en-US", fetch=empty),
        ]
        self.render("https://youtube.com/watch?v=aaaaaaaaaaa")
        for fetch in (failed, empty, fallback):
            fetch.assert_called_once()
        self.assertEqual(self.state.transcript_text, "bonjour")
