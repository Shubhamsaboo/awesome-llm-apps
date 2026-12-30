"""Exercise Streamlit and the real Agno and provider SDKs without network access."""

import json
import os
import socket
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

APP = Path(__file__).with_name("ai_system_architect_r1.py")


class ArchitectChatTests(unittest.TestCase):
    def setUp(self):
        self.analysis = "Use a queue for background jobs."
        self.finish = "stop"
        self.claude_requests = []
        self.claude_error = False
        self.enterContext(patch.dict(os.environ, {
            "DEEPSEEK_API_KEY": "offline",
            "ANTHROPIC_API_KEY": "offline",
            "AGNO_TELEMETRY": "false",
            "PYTHON_DOTENV_DISABLED": "1",
        }, clear=True))
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("Network disabled")))
        self.mock_http(httpx)
        # Newer SDK releases use httpx2 instead of httpx.
        try:
            import httpx2
        except ImportError:
            return
        self.mock_http(httpx2)

    def mock_http(self, transport):
        def respond(request):
            body = json.loads(request.content)
            if request.url.host == "api.deepseek.com":
                return transport.Response(200, json={
                    "id": "completion", "object": "chat.completion", "created": 1,
                    "model": body["model"],
                    "choices": [{"index": 0, "finish_reason": self.finish, "message": {
                        "role": "assistant", "content": self.analysis, "reasoning_content": "Consider load.",
                    }}],
                })
            self.assertEqual(request.url.host, "api.anthropic.com")
            self.claude_requests.append(body)
            if self.claude_error:
                return transport.Response(400, json={
                    "type": "error", "error": {"type": "invalid_request_error", "message": "Rejected"},
                })
            return transport.Response(200, json={
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                "content": [{"type": "text", "text": "Architecture plan"}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1},
            })

        self.enterContext(patch.object(transport.HTTPTransport, "handle_request", side_effect=respond))

    def submit(self):
        app = AppTest.from_file(str(APP), default_timeout=30).run()
        app.chat_input[0].set_value("Design a job scheduler").run()
        self.assertFalse(app.exception)
        return app

    def test_success_reaches_claude_and_persists(self):
        app = self.submit()
        self.assertFalse(app.error, [error.value for error in app.error])
        request, = self.claude_requests
        self.assertIn("implementation roadmap", str(request["system"]))
        self.assertIn(self.analysis, str(request["messages"]))
        self.assertIn("Design a job scheduler", str(request["messages"]))
        app.run()
        self.assertEqual(app.chat_message[-1].markdown[0].value, "Architecture plan")
        self.assertEqual(len(self.claude_requests), 1)

    def test_claude_failure_is_not_an_answer(self):
        self.claude_error = True
        app = self.submit()
        self.assertTrue(self.claude_requests)
        self.assertTrue(app.error)
        self.assertEqual([m["role"] for m in app.session_state.messages], ["user"])

    def test_reasoning_alone_or_truncated_analysis_stops_before_claude(self):
        for self.analysis, self.finish in [(" ", "stop"), ("partial", "length")]:
            with self.subTest(finish=self.finish):
                app = self.submit()
                self.assertTrue(app.error)
                self.assertFalse(self.claude_requests)
                self.assertEqual([m["role"] for m in app.session_state.messages], ["user"])
