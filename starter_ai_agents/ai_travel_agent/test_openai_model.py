import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import streamlit as st
from agno.models.openai import OpenAIResponses

APP_PATH = Path(__file__).with_name("travel_agent.py")


class _SessionState(dict):
    def __getattr__(self, name):
        return self[name]

    def __setattr__(self, name, value):
        self[name] = value


class _Column:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


def _load_app(openai_model=None):
    if not APP_PATH.is_file():
        raise FileNotFoundError(f"App file is missing: {APP_PATH}")

    module_name = f"_test_travel_agent_{id(object())}"
    spec = importlib.util.spec_from_file_location(module_name, APP_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load app module from {APP_PATH}")
    module = importlib.util.module_from_spec(spec)

    def fake_text_input(label, **kwargs):
        if "OpenAI" in label:
            return "test-openai-key"
        if "Serp" in label:
            return "test-serp-key"
        return "Test destination"

    environment = {"AGNO_TELEMETRY": "false"}
    if openai_model is not None:
        environment["OPENAI_MODEL"] = openai_model

    with patch.dict(os.environ, environment, clear=True), patch.object(
        st, "session_state", _SessionState()
    ), patch.object(st, "title"), patch.object(st, "caption"), patch.object(
        st, "text_input", side_effect=fake_text_input
    ), patch.object(st, "number_input", return_value=7), patch.object(
        st, "columns", return_value=(_Column(), _Column())
    ), patch.object(st, "button", return_value=False), patch.object(
        st, "download_button"
    ):
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(module_name, None)

    return module


class OpenAIModelTests(unittest.TestCase):
    def test_default_model_is_used_by_every_agent(self):
        module = _load_app()

        for agent in (module.researcher, module.planner):
            with self.subTest(agent=agent.name):
                self.assertIsInstance(agent.model, OpenAIResponses)
                self.assertEqual(agent.model.id, "gpt-6-luna")

    def test_configured_model_is_used_by_every_agent(self):
        module = _load_app("test-model")

        for agent in (module.researcher, module.planner):
            with self.subTest(agent=agent.name):
                self.assertIsInstance(agent.model, OpenAIResponses)
                self.assertEqual(agent.model.id, "test-model")

    def test_blank_model_falls_back_to_default(self):
        module = _load_app("")

        for agent in (module.researcher, module.planner):
            with self.subTest(agent=agent.name):
                self.assertIsInstance(agent.model, OpenAIResponses)
                self.assertEqual(agent.model.id, "gpt-6-luna")

    def test_tool_agent_uses_responses_endpoint_and_lists_tool(self):
        module = _load_app()
        captured_requests = []

        def handle_request(request):
            captured_requests.append(request)
            response_body = {
                "id": "resp_test",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "error": None,
                "incomplete_details": None,
                "instructions": None,
                "max_output_tokens": None,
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
                                "text": "Mock travel research",
                                "annotations": [],
                            }
                        ],
                    }
                ],
                "parallel_tool_calls": True,
                "previous_response_id": None,
                "reasoning": {"effort": None, "summary": None},
                "store": True,
                "temperature": 1.0,
                "text": {"format": {"type": "text"}},
                "tool_choice": "auto",
                "tools": [],
                "top_p": 1.0,
                "truncation": "disabled",
                "usage": {
                    "input_tokens": 1,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 1,
                    "output_tokens_details": {"reasoning_tokens": 0},
                    "total_tokens": 2,
                },
            }
            return httpx.Response(200, json=response_body)

        with httpx.Client(transport=httpx.MockTransport(handle_request)) as client:
            module.researcher.model.http_client = client
            # Keep telemetry off and the default OpenAI base URL while the client is built.
            with patch.dict(os.environ, {"AGNO_TELEMETRY": "false"}, clear=True):
                module.researcher.run("Research Paris for a 2 day trip", stream=False)

        self.assertEqual(len(captured_requests), 1)
        request = captured_requests[0]
        self.assertEqual(request.url.path, "/v1/responses")
        body = json.loads(request.content)
        self.assertEqual(body["model"], "gpt-6-luna")
        self.assertIn("tools", body)
        self.assertTrue(body["tools"])
        self.assertTrue(any(tool.get("name") == "search_google" for tool in body["tools"]))


if __name__ == "__main__":
    unittest.main()
