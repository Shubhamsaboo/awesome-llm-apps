"""Offline checks for the Chat Completions payload: python -m unittest test_request_payload."""

import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import openai_remote_mcp_bridge as bridge


def run_bridge_capturing_requests(model):
    """Run one tool round-trip against fakes and return every provider request."""
    session, client = MagicMock(), MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    session.initialize = AsyncMock()
    session.list_tools = AsyncMock(return_value=SimpleNamespace(
        tools=[SimpleNamespace(name="search", description="Search", inputSchema={"type": "object"})],
        nextCursor=None,
    ))
    session.call_tool = AsyncMock(return_value=SimpleNamespace(content=[], isError=False))
    tool_call = SimpleNamespace(
        id="call-1", type="function", function=SimpleNamespace(name="search", arguments="{}")
    )
    requests = []

    async def respond(**request):
        requests.append(request)
        if len(requests) == 1:
            message = SimpleNamespace(content=None, tool_calls=[tool_call])
        else:
            message = SimpleNamespace(content="done", tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.chat.completions.create = respond
    transport = MagicMock()
    transport.__aenter__ = AsyncMock(return_value=(None, None, None))
    transport.__aexit__ = AsyncMock(return_value=False)
    with (
        patch.object(bridge, "streamable_http_client", return_value=transport),
        patch.object(bridge, "ClientSession", return_value=session),
        patch.object(bridge, "AsyncOpenAI", return_value=client),
        patch("builtins.print"),
    ):
        answer = asyncio.run(
            bridge.run_bridge("Find sources", "test", model, "https://example.com/mcp", None, 1)
        )
    assert answer == "done"
    return requests


class ReasoningOptionTests(unittest.TestCase):
    def test_default_model_is_luna_with_reasoning_disabled(self):
        self.assertEqual(
            bridge.chat_reasoning_options(bridge.DEFAULT_MODEL), {"reasoning_effort": "none"}
        )

    def test_luna_snapshots_and_spellings_disable_reasoning(self):
        for model in ("gpt-6-luna", "gpt-6-luna-2026-11-05", "GPT-6-Luna", "  gpt-6-luna  "):
            with self.subTest(model=model):
                self.assertEqual(
                    bridge.chat_reasoning_options(model), {"reasoning_effort": "none"}
                )

    def test_other_models_get_no_reasoning_override(self):
        # gpt-6.2-sol rejects "none"; gpt-4o-mini rejects the parameter itself.
        for model in ("gpt-6.2-sol", "gpt-5.6-sol", "gpt-6.1-luna", "gpt-4o-mini", "my-gpt-6-luna", ""):
            with self.subTest(model=model):
                self.assertEqual(bridge.chat_reasoning_options(model), {})


class RequestPayloadTests(unittest.TestCase):
    def test_luna_tool_request_disables_reasoning(self):
        first, final = run_bridge_capturing_requests("gpt-6-luna")
        self.assertEqual(first["model"], "gpt-6-luna")
        self.assertEqual(first["reasoning_effort"], "none")
        self.assertEqual(first["tool_choice"], "auto")
        self.assertEqual(first["tools"][0]["function"]["name"], "search")
        # The no-tools turn replays tool messages, so it keeps the same setting.
        self.assertNotIn("tools", final)
        self.assertEqual(final["reasoning_effort"], "none")

    def test_luna_request_never_sends_sampling_parameters(self):
        for request in run_bridge_capturing_requests("gpt-6-luna"):
            self.assertNotIn("temperature", request)
            self.assertNotIn("top_p", request)

    def test_other_models_keep_their_original_payload(self):
        for model in ("gpt-6.2-sol", "gpt-4o-mini"):
            with self.subTest(model=model):
                first, final = run_bridge_capturing_requests(model)
                self.assertIn("tools", first)
                self.assertNotIn("reasoning_effort", first)
                self.assertNotIn("reasoning_effort", final)


if __name__ == "__main__":
    unittest.main()
