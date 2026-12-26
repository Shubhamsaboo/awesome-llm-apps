"""Offline regression tests for the OpenAI model used by the launch agents."""

import importlib.util
import json
import os
import re
import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import streamlit as st
from agno.models.openai import OpenAIResponses

APP = Path(__file__).with_name("product_launch_intelligence_agent.py")
REQUIREMENTS = Path(__file__).with_name("requirements.txt")
DEFAULT_MODEL = "gpt-6-luna"


class _Context:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class OpenAIModelTests(unittest.TestCase):
    def load_app(self, model_override=None):
        self.assertTrue(APP.is_file(), f"Application file is missing: {APP}")
        environment = {
            "AGNO_TELEMETRY": "false",
        }
        if model_override is not None:
            environment["OPENAI_MODEL"] = model_override

        def text_input(label, **_kwargs):
            return {
                "OpenAI API Key": "offline-openai-key",
                "Firecrawl API Key": "offline-firecrawl-key",
                "Company Name": "",
                "Google API Key": "",
            }.get(label, "")

        context = _Context()
        sidebar = SimpleNamespace(
            header=Mock(), container=Mock(return_value=context), divider=Mock()
        )
        module_name = f"product_launch_intelligence_agent_test_{uuid4().hex}"
        spec = importlib.util.spec_from_file_location(module_name, APP)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)

        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, environment, clear=True))
            stack.enter_context(patch("dotenv.load_dotenv", return_value=False))
            stack.enter_context(patch.object(st, "sidebar", sidebar))
            stack.enter_context(patch.object(st, "session_state", _SessionState()))
            stack.enter_context(patch.object(st, "text_input", side_effect=text_input))
            stack.enter_context(patch.object(st, "container", return_value=context))
            stack.enter_context(patch.object(st, "expander", return_value=context))
            stack.enter_context(patch.object(st, "spinner", return_value=context))
            stack.enter_context(
                patch.object(st, "columns", side_effect=lambda widths: [context] * len(widths))
            )
            stack.enter_context(patch.object(st, "tabs", return_value=[context] * 4))
            stack.enter_context(patch.object(st, "button", return_value=False))
            for name in (
                "set_page_config",
                "warning",
                "title",
                "markdown",
                "divider",
                "subheader",
                "success",
                "info",
                "error",
                "download_button",
                "caption",
                "rerun",
            ):
                stack.enter_context(patch.object(st, name))
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            finally:
                sys.modules.pop(module_name, None)

        return module

    def assert_all_models(self, module, expected_id):
        models = [
            module.launch_analyst.model,
            module.sentiment_analyst.model,
            module.metrics_analyst.model,
            module.product_intelligence_team.model,
        ]
        self.assertEqual(len(models), 4)
        for model in models:
            self.assertIsInstance(model, OpenAIResponses)
            self.assertEqual(model.id, expected_id)

    def test_default_model_is_shared_by_agents_and_team(self):
        self.assert_all_models(self.load_app(), DEFAULT_MODEL)

    def test_configured_model_is_shared_by_agents_and_team(self):
        self.assert_all_models(self.load_app("  gpt-6-luna-test  "), "gpt-6-luna-test")

    def test_blank_model_falls_back_to_default(self):
        self.assert_all_models(self.load_app("  \t  "), DEFAULT_MODEL)

    def test_tool_agent_uses_responses_endpoint_and_sends_firecrawl_tools(self):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "id": "resp_offline",
                    "object": "response",
                    "created_at": 1,
                    "status": "completed",
                    "error": None,
                    "incomplete_details": None,
                    "instructions": None,
                    "max_output_tokens": None,
                    "model": DEFAULT_MODEL,
                    "output": [
                        {
                            "id": "msg_offline",
                            "type": "message",
                            "status": "completed",
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "output_text",
                                    "annotations": [],
                                    "logprobs": [],
                                    "text": "Offline response",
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
                    "user": None,
                    "metadata": {},
                },
            )

        with patch.dict(
            os.environ,
            {
                "AGNO_TELEMETRY": "false",
                "OPENAI_API_KEY": "offline-openai-key",
            },
            clear=True,
        ):
            module = self.load_app()
            model = module.launch_analyst.model
            with httpx.Client(transport=httpx.MockTransport(respond)) as client:
                model.http_client = client
                model.client = None
                result = module.launch_analyst.run("Analyze an offline launch.")

        self.assertEqual(result.content, "Offline response")
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(request.url.path, "/v1/responses")
        body = json.loads(request.content)
        self.assertEqual(body["model"], DEFAULT_MODEL)
        self.assertIn("tools", body)
        tool_names = {tool["name"] for tool in body["tools"]}
        self.assertTrue(
            {"search_web", "crawl_website", "scrape_website"}.issubset(tool_names),
            f"Firecrawl tools missing from request: {sorted(tool_names)}",
        )

    def test_requirements_include_supported_openai_floor(self):
        self.assertTrue(REQUIREMENTS.is_file(), f"Requirements file is missing: {REQUIREMENTS}")
        requirements = REQUIREMENTS.read_text(encoding="utf-8")
        self.assertRegex(requirements, r"(?m)^openai\s*>=\s*1\.106\.0\s*$")
        floors = re.findall(r"(?m)^openai\s*>=\s*([0-9.]+)\s*$", requirements)
        self.assertEqual(floors, ["1.106.0"])


if __name__ == "__main__":
    unittest.main()
