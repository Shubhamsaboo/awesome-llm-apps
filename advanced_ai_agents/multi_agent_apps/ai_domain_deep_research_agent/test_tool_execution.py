"""Exercise the app's Agno runs with offline model and Composio boundaries."""

import json
import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import MagicMock, patch

import httpx
from agno.models.together import Together


class ToolExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import the actual app without starting its UI or authenticating Composio.
        ui = MagicMock()
        ui.sidebar.text_input.return_value = ""
        ui.columns.side_effect = lambda count: [MagicMock() for _ in range(count)]
        with patch.dict("sys.modules", {"streamlit": ui, "composio_agno": MagicMock()}):
            cls.app = runpy.run_path(str(Path(__file__).with_name("ai_domain_deep_research_agent.py")))

    def exercise(self, function_name, expected_prompt, result):
        calls = []
        requests = []

        def research_source(query: str) -> str:
            """Look up source material for a research question."""
            calls.append(("research_source", query))
            return "Verified research finding"

        def create_document(markdown: str) -> str:
            """Create a document from the completed report."""
            calls.append(("create_document", markdown))
            return "https://docs.example.test/report"

        tool_name = "research_source" if function_name == "research_question" else "create_document"
        tool_args = {"query": "solar storage"} if tool_name == "research_source" else {"markdown": "# Findings"}

        def respond(request):
            payload = json.loads(request.content)
            requests.append(payload)
            if len(requests) == 1:
                self.assertEqual(
                    {tool["function"]["name"] for tool in payload.get("tools", [])},
                    {"research_source", "create_document"},
                )
                user_text = " ".join(m["content"] for m in payload["messages"] if m["role"] == "user")
                self.assertIn(expected_prompt, user_text)
                message = {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "call-fixture", "type": "function",
                    "function": {"name": tool_name, "arguments": json.dumps(tool_args)},
                }]}
                finish = "tool_calls"
            else:
                self.assertEqual(len(requests), 2)
                tool_messages = [m for m in payload["messages"] if m["role"] == "tool"]
                self.assertEqual(len(tool_messages), 1)
                self.assertEqual(tool_messages[0]["content"],
                                 "Verified research finding" if tool_name == "research_source"
                                 else "https://docs.example.test/report")
                message = {"role": "assistant", "content": result}
                finish = "stop"
            return httpx.Response(200, json={
                "id": "completion-fixture", "object": "chat.completion", "created": 1,
                "model": "offline-fixture",
                "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            })

        with httpx.Client(transport=httpx.MockTransport(respond)) as http_client, \
                patch.dict(os.environ, {"AGNO_TELEMETRY": "false"}):
            model = Together(id="offline-fixture", api_key="test-key", http_client=http_client, max_retries=0)
            tools = [research_source, create_document]
            if function_name == "research_question":
                output = self.app[function_name](model, tools, "solar storage", "energy", expected_prompt)
            else:
                output = self.app[function_name](model, tools, "solar storage", "energy", [
                    {"question": "Does storage help?", "answer": "Verified research finding"},
                ])
        self.assertEqual(output, result)
        self.assertEqual(calls, [(tool_name, next(iter(tool_args.values())))])
        self.assertEqual(len(requests), 2)

    def test_research_executes_a_registered_tool(self):
        self.exercise("research_question", "Does storage help?", "A sourced answer")

    def test_report_executes_a_registered_document_tool(self):
        self.exercise("compile_report", "solar storage", "Report created")
        state = self.app["st"].session_state
        self.assertEqual(state.report_content, "Report created")
        self.assertTrue(state.research_complete)


if __name__ == "__main__":
    unittest.main()
