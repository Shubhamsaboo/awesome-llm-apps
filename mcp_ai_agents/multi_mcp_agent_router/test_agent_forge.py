"""MCP connection ownership and tool-result forwarding regressions."""

import asyncio
from contextlib import asynccontextmanager
import os
import re
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, call, patch

from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

import agent_forge as forge


class AgentForgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_mcp_servers_skips_thinking_block(self):
        client = MagicMock()
        client.messages.create.return_value = SimpleNamespace(content=[
            SimpleNamespace(type="thinking", thinking="..."),
            SimpleNamespace(type="text", text="hello"),
        ])
        agent = forge.Agent("Test", "Test agent", "Answer the query")

        answer = await forge.run_agent_async(client, agent, "Hello", [])

        self.assertEqual(answer, "hello")
        self.assertEqual(client.messages.create.call_args.kwargs["model"], "claude-sonnet-5-5")
        self.assertEqual(
            client.messages.create.call_args.kwargs["thinking"],
            {"type": "between_tools"},
        )

    async def test_no_mcp_servers_without_text_returns_fallback(self):
        client = MagicMock()
        client.messages.create.return_value = SimpleNamespace(content=[
            SimpleNamespace(type="thinking", thinking="..."),
        ])
        agent = forge.Agent("Test", "Test agent", "Answer the query")

        answer = await forge.run_agent_async(client, agent, "Hello", [])

        self.assertEqual(answer, "No response generated.")

    async def connect(self, events, failure=None, pages=None, listings=None, servers=None, started=None):
        @asynccontextmanager
        async def transport(params):
            events.append(f"open {params.command}")
            if started is not None:
                started[params.command] = params
            try:
                yield params.command, None
            finally:
                events.append(f"close {params.command}")

        @asynccontextmanager
        async def session(name, _):
            events.append(f"enter {name}")
            initialize = AsyncMock()
            list_tools = AsyncMock(return_value=ListToolsResult(tools=[
                Tool(name=name, description="Example tool", inputSchema={"type": "object"}),
            ]))
            if pages and name in pages:
                list_tools.side_effect = pages[name]
            if listings is not None:
                listings[name] = list_tools
            if name == "second":
                if failure == "initialize":
                    initialize.side_effect = RuntimeError("initialize failed")
                elif failure == "tools":
                    list_tools.side_effect = RuntimeError("list_tools failed")
                elif failure == "cancel":
                    initialize.side_effect = asyncio.CancelledError()
            try:
                yield SimpleNamespace(initialize=initialize, list_tools=list_tools)
            finally:
                events.append(f"exit {name}")

        agent = forge.Agent("Test", "Test agent", "Use the tools", mcp_servers=servers or [
            {"command": "first"}, {"command": "second"},
        ])
        with patch.object(forge, "stdio_client", transport), patch.object(forge, "ClientSession", session):
            return await forge.connect_mcp_servers(agent)

    async def test_failed_or_cancelled_startup_closes_all_connections(self):
        for failure in ("initialize", "tools", "cancel"):
            with self.subTest(failure=failure):
                events = []
                error = asyncio.CancelledError if failure == "cancel" else RuntimeError
                with self.assertRaises(error):
                    await self.connect(events, failure)
                self.assertEqual(events[-4:], [
                    "exit second", "close second", "exit first", "close first",
                ])

    async def test_success_transfers_connection_ownership_to_caller(self):
        events = []
        stack, tools, sessions = await self.connect(events)
        try:
            self.assertEqual([tool["name"] for tool in tools], ["first", "second"])
            self.assertEqual(set(sessions), {"first", "second"})
            self.assertEqual(events, ["open first", "enter first", "open second", "enter second"])
        finally:
            await stack.aclose()
        self.assertEqual(events[-4:], ["exit second", "close second", "exit first", "close first"])

    async def test_discovers_all_pages_and_keeps_the_owning_session(self):
        events, listings = [], {}
        pages = {"first": [
            ListToolsResult(tools=[Tool(name="first", inputSchema={"type": "object"})], nextCursor="page-2"),
            ListToolsResult(tools=[Tool(name="later", inputSchema={"type": "object"})]),
        ]}
        stack, tools, sessions = await self.connect(events, pages=pages, listings=listings)
        try:
            self.assertEqual([tool["name"] for tool in tools], ["first", "later", "second"])
            self.assertIs(sessions["later"], sessions["first"])
            self.assertIsNot(sessions["later"], sessions["second"])
            self.assertEqual(listings["first"].await_args_list, [call(), call(cursor="page-2")])
        finally:
            await stack.aclose()

    async def test_duplicate_names_are_rejected_before_dispatch(self):
        shared = Tool(name="shared", inputSchema={"type": "object"})
        for across_servers in (False, True):
            with self.subTest(across_servers=across_servers):
                events = []
                pages = {
                    "first": [ListToolsResult(tools=[shared], nextCursor=None if across_servers else "page-2")],
                    "second": [ListToolsResult(tools=[shared])],
                }
                if not across_servers:
                    pages["first"].append(ListToolsResult(tools=[shared]))
                with self.assertRaisesRegex(ValueError, "Duplicate MCP tool name.*shared"):
                    await self.connect(events, pages=pages)
                for name in ("first", "second"):
                    self.assertEqual(events.count(f"open {name}"), events.count(f"close {name}"))
                    self.assertEqual(events.count(f"enter {name}"), events.count(f"exit {name}"))

    async def test_repeated_page_cursor_fails_without_leaking_connections(self):
        events, listings = [], {}
        pages = {"first": [
            ListToolsResult(tools=[Tool(name="first", inputSchema={"type": "object"})], nextCursor="page-2"),
            ListToolsResult(tools=[Tool(name="later", inputSchema={"type": "object"})], nextCursor="page-2"),
        ]}
        with self.assertRaisesRegex(ValueError, "Repeated MCP tools cursor"):
            await self.connect(events, pages=pages, listings=listings)
        self.assertEqual(listings["first"].await_count, 2)
        self.assertEqual(events, ["open first", "enter first", "exit first", "close first"])

    async def test_tool_error_flag_reaches_model_with_original_content(self):
        for is_error in (True, False):
            with self.subTest(is_error=is_error):
                result = CallToolResult(
                    content=[TextContent(type="text", text="Tool response")], isError=is_error,
                )
                session = SimpleNamespace(call_tool=AsyncMock(return_value=result))
                stack = SimpleNamespace(aclose=AsyncMock())
                connect = AsyncMock(return_value=(stack, [], {"lookup": session}))
                tool_call = SimpleNamespace(type="tool_use", id="call-1", name="lookup", input={})
                client = MagicMock()
                client.messages.create.side_effect = [
                    SimpleNamespace(stop_reason="tool_use", content=[tool_call]),
                    SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(text="Done")]),
                ]
                agent = forge.Agent("Test", "Test agent", "Use the tools", mcp_servers=[{"command": "test"}])
                with patch.object(forge, "connect_mcp_servers", connect):
                    answer = await forge.run_agent_async(client, agent, "Find a document", [])

                block = client.messages.create.call_args.kwargs["messages"][-1]["content"][0]
                self.assertEqual(block.get("is_error", False), is_error)
                self.assertEqual(block["tool_use_id"], "call-1")
                self.assertEqual(block["content"], "Tool response")
                self.assertEqual(answer, "Done")
                for call in client.messages.create.call_args_list:
                    self.assertEqual(call.kwargs["model"], "claude-sonnet-5-5")
                    self.assertEqual(call.kwargs["thinking"], {"type": "between_tools"})
                session.call_tool.assert_awaited_once_with("lookup", {})
                stack.aclose.assert_awaited_once()

    async def test_mcp_servers_do_not_inherit_this_process_secrets(self):
        events, started = [], {}
        servers = [
            {"command": "first"},
            {"command": "second", "inherit_env": ["GITHUB_PERSONAL_ACCESS_TOKEN"], "env": {"EXTRA": "1"}},
        ]
        secrets = {"ANTHROPIC_API_KEY": "model-key", "GITHUB_PERSONAL_ACCESS_TOKEN": "github-token"}
        with patch.dict(os.environ, secrets):
            stack, _, _ = await self.connect(events, servers=servers, started=started)
        await stack.aclose()

        first, second = started["first"].env, started["second"].env
        self.assertIn("PATH", first)
        self.assertNotIn("ANTHROPIC_API_KEY", first)
        self.assertNotIn("ANTHROPIC_API_KEY", second)
        self.assertNotIn("GITHUB_PERSONAL_ACCESS_TOKEN", first)
        self.assertEqual(second["GITHUB_PERSONAL_ACCESS_TOKEN"], "github-token")
        self.assertEqual(second["EXTRA"], "1")

    def test_bundled_servers_run_a_pinned_version_not_whatever_is_latest(self):
        pinned = re.compile(r".+(@|==)\d+(\.\d+)+$")
        for agent in forge.AGENTS.values():
            for server in agent.mcp_servers:
                package = next(arg for arg in server["args"] if not arg.startswith("-"))
                self.assertRegex(package, pinned, f"{agent.name}: {server['name']}")

    async def test_tool_loop_stops_at_the_round_limit(self):
        result = CallToolResult(content=[TextContent(type="text", text="again")])
        session = SimpleNamespace(call_tool=AsyncMock(return_value=result))
        stack = SimpleNamespace(aclose=AsyncMock())
        connect = AsyncMock(return_value=(stack, [], {"lookup": session}))
        tool_call = SimpleNamespace(type="tool_use", id="call-1", name="lookup", input={})
        client = MagicMock()

        def create(**kwargs):
            if client.messages.create.call_count > 10:
                raise AssertionError("the tool loop did not stop")
            return SimpleNamespace(stop_reason="tool_use", content=[tool_call])

        client.messages.create.side_effect = create
        agent = forge.Agent("Test", "Test agent", "Use the tools", mcp_servers=[{"command": "test"}])
        with patch.object(forge, "connect_mcp_servers", connect), \
                patch.object(forge, "MAX_TOOL_ROUNDS", 3, create=True):
            answer = await forge.run_agent_async(client, agent, "Loop", [])

        self.assertEqual(client.messages.create.call_count, 4)
        self.assertEqual(session.call_tool.await_count, 3)
        self.assertIn("3 tool rounds", answer)
        stack.aclose.assert_awaited_once()

    async def test_model_calls_run_off_the_event_loop(self):
        on_loop = []

        def create(**kwargs):
            try:
                asyncio.get_running_loop()
                on_loop.append(True)
            except RuntimeError:
                on_loop.append(False)
            if kwargs.get("tools") is not None and len(on_loop) == 2:
                tool_call = SimpleNamespace(type="tool_use", id="call-1", name="lookup", input={})
                return SimpleNamespace(stop_reason="tool_use", content=[tool_call])
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Done")])

        client = MagicMock()
        client.messages.create.side_effect = create
        await forge.run_agent_async(client, forge.Agent("Test", "Test agent", "Answer"), "Hello", [])

        result = CallToolResult(content=[TextContent(type="text", text="ok")])
        session = SimpleNamespace(call_tool=AsyncMock(return_value=result))
        connect = AsyncMock(return_value=(SimpleNamespace(aclose=AsyncMock()), [], {"lookup": session}))
        agent = forge.Agent("Test", "Test agent", "Use the tools", mcp_servers=[{"command": "test"}])
        with patch.object(forge, "connect_mcp_servers", connect):
            await forge.run_agent_async(client, agent, "Find", [])

        self.assertEqual(on_loop, [False, False, False])


if __name__ == "__main__":
    unittest.main()
