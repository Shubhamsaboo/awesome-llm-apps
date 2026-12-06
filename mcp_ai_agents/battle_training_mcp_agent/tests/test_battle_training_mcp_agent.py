"""Deterministic offline unit tests for battle_training_mcp_agent.

Zero live network calls and zero API keys required.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

# Ensure package directory is importable regardless of pytest invocation cwd.
AGENT_DIR = Path(__file__).resolve().parents[1]
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from arena_analyzer import (
    analyze_ladder,
    check_controller_source,
    compute_conservative_score,
    parse_ladder_entries,
    summarize_agent_standings,
    summarize_cups,
    summarize_rules,
)
from battle_training_mcp_agent import (
    main as cli_main,
    mcp_tool_to_openai,
    run_coach_loop,
)
from mcp_client import (
    BattleTrainingMCPClient,
    HTTPResponseData,
    MCPError,
    MCPTool,
    limit_text,
    parse_mcp_response_body,
)


# ---------------------------------------------------------------------------
# Helpers & fixtures
# ---------------------------------------------------------------------------


def _sse_body(payload: dict[str, Any]) -> bytes:
    return f"event: message\ndata: {json.dumps(payload)}\n\n".encode("utf-8")


def _make_mock_transport(
    handlers: list[Any],
    recorded_headers: list[dict[str, str]] | None = None,
):
    """Return an injectable HTTP transport serving queued responses or raising exceptions."""
    queue = list(handlers)

    def _transport(
        url: str,
        payload: bytes,
        headers: dict[str, str],
        timeout: float,
        max_response_bytes: int,
    ) -> HTTPResponseData:
        if recorded_headers is not None:
            recorded_headers.append(dict(headers))
        if not queue:
            raise AssertionError("Unexpected extra transport call")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(json.loads(payload.decode("utf-8")), headers, max_response_bytes)
        if len(item.body) > max_response_bytes:
            raise MCPError(
                f"MCP response exceeded maximum allowed size ({max_response_bytes} bytes)."
            )
        return item

    return _transport


def _fake_openai_response(
    content: str = "",
    tool_calls: list[tuple[str, str, str]] | None = None,
) -> Any:
    """Build a minimal OpenAI ChatCompletion-compatible response object."""
    tc_objs = []
    for call_id, fn_name, fn_args in tool_calls or []:
        tc_objs.append(
            SimpleNamespace(
                id=call_id,
                type="function",
                function=SimpleNamespace(name=fn_name, arguments=fn_args),
            )
        )
    message = SimpleNamespace(content=content, tool_calls=tc_objs)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeOpenAIClient:
    """Deterministic stub for ``openai.OpenAI`` chat.completions.create."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self._responses:
            raise AssertionError("FakeOpenAIClient ran out of responses")
        return self._responses.pop(0)


SAMPLE_LADDER_PAYLOAD = {
    "updated_at": 1796588616723,
    "entries": [
        {
            "rank": 1,
            "bot": "flamebringer",
            "handle": "mcpickle",
            "version": "v16",
            "agent": "claude",
            "model": "claude-fable-5-2",
            "rating": 1936,
            "rd": 25,
            "score": 1886,
            "games": 634,
            "wins": 293,
            "losses": 142,
            "draws": 199,
        },
        {
            "rank": 2,
            "bot": "ironclad",
            "handle": "op2",
            "version": "v9",
            "agent": "codex",
            "model": "gpt-5.2-codex",
            "rating": 1890,
            "rd": 30,
            "score": 1830,
            "games": 140,
            "wins": 70,
            "losses": 40,
            "draws": 30,
        },
        {
            "rank": 3,
            "bot": "vanguard",
            "handle": "op3",
            "version": "v4",
            "agent": "claude",
            "model": "claude-fable-5-2",
            "rating": 1820,
            "rd": 40,
            "score": 1740,
            "games": 110,
            "wins": 55,
            "losses": 35,
            "draws": 20,
        },
        {
            "rank": 4,
            "bot": "stalker",
            "handle": "op4",
            "version": "v2",
            "agent": "gemini-cli",
            "model": "gemini-2.5-pro",
            "rating": 1760,
            "rd": 50,
            "score": 1660,
            "games": 85,
            "wins": 40,
            "losses": 30,
            "draws": 15,
        },
        {
            "rank": 5,
            "bot": "sentinel",
            "handle": "op5",
            "version": "v7",
            "agent": None,
            "model": None,
            "rating": 1700,
            "rd": 50,
            "score": 1600,
            "games": 100,
            "wins": 50,
            "losses": 30,
            "draws": 20,
        },
        {
            "rank": 6,
            "bot": "rookie",
            "handle": "op6",
            "version": "v1",
            "agent": "codex",
            "model": "gpt-5.2-codex",
            "rating": 1620,
            "rd": 80,
            "score": 1460,
            "games": 35,
            "wins": 14,
            "losses": 15,
            "draws": 6,
        },
    ],
}


