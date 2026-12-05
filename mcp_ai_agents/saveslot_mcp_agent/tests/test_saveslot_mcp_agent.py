"""Deterministic offline unit tests for the SaveSlot MCP Agent."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from saveslot_mcp_agent.agent import run_agent_turn
from saveslot_mcp_agent.config import AgentConfig
from saveslot_mcp_agent.mcp_bridge import (
    discover_saveslot_tools,
    extract_tool_result_text,
    is_write_tool,
    mcp_tool_to_openai_tool,
    parse_tool_arguments,
    truncate_text,
)


def _tool(name: str, description: str = "desc") -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        description=description,
        inputSchema={
            "type": "object",
            "properties": {"slot": {"type": "string"}},
        },
    )


class _FakeMCPSession:
    def __init__(
        self,
        tools: list[Any],
        responses: dict[str, Any] | None = None,
        *,
        delay_seconds: float = 0.0,
        repeat_cursor: bool = False,
    ) -> None:
        self._tools = tools
        self._responses = responses or {}
        self._delay_seconds = delay_seconds
        self._repeat_cursor = repeat_cursor
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def list_tools(self, cursor: str | None = None) -> SimpleNamespace:
        if self._repeat_cursor:
            return SimpleNamespace(tools=self._tools, nextCursor="loop")
        return SimpleNamespace(tools=self._tools, nextCursor=None)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        if self._delay_seconds > 0:
            await asyncio.sleep(self._delay_seconds)
        return self._responses[name]


class _FakeCompletions:
    def __init__(self, script: list[Any]) -> None:
        self._script = list(script)
        self.requests: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.requests.append(kwargs)
        return self._script.pop(0)


def _fake_llm(script: list[Any]) -> SimpleNamespace:
    completions = _FakeCompletions(script)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions))


def _completion_with_tool_call(call_id: str, name: str, args: dict[str, Any]) -> SimpleNamespace:
    tc = SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )
    msg = SimpleNamespace(content="", tool_calls=[tc])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _completion_with_text(text: str) -> SimpleNamespace:
    msg = SimpleNamespace(content=text, tool_calls=[])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def test_config_from_env_validates_and_strips_empty_token() -> None:
    cfg = AgentConfig.from_env(
        {
            "OPENAI_API_KEY": "sk-test",
            "OPENAI_MODEL": "gpt-4.1-mini",
            "SAVESLOT_TOKEN": "   ",
            "SAVESLOT_MAX_TOOL_ROUNDS": "5",
            "SAVESLOT_TOOL_TIMEOUT_SECONDS": "12.5",
        }
    )
    assert cfg.openai_model == "gpt-4.1-mini"
    assert cfg.saveslot_token is None
    assert cfg.max_tool_rounds == 5
    assert cfg.tool_timeout_seconds == 12.5

    child_env = cfg.build_mcp_env({"PATH": "/usr/bin", "SAVESLOT_TOKEN": "  "})
    assert "SAVESLOT_TOKEN" not in child_env


def test_config_rejects_missing_key_and_invalid_bounds() -> None:
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        AgentConfig.from_env({})

    with pytest.raises(ValueError, match="SAVESLOT_MAX_TOOL_ROUNDS"):
        AgentConfig.from_env({"OPENAI_API_KEY": "sk-test", "SAVESLOT_MAX_TOOL_ROUNDS": "0"})

    with pytest.raises(ValueError, match="SAVESLOT_TOOL_TIMEOUT_SECONDS"):
        AgentConfig.from_env(
            {"OPENAI_API_KEY": "sk-test", "SAVESLOT_TOOL_TIMEOUT_SECONDS": "-1"}
        )


def test_discover_tools_filters_write_tools_in_read_only_mode() -> None:
    session = _FakeMCPSession(
        [
            _tool("saveslot_catalog"),
            _tool("saveslot_sql"),
            _tool("saveslot_write"),
            _tool("saveslot_resolve"),
        ]
    )
    read_only_tools = asyncio.run(discover_saveslot_tools(session, read_only=True))
    assert [t.name for t in read_only_tools] == ["saveslot_catalog", "saveslot_sql"]
    assert is_write_tool("saveslot_write")
    assert not is_write_tool("saveslot_history")


def test_discover_tools_detects_repeated_cursor() -> None:
    session = _FakeMCPSession([_tool("saveslot_catalog")], repeat_cursor=True)
    with pytest.raises(ValueError, match="repeated a pagination cursor"):
        asyncio.run(discover_saveslot_tools(session))


def test_mcp_tool_to_openai_tool_and_argument_parsing() -> None:
    converted = mcp_tool_to_openai_tool(_tool("saveslot_query", "Query rows"))
    assert converted["type"] == "function"
    assert converted["function"]["name"] == "saveslot_query"
    assert converted["function"]["parameters"]["type"] == "object"

    parsed, err = parse_tool_arguments('{"slot": "ledger"}')
    assert err is None
    assert parsed == {"slot": "ledger"}

    parsed_bad, err_bad = parse_tool_arguments("[1, 2]")
    assert parsed_bad is None
    assert err_bad is not None


def test_extract_tool_result_text_bounds_output_and_marks_errors() -> None:
    result = SimpleNamespace(
        isError=True,
        content=[SimpleNamespace(type="text", text="x" * 100)],
    )
    rendered = extract_tool_result_text(result, max_chars=40)
    assert rendered.startswith("[MCP tool error]")
    assert "[truncated " in rendered
    assert truncate_text("abc", 10) == "abc"


def test_run_agent_turn_executes_tool_and_returns_answer() -> None:
    session = _FakeMCPSession(
        [_tool("saveslot_catalog"), _tool("saveslot_sql")],
        responses={
            "saveslot_sql": SimpleNamespace(
                isError=False,
                content=[SimpleNamespace(type="text", text="total: 141.83 EUR")],
            )
        },
    )
    llm = _fake_llm(
        [
            _completion_with_tool_call("call_1", "saveslot_sql", {"slot": "ledger"}),
            _completion_with_text("Total spending is 141.83 EUR."),
        ]
    )
    cfg = AgentConfig(openai_api_key="sk-test")

    result = asyncio.run(
        run_agent_turn("How much did I spend?", llm_client=llm, mcp_session=session, config=cfg)
    )
    assert result.answer == "Total spending is 141.83 EUR."
    assert result.rounds_used == 2
    assert len(result.traces) == 1
    assert result.traces[0].tool_name == "saveslot_sql"
    assert not result.traces[0].blocked
    assert session.calls == [("saveslot_sql", {"slot": "ledger"})]


def test_run_agent_turn_blocks_write_tool_in_read_only_mode() -> None:
    session = _FakeMCPSession(
        [_tool("saveslot_catalog"), _tool("saveslot_write")],
        responses={},
    )
    llm = _fake_llm(
        [
            _completion_with_tool_call("call_1", "saveslot_write", {"slot": "ledger"}),
            _completion_with_text("Write blocked because read-only mode is enabled."),
        ]
    )
    cfg = AgentConfig(openai_api_key="sk-test", read_only=True)

    result = asyncio.run(
        run_agent_turn("Add an expense", llm_client=llm, mcp_session=session, config=cfg)
    )
    assert session.calls == []
    assert result.traces[0].blocked is True
    assert "read-only" in result.traces[0].result_preview


def test_run_agent_turn_handles_tool_timeout_gracefully() -> None:
    session = _FakeMCPSession(
        [_tool("saveslot_sql")],
        responses={"saveslot_sql": SimpleNamespace(isError=False, content=[])},
        delay_seconds=0.2,
    )
    llm = _fake_llm(
        [
            _completion_with_tool_call("call_1", "saveslot_sql", {}),
            _completion_with_text("The database query timed out."),
        ]
    )
    cfg = AgentConfig(openai_api_key="sk-test", tool_timeout_seconds=0.05)

    result = asyncio.run(
        run_agent_turn("Run slow query", llm_client=llm, mcp_session=session, config=cfg)
    )
    assert "timed out" in result.traces[0].result_preview
    assert result.answer == "The database query timed out."
