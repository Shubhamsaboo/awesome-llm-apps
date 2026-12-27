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

APP_PATH = Path(__file__).with_name("journalist_agent.py")


def load_app(openai_model=None):
    if not APP_PATH.is_file():
        raise FileNotFoundError(f"App file is missing: {APP_PATH}")

    module_name = "_ai_journalist_agent_under_test"
    spec = importlib.util.spec_from_file_location(module_name, APP_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load app module from {APP_PATH}")
    module = importlib.util.module_from_spec(spec)
    environment = {"AGNO_TELEMETRY": "false"}
    if openai_model is not None:
        environment["OPENAI_MODEL"] = openai_model

    old_module = sys.modules.get(module_name)
    try:
        with (
            patch.dict(os.environ, environment, clear=True),
            patch.object(st, "title"),
            patch.object(st, "caption"),
            patch.object(st, "text_input", side_effect=["fake-openai-key", "fake-serp-key", ""]),
        ):
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
    finally:
        if old_module is None:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = old_module
    return module


class OpenAIModelTest(unittest.TestCase):
    def assert_all_models(self, module, expected_id):
        models = [module.searcher.model, module.writer.model, module.editor.model]
        self.assertEqual(len(module.editor.members), 2)
        models.extend(member.model for member in module.editor.members)
        for model in models:
            with self.subTest(model=model):
                self.assertIsInstance(model, OpenAIResponses)
                self.assertEqual(model.id, expected_id)

    def test_default_model(self):
        self.assert_all_models(load_app(), "gpt-6-luna")

    def test_configured_model(self):
        self.assert_all_models(load_app("gpt-6-luna-preview"), "gpt-6-luna-preview")

    def test_blank_model_falls_back(self):
        self.assert_all_models(load_app(""), "gpt-6-luna")

    def test_searcher_uses_responses_api_and_sends_tools(self):
        module = load_app()
        requests = []

        def handle_request(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "id": "resp_test",
                    "object": "response",
                    "created_at": 0,
                    "status": "completed",
                    "model": "gpt-6-luna",
                    "output": [],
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
                request=request,
            )

        module.searcher.model.client = None
        module.searcher.model.http_client = httpx.Client(
            transport=httpx.MockTransport(handle_request)
        )
        # Keep telemetry off and the default OpenAI base URL while the client is built.
        with patch.dict(os.environ, {"AGNO_TELEMETRY": "false"}, clear=True):
            module.searcher.run("Write about offline testing", stream=False)

        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(request.url.path, "/v1/responses")
        payload = json.loads(request.content)
        self.assertEqual(payload["model"], "gpt-6-luna")
        tool_names = {tool.get("name") for tool in payload.get("tools", [])}
        self.assertIn("search_google", tool_names, payload)


if __name__ == "__main__":
    unittest.main()