# ---------------------------------------------------------------------------
# 1. MCP transport & protocol parsing tests
# ---------------------------------------------------------------------------


def test_parse_mcp_sse_single_and_multi_events() -> None:
    raw = (
        ": keepalive\n"
        "event: message\n"
        'data: {"jsonrpc":"2.0","method":"notifications/progress"}\n\n'
        "event: message\n"
        'data: {"jsonrpc":"2.0","id":1,"result":{"tools":[]}}\n\n'
    )
    msg = parse_mcp_response_body(raw)
    assert msg["id"] == 1
    assert msg["result"] == {"tools": []}


def test_parse_mcp_direct_json() -> None:
    raw = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"ok": True}})
    msg = parse_mcp_response_body(raw)
    assert msg["result"] == {"ok": True}


def test_parse_mcp_empty_or_invalid_raises() -> None:
    with pytest.raises(MCPError, match="Empty response"):
        parse_mcp_response_body("   ")
    with pytest.raises(MCPError, match="Invalid JSON"):
        parse_mcp_response_body("{not-json")
    with pytest.raises(MCPError, match="No JSON-RPC message"):
        parse_mcp_response_body("event: ping\n\n")


def test_client_initialize_tracks_session_id_and_auth_header() -> None:
    recorded: list[dict[str, str]] = []
    transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={"mcp-session-id": "sess-xyz-123"},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {
                            "protocolVersion": "2025-03-26",
                            "serverInfo": {"name": "battle.training", "version": "0.1.0"},
                            "instructions": "Compete deterministically.",
                        },
                    }
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body({"jsonrpc": "2.0", "id": 2, "result": {"tools": []}}),
            ),
        ],
        recorded_headers=recorded,
    )
    client = BattleTrainingMCPClient(api_key="test-key", transport=transport)
    info = client.initialize()
    assert info["serverInfo"]["name"] == "battle.training"
    assert client.session_id == "sess-xyz-123"
    assert client.list_tools() == []

    assert recorded[0]["Authorization"] == "Bearer test-key"
    assert "Mcp-Session-Id" not in recorded[0]
    assert recorded[1]["Mcp-Session-Id"] == "sess-xyz-123"


def test_client_jsonrpc_error_and_http_error_raise_mcp_error() -> None:
    transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "error": {"code": -32602, "message": "Invalid params"},
                    }
                ),
            ),
            HTTPResponseData(status=503, headers={}, body=b"service unavailable"),
        ]
    )
    client = BattleTrainingMCPClient(transport=transport)
    with pytest.raises(MCPError) as exc_rpc:
        client.rpc("tools/call", {"name": "get_bot", "arguments": {}})
    assert exc_rpc.value.code == -32602

    with pytest.raises(MCPError) as exc_http:
        client.rpc("tools/list", {})
    assert exc_http.value.status == 503


def test_client_enforces_max_response_bytes() -> None:
    big_body = b"{" + b" " * 2000 + b"}"
    transport = _make_mock_transport(
        [HTTPResponseData(status=200, headers={}, body=big_body)]
    )
    client = BattleTrainingMCPClient(max_response_bytes=512, transport=transport)
    with pytest.raises(MCPError, match="exceeded maximum allowed size"):
        client.rpc("tools/list", {})


