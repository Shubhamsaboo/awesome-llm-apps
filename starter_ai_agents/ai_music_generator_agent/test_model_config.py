"""Offline regression tests for Music Generator Agent model config and error handling."""

import importlib.util
import json
import os
import sys
import types
import unittest
from contextlib import ExitStack, nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import streamlit as st
from agno.agent import Agent
from agno.models.openai import OpenAIResponses

APP_PATH = Path(__file__).with_name("music_generator_agent.py")
DEFAULT_MODEL = "gpt-6-luna"


def _completed_response(text: str, model: str = DEFAULT_MODEL) -> httpx.Response:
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
            "model": model,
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
                            "text": text,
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


def _run_app(*, env_model: str | None = None, click_generate: bool = False, transport_handler=None):
    env = {"AGNO_TELEMETRY": "false"}
    if env_model is not None:
        env["OPENAI_MODEL"] = env_model

    captured_agents = []
    requests_sent = []
    real_agent = Agent

    def build_agent(*args, **kwargs):
        agent = real_agent(*args, **kwargs)
        if transport_handler is not None:
            agent.model.http_client = http_client
            agent.model.client = None
        captured_agents.append(agent)
        return agent

    def wrapped_handler(request):
        requests_sent.append(request)
        return transport_handler(request)

    st_error = Mock()
    st_success = Mock()
    requests_get = Mock()

    with ExitStack() as stack:
        http_client = (
            stack.enter_context(httpx.Client(transport=httpx.MockTransport(wrapped_handler)))
            if transport_handler is not None
            else None
        )

        stack.enter_context(patch.dict(os.environ, env, clear=True))
        stack.enter_context(patch("agno.agent.Agent", side_effect=build_agent))
        stack.enter_context(patch("requests.get", requests_get))
        stack.enter_context(patch.object(st.sidebar, "title", Mock()))
        stack.enter_context(patch.object(st.sidebar, "warning", Mock()))
        stack.enter_context(
            patch.object(
                st.sidebar,
                "text_input",
                side_effect=["sk-test-openai", "ml-test-key"],
            )
        )
        stack.enter_context(patch.object(st, "title", Mock()))
        stack.enter_context(
            patch.object(st, "text_area", return_value="Generate a 30 second classical piece")
        )
        stack.enter_context(patch.object(st, "button", return_value=click_generate))
        stack.enter_context(patch.object(st, "spinner", side_effect=lambda *a, **kw: nullcontext()))
        stack.enter_context(patch.object(st, "warning", Mock()))
        stack.enter_context(patch.object(st, "error", st_error))
        stack.enter_context(patch.object(st, "success", st_success))
        stack.enter_context(patch.object(st, "audio", Mock()))
        stack.enter_context(patch.object(st, "download_button", Mock()))
        stack.enter_context(patch.object(st, "write", Mock()))

        module_name = f"music_generator_test_{id(captured_agents)}"
        spec = importlib.util.spec_from_file_location(module_name, APP_PATH)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(module_name, None)

    return types.SimpleNamespace(
        agents=captured_agents,
        requests=requests_sent,
        error=st_error,
        success=st_success,
        requests_get=requests_get,
    )


class MusicGeneratorModelConfigTests(unittest.TestCase):
    def test_default_and_blank_model_use_openai_responses(self):
        for configured in (None, "", "  \t  "):
            with self.subTest(configured=configured):
                run = _run_app(env_model=configured)
                self.assertEqual(len(run.agents), 1)
                model = run.agents[0].model
                self.assertIsInstance(model, OpenAIResponses)
                self.assertEqual(model.id, DEFAULT_MODEL)

    def test_configured_model_override_is_used(self):
        run = _run_app(env_model="  custom-music-model  ")
        self.assertIsInstance(run.agents[0].model, OpenAIResponses)
        self.assertEqual(run.agents[0].model.id, "custom-music-model")

    def test_agent_uses_responses_endpoint_and_sends_modelslab_tool(self):
        run = _run_app(
            click_generate=True,
            transport_handler=lambda req: _completed_response("Finished without audio."),
        )
        self.assertEqual(len(run.requests), 1)
        request = run.requests[0]
        self.assertEqual(request.url.path, "/v1/responses")
        self.assertNotEqual(request.url.path, "/v1/chat/completions")
        body = json.loads(request.content)
        self.assertEqual(body["model"], DEFAULT_MODEL)
        tool_names = {tool["name"] for tool in body.get("tools", [])}
        self.assertIn("generate_media", tool_names)

    def test_failed_model_request_surfaces_provider_error(self):
        def fail_400(request):
            return httpx.Response(
                400,
                json={"error": {"message": "PROBE400 bad request", "type": "invalid_request_error"}},
            )

        run = _run_app(click_generate=True, transport_handler=fail_400)
        self.assertEqual(len(run.requests), 1)
        run.requests_get.assert_not_called()
        run.success.assert_not_called()
        run.error.assert_called_once()
        message = run.error.call_args.args[0]
        self.assertIn("PROBE400", message)
        self.assertNotIn("No audio generated", message)


if __name__ == "__main__":
    unittest.main()
