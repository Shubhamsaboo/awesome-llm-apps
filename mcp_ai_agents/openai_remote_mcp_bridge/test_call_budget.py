import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import openai_remote_mcp_bridge as bridge


class CallBudgetTests(unittest.TestCase):
    def run_responses(self, final_content):
        session, client = MagicMock(), MagicMock()
        session.__aenter__ = AsyncMock(return_value=session)
        session.__aexit__ = AsyncMock(return_value=False)
        session.initialize = AsyncMock()
        session.list_tools = AsyncMock(return_value=SimpleNamespace(
            tools=[SimpleNamespace(name="search", description="Search", inputSchema={"type": "object"})],
            nextCursor=None,
        ))
        session.call_tool = AsyncMock(return_value=SimpleNamespace(content=[], isError=False))
        tool_call = SimpleNamespace(id="call-1", type="function", function=SimpleNamespace(name="search", arguments="{}"))
        calls = []

        async def respond(**request):
            calls.append(request)
            if len(calls) > 2:
                raise AssertionError("An exhausted run made another provider request")
            message = SimpleNamespace(content=final_content, tool_calls=None) if len(calls) == 2 and final_content else SimpleNamespace(content=None, tool_calls=[tool_call])
            return SimpleNamespace(choices=[SimpleNamespace(message=message)])

        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.chat.completions.create = respond
        transport = MagicMock()
        transport.__aenter__ = AsyncMock(return_value=(None, None, None))
        transport.__aexit__ = AsyncMock(return_value=False)
        with patch.object(bridge, "streamable_http_client", return_value=transport), patch.object(bridge, "ClientSession", return_value=session), patch.object(bridge, "AsyncOpenAI", return_value=client):
            try:
                return asyncio.run(bridge.run_bridge("Find sources", "test", "test-model", "https://example.com/mcp", None, 1))
            finally:
                self.assertEqual(len(calls), 2)
                self.assertNotIn("tools", calls[-1])
                session.call_tool.assert_awaited_once()
                session.__aexit__.assert_awaited_once()
                client.__aexit__.assert_awaited_once()

    def test_tool_calls_after_final_request_terminate_the_run(self):
        with self.assertRaisesRegex(RuntimeError, "budget"):
            self.run_responses(None)

    def test_final_text_after_exhausting_budget_is_returned(self):
        self.assertEqual(self.run_responses("Sources found"), "Sources found")


if __name__ == "__main__":
    unittest.main()