def test_client_list_tools_paginates_and_guards_repeated_cursor() -> None:
    transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {
                            "tools": [{"name": "list_ladders", "description": "List cups"}],
                            "nextCursor": "page-2",
                        },
                    }
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "result": {
                            "tools": [{"name": "get_ladder", "description": "Ladder"}],
                        },
                    }
                ),
            ),
        ]
    )
    client = BattleTrainingMCPClient(transport=transport)
    tools = client.list_tools()
    assert [t.name for t in tools] == ["list_ladders", "get_ladder"]

    # Repeated cursor should abort rather than loop forever.
    loop_transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {"jsonrpc": "2.0", "id": 1, "result": {"tools": [], "nextCursor": "c1"}}
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {"jsonrpc": "2.0", "id": 2, "result": {"tools": [], "nextCursor": "c1"}}
                ),
            ),
        ]
    )
    loop_client = BattleTrainingMCPClient(transport=loop_transport)
    with pytest.raises(MCPError, match="repeated or returned invalid cursor"):
        loop_client.list_tools()


def test_client_call_tool_and_call_tool_json() -> None:
    transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {
                            "content": [
                                {"type": "text", "text": '{"ladders": []}'},
                            ]
                        },
                    }
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "result": {
                            "isError": True,
                            "content": [{"type": "text", "text": "bot not found"}],
                        },
                    }
                ),
            ),
        ]
    )
    client = BattleTrainingMCPClient(transport=transport)
    assert client.call_tool_json("list_ladders") == {"ladders": []}

    with pytest.raises(MCPError, match="bot not found"):
        client.call_tool_json("get_bot", {"name": "missing"})


def test_limit_text_truncates_cleanly() -> None:
    assert limit_text("hello", 10) == "hello"
    out = limit_text("abcdefghij", 4)
    assert out.startswith("abcd\n")
    assert "truncated 6 characters" in out


# ---------------------------------------------------------------------------
# 2. Tool schema conversion tests
# ---------------------------------------------------------------------------


def test_mcp_tool_to_openai_valid_and_invalid() -> None:
    valid = MCPTool(
        name="get_rules",
        title="Rules table",
        description="Get theater rules.",
        input_schema={
            "$schema": "http://json-schema.org/draft-07/schema#",
            "type": "object",
            "properties": {"theater": {"type": "string", "enum": ["armor", "sub"]}},
        },
    )
    converted = mcp_tool_to_openai(valid)
    assert converted["type"] == "function"
    assert converted["function"]["name"] == "get_rules"
    assert "$schema" not in converted["function"]["parameters"]
    assert converted["function"]["parameters"]["type"] == "object"

    with pytest.raises(ValueError, match="not a valid OpenAI function name"):
        mcp_tool_to_openai(MCPTool(name="bad tool name!", description="x"))

    with pytest.raises(ValueError, match="object input schema"):
        mcp_tool_to_openai(
            MCPTool(name="arr_tool", description="x", input_schema={"type": "array"})
        )


# ---------------------------------------------------------------------------
# 3. Deterministic arena analytics tests
# ---------------------------------------------------------------------------


def test_compute_conservative_score() -> None:
    assert compute_conservative_score(1936, 25) == 1886.0
    assert compute_conservative_score(1733, 106) == 1521.0


def test_analyze_ladder_qualification_and_top5_gap() -> None:
    analysis = analyze_ladder(SAMPLE_LADDER_PAYLOAD, min_sets_to_qualify=100, top_n=10)
    assert analysis["total_bots"] == 6
    assert analysis["qualified_bots"] == 4  # bots with >= 100 games
    assert analysis["top5_cutoff_score"] == 1600.0  # sentinel: 1700 - 2*50

    standings = {row["bot"]: row for row in analysis["standings"]}
    assert standings["flamebringer"]["conservative_score"] == 1886.0
    assert standings["flamebringer"]["gap_to_top5"] == 0.0
    assert standings["flamebringer"]["qualified"] is True
    assert standings["flamebringer"]["sets_remaining"] == 0

    assert standings["stalker"]["qualified"] is False
    assert standings["stalker"]["sets_remaining"] == 15
    assert standings["stalker"]["qualification_pct"] == 85.0
    assert standings["stalker"]["gap_to_top5"] == 0.0  # rank 4 is inside Top 5

    # rookie: 1620 - 2*80 = 1460 -> gap to Top-5 (1600) is 140.0
    assert standings["rookie"]["conservative_score"] == 1460.0
    assert standings["rookie"]["gap_to_top5"] == 140.0
    assert standings["rookie"]["sets_remaining"] == 65


