"""Exercise the UI-to-speech path with the real SDK and an fake Realtime connection."""

import base64
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from openai import OpenAI
from streamlit.testing.v1 import AppTest


class FakeConnection:
    """Answers each response.create with one audio delta and a completed response."""

    def __init__(self, api_key, requests):
        self.api_key, self.requests = api_key, requests
        self.response = SimpleNamespace(create=self.create)

    def create(self, response):
        self.requests.append((self.api_key, response))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def __iter__(self):
        pcm = bytes([len(self.requests)]) * 4800
        yield SimpleNamespace(type="response.output_audio.delta", delta=base64.b64encode(pcm).decode())
        yield SimpleNamespace(type="response.done", response=SimpleNamespace(status="completed"))


class SpeechSessionTests(unittest.TestCase):
    def test_sidebar_credentials_reach_speech_without_a_server_key(self):
        self.run_sessions(None)

    def test_each_session_overrides_server_credentials_and_keeps_its_audio(self):
        self.run_sessions("sk-server-fixture")

    def run_sessions(self, server_key):
        requests, clients = [], []

        def client_factory(*args, **kwargs):
            client = OpenAI(*args, **kwargs)
            client.realtime.connect = lambda **options: FakeConnection(client.api_key, requests)
            clients.append(client)
            return client

        class TourManager:
            async def run(self, query, interests, duration):
                return f"Tour of {query}"

        manager = ModuleType("manager")
        manager.TourManager = TourManager
        environment = {} if server_key is None else {"OPENAI_API_KEY": server_key}
        urls = []
        with patch.dict(os.environ, environment, clear=True), \
             patch.dict(sys.modules, {"manager": manager}), \
             patch("openai.OpenAI", side_effect=client_factory):
            for user, location in [("one", "Rome"), ("two", "Paris")]:
                app = AppTest.from_file(str(Path(__file__).with_name("ai_audio_tour_agent.py"))).run()
                next(w for w in app.text_input if w.label == "OpenAI API Key:").set_value(f"sk-user-{user}")
                next(w for w in app.text_input if w.label == "").set_value(location)
                app.button[0].click().run()
                self.assertEqual(list(app.exception), [])
                self.assertEqual(requests[-1][0], f"sk-user-{user}")
                self.assertEqual(requests[-1][1]["input"][0]["content"][0]["text"], f"Tour of {location}")
                self.assertEqual(len(app.get("audio")), 1)
                self.assertEqual(len(app.get("download_button")), 1)
                urls.append(app.get("audio")[0].proto.url)
                self.assertTrue(clients[-1].is_closed())
        self.assertEqual(len(requests), 2)
        self.assertNotEqual(urls[0], urls[1])


if __name__ == "__main__":
    unittest.main()
