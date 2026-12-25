"""Offline regression tests for the OpenAI model used by the data analyst."""

import importlib.util
import json
import os
import sys
import unittest
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import streamlit as st
from agno.models.openai import OpenAIResponses

APP_PATH = Path(__file__).with_name("ai_data_analyst.py")
DEFAULT_MODEL = "gpt-6-luna"


class _Context:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def _load_app(model_override=None):
    if not APP_PATH.is_file():
        raise FileNotFoundError(f"App file is missing: {APP_PATH}")

    uploaded_file = BytesIO(b"category,total\nA,1\nB,3\n")
    uploaded_file.name = "example.csv"
    environment = {"AGNO_TELEMETRY": "false"}
    if model_override is not None:
        environment["OPENAI_MODEL"] = model_override

    module_name = f"_test_ai_data_analyst_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, APP_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load app module from {APP_PATH}")
    module = importlib.util.module_from_spec(spec)
    context = _Context()

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, environment, clear=True))
        stack.enter_context(patch.object(st, "sidebar", context))
        stack.enter_context(patch.object(st, "session_state", _SessionState()))
        stack.enter_context(patch.object(st, "text_input", return_value="offline-key"))
        stack.enter_context(patch.object(st, "file_uploader", return_value=uploaded_file))
        stack.enter_context(patch.object(st, "expander", return_value=context))
        stack.enter_context(patch.object(st, "selectbox", side_effect=["total", None]))
        stack.enter_context(patch.object(st, "radio", return_value="Line"))
        stack.enter_context(patch.object(st, "text_area", return_value=""))
        stack.enter_context(patch.object(st, "button", return_value=False))
        for name in (
            "title",
            "header",
            "success",
            "warning",
            "error",
            "write",
            "dataframe",
            "line_chart",
            "bar_chart",
            "info",
        ):
            stack.enter_context(patch.object(st, name, Mock()))
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(module_name, None)

    return module


class OpenAIModelTests(unittest.TestCase):
    def test_default_model_uses_openai_responses(self):
        model = _load_app().data_analyst_agent.model

        self.assertIsInstance(model, OpenAIResponses)
        self.assertEqual(model.id, DEFAULT_MODEL)

    def test_configured_model_is_used(self):
        model = _load_app("test-model").data_analyst_agent.model

        self.assertIsInstance(model, OpenAIResponses)
        self.assertEqual(model.id, "test-model")

    def test_blank_model_falls_back_to_default(self):
        model = _load_app("  \t  ").data_analyst_agent.model

        self.assertIsInstance(model, OpenAIResponses)
        self.assertEqual(model.id, DEFAULT_MODEL)

    def test_agent_uses_responses_endpoint_and_sends_duckdb_tools(self):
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
                                    "text": "Offline analysis",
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

        with patch.dict(os.environ, {"AGNO_TELEMETRY": "false"}, clear=True):
            module = _load_app()
            model = module.data_analyst_agent.model
            with httpx.Client(transport=httpx.MockTransport(respond)) as client:
                model.http_client = client
                model.client = None
                result = module.data_analyst_agent.run("Summarize the uploaded data.")

        self.assertEqual(result.content, "Offline analysis")
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(request.url.path, "/v1/responses")
        self.assertNotEqual(request.url.path, "/v1/chat/completions")
        body = json.loads(request.content)
        self.assertEqual(body["model"], DEFAULT_MODEL)
        self.assertIn("tools", body)
        tool_names = {tool["name"] for tool in body["tools"]}
        self.assertTrue(
            {"run_query", "show_tables", "describe_table"}.issubset(tool_names),
            f"DuckDB tools missing from request: {sorted(tool_names)}",
        )


if __name__ == "__main__":
    unittest.main()