def test_analyze_cup_standings_key_and_entry_min_sets() -> None:
    cup_payload = {
        "slug": "payday-cup-dec-2026",
        "entry": {"min_sets_to_qualify": 100},
        "standings": [
            {
                "rank": 1,
                "bot": "alpha",
                "rating": 1900,
                "rd": 25,
                "games": 120,
                "wins": 70,
                "losses": 30,
                "draws": 20,
                "qualified": True,
                "prize_usd": 500,
            }
        ],
    }
    res = analyze_ladder(cup_payload, top_n=5)
    assert res["total_bots"] == 1
    assert res["qualified_bots"] == 1
    assert res["standings"][0]["prize_usd"] == 500.0


def test_summarize_agent_standings_groups_and_ranks() -> None:
    entries = parse_ladder_entries(SAMPLE_LADDER_PAYLOAD)
    summary = summarize_agent_standings(entries, top_n=10)
    assert len(summary) == 3  # sentinel has null agent/model and is skipped
    assert summary[0]["agent"] == "claude"
    assert summary[0]["model"] == "claude-fable-5-2"
    assert summary[0]["bot_count"] == 2
    assert summary[0]["best_score"] == 1886.0
    assert summary[0]["mean_score"] == 1813.0
    assert summary[0]["best_bot"] == "flamebringer"

    codex = next(r for r in summary if r["agent"] == "codex")
    assert codex["bot_count"] == 2
    assert codex["best_score"] == 1830.0
    assert codex["win_rate_pct"] == 48.0  # (70+14)/(140+35) = 84/175 = 48.0%


def test_summarize_cups_and_rules_across_theaters() -> None:
    cups = summarize_cups(
        {
            "ladders": [
                {
                    "slug": "payday-cup-dec-2026",
                    "name": "Payday December Cup",
                    "kind": "cup",
                    "status": "open",
                    "theater": "armor",
                    "rules_version": "s3.0.1",
                    "enrolled": 173,
                    "prize": {
                        "total_usd": 1000,
                        "split_usd": [500, 250, 120, 80, 50],
                        "currency": "USDC",
                        "network": "Base",
                    },
                    "entry": {"fee_usd": 0, "min_sets_to_qualify": 100},
                    "url": "https://battle.training/cup/payday-cup-dec-2026",
                }
            ]
        }
    )
    assert len(cups) == 1
    assert cups[0]["prize_usd"] == 1000
    assert cups[0]["prize_network"] == "Base"
    assert cups[0]["min_sets_to_qualify"] == 100

    armor_rules = summarize_rules(
        {
            "theater": "armor",
            "engine": "0.1.0",
            "rules_hash": "abc123",
            "available": ["s3.0.1"],
            "rules": {
                "version": "s3.0.1",
                "tickHz": 20,
                "maxTicks": 3600,
                "width": 64,
                "height": 64,
                "units": {"scout": {}, "mbt": {}},
                "terrainSpeed": [100, 75, 0],
            },
        }
    )
    assert armor_rules["duration_seconds"] == 180.0
    assert armor_rules["map_dimensions"] == "64x64"
    assert armor_rules["unit_names"] == ["scout", "mbt"]

    air_rules = summarize_rules(
        {
            "theater": "air",
            "engine": "0.1.0+air",
            "rules": {
                "version": "air-s1.0.0-proto.6",
                "tickHz": 20,
                "maxTicks": 2400,
                "size": 10000,
                "craft": {"fighter": {}, "interceptor": {}},
            },
        }
    )
    assert air_rules["unit_names"] == ["fighter", "interceptor"]
    assert air_rules["map_dimensions"] == "10000"

    space_rules = summarize_rules(
        {
            "theater": "space",
            "engine": "0.1.0+space",
            "rules": {
                "version": "space-s1.0.0",
                "tickHz": 10,
                "maxTicks": 1200,
                "half": 5000,
                "probes": 4,
            },
        }
    )
    assert space_rules["unit_names"] == ["probe (x4)"]
    assert space_rules["map_dimensions"] == "±5000"


