"""Offline regression tests for env-configurable OpenAI model selection and tool calling."""

import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from langchain_core.messages import HumanMessage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rag_database_routing as app

APP_FILE = Path(__file__).with_name("rag_database_routing.py")


class OpenAIModelConfigTests(unittest.TestCase):
    def test_no_retired_gpt4o_reference_in_app(self):
        source = APP_FILE.read_text(encoding="utf-8")
        self.assertNotIn("gpt-4o", source)

    def test_get_openai_model_id_uses_default_when_unset_or_blank(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(app.get_openai_model_id(), app.DEFAULT_OPENAI_MODEL)
        with patch.dict(os.environ, {"OPENAI_MODEL": "   "}, clear=True):
            self.assertEqual(app.get_openai_model_id(), app.DEFAULT_OPENAI_MODEL)

    def test_get_openai_model_id_respects_env_override(self):
        with patch.dict(os.environ, {"OPENAI_MODEL": "  gpt-4.1-mini  "}, clear=True):
            self.assertEqual(app.get_openai_model_id(), "gpt-4.1-mini")

    def test_create_routing_agent_builds_real_agno_agent_with_responses_model(self):
        state = SimpleNamespace(openai_api_key="test-key")
        with (
            patch.dict(os.environ, {"OPENAI_MODEL": "gpt-6-luna", "AGNO_TELEMETRY": "false"}, clear=True),
            patch.object(app.st, "session_state", state),
        ):
            agent = app.create_routing_agent()

        self.assertIsInstance(agent, Agent)
        self.assertIsInstance(agent.model, OpenAIResponses)
        self.assertEqual(agent.model.id, "gpt-6-luna")
        self.assertEqual(agent.model.api_key, "test-key")

    def test_initialize_models_sets_per_session_key_and_gpt6_reasoning_effort(self):
        state = SimpleNamespace(
            openai_api_key="session-openai-key",
            qdrant_url="https://example.qdrant.tech",
            qdrant_api_key="qdrant-key",
            embeddings=None,
            llm=None,
            databases={},
        )
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(app.st, "session_state", state),
            patch.object(app, "OpenAIEmbeddings") as mock_embeddings,
            patch.object(app, "QdrantClient", return_value=MagicMock()),
            patch.object(app, "Qdrant"),
        ):
            ok = app.initialize_models()
            env_key = os.environ.get("OPENAI_API_KEY")

        self.assertTrue(ok)
        self.assertIsNone(env_key)
        mock_embeddings.assert_called_once_with(
            model="text-embedding-3-small",
            api_key="session-openai-key",
        )
        self.assertEqual(state.llm.model_name, app.DEFAULT_OPENAI_MODEL)
        self.assertEqual(state.llm.reasoning_effort, "none")
        self.assertEqual(state.llm.openai_api_key.get_secret_value(), "session-openai-key")

    def test_build_chat_model_omits_reasoning_effort_for_non_gpt6_override(self):
        llm = app.build_chat_model("gpt-4.1-mini", "session-openai-key")
        self.assertEqual(llm.model_name, "gpt-4.1-mini")
        self.assertIsNone(llm.reasoning_effort)

    def test_fallback_agent_sends_tool_bound_request_with_reasoning_effort_none(self):
        captured = []

        def handler(request):
            captured.append((request.url.path, json.loads(request.content)))
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-offline",
                    "object": "chat.completion",
                    "created": 1,
                    "model": app.DEFAULT_OPENAI_MODEL,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "Offline fallback answer"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                },
            )

        with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
            llm = app.build_chat_model(
                app.DEFAULT_OPENAI_MODEL,
                "session-openai-key",
                http_client=http_client,
            )
            fallback_agent = app.create_fallback_agent(llm)
            response = fallback_agent.invoke({"messages": [HumanMessage(content="Find release notes")]})

        self.assertEqual(response["messages"][-1].content, "Offline fallback answer")
        self.assertEqual(len(captured), 1)
        path, body = captured[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["model"], app.DEFAULT_OPENAI_MODEL)
        self.assertEqual(body["reasoning_effort"], "none")
        tool_names = {tool["function"]["name"] for tool in body.get("tools", [])}
        self.assertIn("web_research", tool_names)

    def test_route_query_raises_on_unsuccessful_agno_run(self):
        def fail_400(request):
            return httpx.Response(
                400,
                json={"error": {"message": "router unavailable", "type": "invalid_request_error"}},
            )

        state = SimpleNamespace(openai_api_key="session-openai-key", databases={})
        with (
            patch.dict(os.environ, {"AGNO_TELEMETRY": "false"}, clear=True),
            patch.object(app.st, "session_state", state),
            patch.object(app.st, "warning"),
            patch.object(app.st, "success"),
            httpx.Client(transport=httpx.MockTransport(fail_400)) as http_client,
        ):
            real_create = app.create_routing_agent

            def create_with_mock_http():
                agent = real_create()
                agent.model.http_client = http_client
                agent.model.client = None
                return agent

            with patch.object(app, "create_routing_agent", side_effect=create_with_mock_http):
                with self.assertRaisesRegex(RuntimeError, "router unavailable"):
                    app.route_query("What is the pricing?")

    def test_route_query_allows_completed_empty_no_match(self):
        def empty_ok(request):
            return httpx.Response(
                200,
                json={
                    "id": "resp_empty",
                    "object": "response",
                    "created_at": 1,
                    "status": "completed",
                    "error": None,
                    "incomplete_details": None,
                    "instructions": None,
                    "max_output_tokens": None,
                    "model": app.DEFAULT_OPENAI_MODEL,
                    "output": [
                        {
                            "id": "msg_empty",
                            "type": "message",
                            "status": "completed",
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "output_text",
                                    "annotations": [],
                                    "logprobs": [],
                                    "text": "",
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

        state = SimpleNamespace(openai_api_key="session-openai-key", databases={})
        with (
            patch.dict(os.environ, {"AGNO_TELEMETRY": "false"}, clear=True),
            patch.object(app.st, "session_state", state),
            patch.object(app.st, "warning"),
            patch.object(app.st, "success"),
            httpx.Client(transport=httpx.MockTransport(empty_ok)) as http_client,
        ):
            real_create = app.create_routing_agent

            def create_with_mock_http():
                agent = real_create()
                agent.model.http_client = http_client
                agent.model.client = None
                return agent

            with patch.object(app, "create_routing_agent", side_effect=create_with_mock_http):
                self.assertIsNone(app.route_query("What is the weather in Tokyo?"))


if __name__ == "__main__":
    unittest.main()
