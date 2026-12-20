import json
import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import streamlit as st
from agno.agent import Agent
from agno.models.openai import OpenAIResponses


os.environ["AGNO_TELEMETRY"] = "false"

APP_PATH = Path(__file__).with_name("finance_agent.py")


def load_agents(openai_model=None):
    environment = {} if openai_model is None else {"OPENAI_MODEL": openai_model}
    with patch.dict(os.environ, environment, clear=False):
        if openai_model is None:
            os.environ.pop("OPENAI_MODEL", None)
        with (
            patch.object(st, "title"),
            patch.object(st, "caption"),
            patch.object(
                st,
                "text_input",
                side_effect=["test-openai-key", "test-serp-key", "", ""],
            ),
            patch.object(st, "text_area", return_value=""),
            patch.object(st, "button", return_value=False),
        ):
            namespace = runpy.run_path(str(APP_PATH))
    researcher = namespace["researcher"]
    planner = namespace["planner"]
    assert isinstance(researcher, Agent)
    assert isinstance(planner, Agent)
    return researcher, planner


class OpenAIModelTests(unittest.TestCase):
    def test_default_model_uses_responses_for_both_agents(self):
        researcher, planner = load_agents()

        for agent in (researcher, planner):
            self.assertIsInstance(agent.model, OpenAIResponses)
            self.assertEqual(agent.model.id, "gpt-6-luna")

    def test_openai_model_override_is_used(self):
        researcher, planner = load_agents("gpt-test-model")

        self.assertEqual(researcher.model.id, "gpt-test-model")
        self.assertEqual(planner.model.id, "gpt-test-model")

    def test_blank_openai_model_falls_back_to_default(self):
        researcher, planner = load_agents("  \n")

        self.assertEqual(researcher.model.id, "gpt-6-luna")
        self.assertEqual(planner.model.id, "gpt-6-luna")

    def test_researcher_request_uses_responses_endpoint_and_serpapi_tool(self):
        requests = []

        def handle_request(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "id": "resp_test",
                    "object": "response",
                    "created_at": 1,
                    "status": "completed",
                    "model": "gpt-6-luna",
                    "output": [
                        {
                            "id": "msg_test",
                            "type": "message",
                            "status": "completed",
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": "Research complete",
                                    "annotations": [],
                                }
                            ],
                        }
                    ],
                    "parallel_tool_calls": True,
                    "tool_choice": "auto",
                    "tools": [],
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
                        "output_tokens_details": {"reasoning_tokens": 0},
                        "total_tokens": 2,
                    },
                },
            )

        researcher, _ = load_agents()
        client = httpx.Client(transport=httpx.MockTransport(handle_request))
        self.addCleanup(client.close)
        researcher.model.http_client = client

        researcher.run("Find a savings strategy", stream=False)

        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.path, "/v1/responses")
        body = json.loads(requests[0].content)
        self.assertEqual(body["model"], "gpt-6-luna")
        self.assertTrue(
            any(tool.get("name") == "search_google" for tool in body["tools"])
        )


if __name__ == "__main__":
    unittest.main()