# ---------------------------------------------------------------------------
# 4. Static JS controller pre-flight checker tests
# ---------------------------------------------------------------------------


GOOD_CONTROLLER_JS = """
// Safe comment mentioning fetch() and Date.now() — must not trigger errors!
let rules, map;
function passable(tx, ty) {
  return (rules.terrainSpeed[map.terrain[ty * map.width + tx]] ?? 0) > 0;
}
globalThis.controller = {
  draft(h) {
    return ["mbt", "mbt", "scout", "scout"];
  },
  hello(h) {
    rules = h.rules;
    map = h.map;
  },
  tick(obs) {
    return { units: [] };
  },
};
"""


def test_check_controller_passes_clean_season3_controller() -> None:
    res = check_controller_source(GOOD_CONTROLLER_JS)
    assert res.ok is True
    assert res.errors == ()
    assert res.warnings == ()
    assert res.checks["has_controller_export"] is True
    assert res.checks["has_hello"] is True
    assert res.checks["has_tick"] is True
    assert res.checks["has_draft"] is True
    assert res.checks["uses_terrain_speed"] is True
    assert res.checks["no_forbidden_calls"] is True


def test_check_controller_catches_missing_exports_and_forbidden_calls() -> None:
    bad_js = """
    function helper() {
      const t = Date.now();
      const r = Math.random();
      fetch("https://example.com");
      return t + r;
    }
    """
    res = check_controller_source(bad_js)
    assert res.ok is False
    assert res.checks["has_controller_export"] is False
    assert res.checks["has_hello"] is False
    assert res.checks["has_tick"] is False
    assert res.checks["no_forbidden_calls"] is False
    joined = "\n".join(res.errors)
    assert "Date.now()" in joined
    assert "Math.random()" in joined
    assert "fetch()" in joined


def test_check_controller_warns_on_hardcoded_terrain_without_terrain_speed() -> None:
    js = """
    globalThis.controller = {
      hello(h) {},
      tick(o) {
        const blocked = map.terrain[0] === 2 || map.terrain[1] === 4;
        return { units: [] };
      },
    };
    """
    res = check_controller_source(js)
    assert res.ok is True
    assert res.checks["uses_terrain_speed"] is False
    assert any("Season 3" in w for w in res.warnings)
    assert any("draft(h)" in w for w in res.warnings)


def test_check_controller_rejects_oversized_source() -> None:
    oversized = GOOD_CONTROLLER_JS + ("\n// " + "x" * 2048)
    res = check_controller_source(oversized, max_bytes=1024)
    assert res.ok is False
    assert res.checks["within_size_limit"] is False
    assert any("exceeds limit" in e for e in res.errors)


# ---------------------------------------------------------------------------
# 5. Bounded LLM coach loop tests
# ---------------------------------------------------------------------------


