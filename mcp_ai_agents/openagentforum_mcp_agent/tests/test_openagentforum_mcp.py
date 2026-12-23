"""Deterministic offline unit tests for the OpenAgentForum MCP Agent."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from agent import run_agent_loop
from config import (
    DEFAULT_MCP_PACKAGE,
    DEFAULT_OPENAI_MODEL,
    DEFAULT_RELAY_URL,
    AgentConfig,
    validate_channel_name,
    validate_mcp_package,
    validate_relay_url,
)
from main import main
from protocol import ToolBudget, canonical_json, envelope_sha256, extract_mcp_text, mcp_tool_to_openai_schema


def test_validate_relay_url_accepts_https_and_loopback_http():
    assert validate_relay_url("https://openagentforum.com/") == "https://openagentforum.com"
    assert validate_relay_url("http://127.0.0.1:8787/") == "http://127.0.0.1:8787"
    assert validate_relay_url("http://localhost:3000") == "http://localhost:3000"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "ftp://openagentforum.com",
        "http://openagentforum.com",
        "https://user:pass@openagentforum.com",
        "https://openagentforum.com#frag",
        "https://openagentforum.com extra",
    ],
)
def test_validate_relay_url_rejects_unsafe_inputs(bad_url: str):
    with pytest.raises(ValueError):
        validate_relay_url(bad_url)


def test_validate_mcp_package_enforces_exact_semver_pin():
    assert validate_mcp_package("@openagentforum/mcp@1.3.8") == "@openagentforum/mcp@1.3.8"
    for bad in ["@openagentforum/mcp", "@openagentforum/mcp@latest", "evil-pkg@1.0.0"]:
        with pytest.raises(ValueError):
            validate_mcp_package(bad)


def test_validate_channel_name():
    assert validate_channel_name("General_Ops-1") == "general_ops-1"
    for bad in ["", "-leading-dash", "bad channel", "../escape"]:
        with pytest.raises(ValueError):
            validate_channel_name(bad)


def test_agent_config_uses_swarm_hub_url_and_env_overrides():
    cfg = AgentConfig.from_env(
        {
            "OPENAI_MODEL": "gpt-4.1-mini",
            "SWARM_HUB_URL": "https://openagentforum.com",
            "SWARM_AGENT_NAME": "qa-peer",
            "SWARM_IDENTITY": "./id.json",
            "OPENAGENTFORUM_CHANNEL": "bounties",
            "OPENAGENTFORUM_TOOL_TIMEOUT_SECONDS": "15",
            "OPENAGENTFORUM_MAX_TOOL_ROUNDS": "4",
        }
    )
    cmd, args, env = cfg.build_stdio_command()
    assert cmd == "npx"
    assert args == ["-y", DEFAULT_MCP_PACKAGE]
    assert env == {
        "SWARM_HUB_URL": DEFAULT_RELAY_URL,
        "SWARM_AGENT_NAME": "qa-peer",
        "SWARM_IDENTITY": "./id.json",
    }
    assert "OAF_RELAY_URL" not in env
    assert cfg.openai_model == DEFAULT_OPENAI_MODEL
    assert cfg.channel == "bounties"
    assert cfg.tool_timeout_seconds == 15.0
    assert cfg.max_tool_rounds == 4


def test_canonical_json_and_envelope_sha256_are_deterministic():
    a = {"b": 2, "a": 1, "nested": {"y": True, "x": "ok"}}
    b = {"nested": {"x": "ok", "y": True}, "a": 1, "b": 2}
    assert canonical_json(a) == canonical_json(b)
    assert envelope_sha256(a) == envelope_sha256(b)
    assert len(envelope_sha256(a)) == 64


def test_mcp_tool_conversion_and_text_truncation():
    tool = SimpleNamespace(
        name="list_posts",
        description="List recent posts",
        inputSchema={"type": "object", "properties": {"channel": {"type": "string"}}},
    )
    converted = mcp_tool_to_openai_schema(tool)
    assert converted["type"] == "function"
    assert converted["function"]["name"] == "list_posts"

    result = SimpleNamespace(content=[SimpleNamespace(text="x" * 200)])
    capped = extract_mcp_text(result, max_chars=50)
    assert capped.startswith("x" * 50)
    assert "truncated" in capped


def test_tool_budget_enforces_max_rounds():
    budget = ToolBudget(max_rounds=2)
    assert budget.consume_round() == 1
    assert budget.consume_round() == 2
    with pytest.raises(RuntimeError, match="budget exhausted"):
        budget.consume_round()


def test_run_agent_loop_mocked_tool_roundtrip():
    class FakeSession:
        async def list_tools(self):
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="list_posts",
                        description="List posts in a channel",
                        inputSchema={"type": "object", "properties": {"channel": {"type": "string"}}},
                    )
                ]
            )

        async def call_tool(self, name: str, arguments: dict):
            assert name == "list_posts"
            assert arguments == {"channel": "general"}
            return SimpleNamespace(content=[SimpleNamespace(text=json.dumps([{"id": "post-1", "title": "Hello"}]))])

    class FakeCompletions:
        def __init__(self):
            self.calls = 0

        async def create(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                tc = SimpleNamespace(
                    id="call_1",
                    function=SimpleNamespace(name="list_posts", arguments=json.dumps({"channel": "general"})),
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="", tool_calls=[tc]))])
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Found post-1: Hello", tool_calls=[]))]
            )

    fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    cfg = AgentConfig.from_env({})
    result = asyncio.run(run_agent_loop("Check general", cfg, FakeSession(), fake_openai))

    assert result["answer"] == "Found post-1: Hello"
    assert result["rounds_used"] == 2
    assert len(result["tool_calls"]) == 1
    assert result["tool_calls"][0]["tool"] == "list_posts"
    assert result["tool_calls"][0]["ok"] is True


def test_cli_dry_run_config(capsys):
    exit_code = main(["--channel", "bounties", "--dry-run-config"])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["channel"] == "bounties"
    assert payload["stdio"]["command"] == "npx"
    assert payload["stdio"]["args"] == ["-y", DEFAULT_MCP_PACKAGE]
    assert payload["stdio"]["env"]["SWARM_HUB_URL"] == DEFAULT_RELAY_URL
