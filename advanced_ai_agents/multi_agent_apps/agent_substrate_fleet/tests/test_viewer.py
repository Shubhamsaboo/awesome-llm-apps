"""No cluster, cloud account, SDK or API key needed."""

import json
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

import app
from live.offline import completion


class ViewerTest(unittest.TestCase):
    def setUp(self):
        self.server = app.serve(0)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def get(self, path, **headers):
        client = HTTPConnection(*self.server.server_address, timeout=3)
        try:
            client.request("GET", path, headers=headers)
            response = client.getresponse()
            return response.status, response.read()
        finally:
            client.close()

    def test_sample_uses_only_local_assets(self):
        for route in app.ASSETS:
            with self.subTest(route=route):
                self.assertEqual(self.get(route)[0], 200)
        self.assertEqual(len(json.loads(self.get("/sample.json")[1])["turns"]), 110)
        with patch.object(app, "LIVE", app.ROOT / "missing-run.json"):
            self.assertEqual(self.get("/live.json"), (200, b"null"))

    def test_run_locally_opens_the_github_guide_in_a_new_tab(self):
        self.assertRegex(
            self.get("/")[1],
            rb'<a\s+id="local"\s+href="https://github\.com/Shubhamsaboo/awesome-llm-apps/'
            rb"blob/main/advanced_ai_agents/multi_agent_apps/agent_substrate_fleet/"
            rb'live/README\.md"\s+target="_blank"\s+rel="noopener noreferrer"',
        )

    def test_no_cloud_or_filesystem_controls(self):
        self.assertEqual(self.get("/", Host="other.example")[0], 403)
        for path in (
            "/.env",
            "/app.py",
            "/live/.env.example",
            "/live/README.md",
            "/live/run.py",
            "/film.mp4",
            "/deploy",
        ):
            self.assertEqual(self.get(path)[0], 404)


class ScriptedModelTest(unittest.TestCase):
    def test_reply_depends_on_restored_session_and_actual_tool_output(self):
        request = {
            "model": "scripted",
            "tools": [{"function": {"name": "view_file"}}],
            "messages": [
                {
                    "role": "user",
                    "content": "Remember batch 1234abcd in this conversation only.",
                },
                {"role": "user", "content": "Read my file again."},
                {
                    "role": "tool",
                    "name": "view_file",
                    "content": "1: name,day\n2: Ana,Tue\n3: Jo,Fri\n4: Sam,Fri",
                },
            ],
        }
        line = completion(request).splitlines()[0].removeprefix(b"data: ")
        result = json.loads(line)["choices"][0]["delta"]["content"]
        self.assertEqual(result, "1234abcd 0 1 0 0 2")
        request["messages"].pop(0)
        with self.assertRaises(ValueError):
            completion(request)