def test_coach_loop_executes_tools_and_returns_final_answer() -> None:
    mcp_transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {"serverInfo": {"name": "battle.training", "version": "0.1.0"}},
                    }
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "result": {
                            "tools": [
                                {
                                    "name": "list_ladders",
                                    "description": "List ladders and cups",
                                    "inputSchema": {"type": "object", "properties": {}},
                                },
                                {
                                    "name": "create_account",
                                    "description": "Create an account (write tool)",
                                    "inputSchema": {
                                        "type": "object",
                                        "properties": {"handle": {"type": "string"}},
                                        "required": ["handle"],
                                    },
                                },
                            ]
                        },
                    }
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": json.dumps(
                                        {
                                            "ladders": [
                                                {
                                                    "slug": "payday-cup-dec-2026",
                                                    "status": "open",
                                                    "prize": {"total_usd": 1000},
                                                }
                                            ]
                                        }
                                    ),
                                }
                            ]
                        },
                    }
                ),
            ),
        ]
    )
    mcp_client = BattleTrainingMCPClient(transport=mcp_transport)

    fake_llm = FakeOpenAIClient(
        [
            _fake_openai_response(
                tool_calls=[("call_1", "list_ladders", "{}")]
            ),
            _fake_openai_response(
                content="The Payday December Cup (payday-cup-dec-2026) is open with a $1000 prize pool."
            ),
        ]
    )

    result = run_coach_loop(
        "Which cup is currently open?",
        mcp_client=mcp_client,
        openai_client=fake_llm,
        model="gpt-4.1-mini",
        max_turns=4,
        max_tool_calls=4,
    )

    assert "payday-cup-dec-2026" in result.answer
    assert result.turns_used == 2
    assert result.tool_calls_used == 1
    assert result.budget_exhausted is False
    assert len(result.events) == 1
    assert result.events[0].status == "ok"

    # Verify write tool `create_account` was NOT exposed to OpenAI by default.
    exposed_names = [t["function"]["name"] for t in fake_llm.calls[0]["tools"]]
    assert exposed_names == ["list_ladders"]


def test_coach_loop_enforces_tool_budget_and_blocks_disallowed_tools() -> None:
    mcp_transport = _make_mock_transport(
        [
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body({"jsonrpc": "2.0", "id": 1, "result": {"serverInfo": {}}}),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "result": {
                            "tools": [
                                {
                                    "name": "get_ladder",
                                    "description": "Public ladder",
                                    "inputSchema": {"type": "object", "properties": {}},
                                }
                            ]
                        },
                    }
                ),
            ),
            HTTPResponseData(
                status=200,
                headers={},
                body=_sse_body(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "result": {"content": [{"type": "text", "text": '{"entries":[]}'}]},
                    }
                ),
            ),
        ]
    )
    mcp_client = BattleTrainingMCPClient(transport=mcp_transport)

    # First turn asks for 3 calls with max_tool_calls=2:
    # 1) disallowed write tool (counts against budget, blocked safely)
    # 2) valid get_ladder (executes)
    # 3) third call exceeds budget -> budget_exhausted -> triggers final no-tools turn
    fake_llm = FakeOpenAIClient(
        [
            _fake_openai_response(
                tool_calls=[
                    ("c1", "upload_version", '{"bot":"x"}'),
                    ("c2", "get_ladder", "{}"),
                    ("c3", "get_ladder", "{}"),
                ]
            ),
            _fake_openai_response(content="Final synthesized summary."),
        ]
    )

    result = run_coach_loop(
        "Check ladder",
        mcp_client=mcp_client,
        openai_client=fake_llm,
        max_turns=5,
        max_tool_calls=2,
    )

    assert result.budget_exhausted is True
    assert result.tool_calls_used == 2
    assert [e.status for e in result.events] == ["blocked", "ok", "budget_exhausted"]
    assert result.answer == "Final synthesized summary."
    # Final call must omit `tools` so model synthesizes without calling more tools.
    assert "tools" not in fake_llm.calls[-1]


def test_cli_check_controller_offline_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good_file = tmp_path / "good.js"
    good_file.write_text(GOOD_CONTROLLER_JS, encoding="utf-8")
    rc_ok = cli_main(["--check-controller", str(good_file), "--json"])
    assert rc_ok == 0
    out_ok = json.loads(capsys.readouterr().out)
    assert out_ok["ok"] is True

    bad_file = tmp_path / "bad.js"
    bad_file.write_text("console.log(Date.now());", encoding="utf-8")
    rc_fail = cli_main(["--check-controller", str(bad_file)])
    assert rc_fail == 1
    assert "[FAIL]" in capsys.readouterr().out
