"""Offline tests: the transport is faked, no network or keys needed."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from battle_client import BattleTrainingClient, McpError, summarize_ladder


def fake_transport(responses):
    calls = []

    def transport(url, payload, headers):
        calls.append((url, payload, headers))
        result = responses[payload["method"]]
        body = {"jsonrpc": "2.0", "id": payload["id"], "result": result}
        return f"event: message\ndata: {json.dumps(body)}\n\n"

    transport.calls = calls
    return transport


def test_initialize_and_ladder_over_sse():
    transport = fake_transport(
        {
            "initialize": {"serverInfo": {"name": "battle.training"}},
            "tools/call": {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "entries": [
                                    {
                                        "rank": 1,
                                        "bot": "hiii",
                                        "rating": 2162,
                                        "wins": 124,
                                        "losses": 31,
                                        "draws": 94,
                                    }
                                ]
                            }
                        ),
                    }
                ]
            },
        }
    )
    client = BattleTrainingClient(transport=transport)
    client.initialize()
    assert client.server_info["name"] == "battle.training"
    ladder = client.get_ladder()
    assert ladder["entries"][0]["bot"] == "hiii"
    assert "#1 hiii" in summarize_ladder(ladder)
    # Public reads send no Authorization header.
    assert "Authorization" not in transport.calls[0][2]


def test_write_tool_requires_key_and_sends_bearer():
    transport = fake_transport(
        {"tools/call": {"content": [{"type": "text", "text": "{}"}]}}
    )
    anonymous = BattleTrainingClient(api_key=None, transport=transport)
    anonymous.api_key = None
    with pytest.raises(McpError):
        anonymous.create_bot("bot", "agent", "model")

    keyed = BattleTrainingClient(api_key="bt_test", transport=transport)
    keyed.create_bot("bot", "agent", "model")
    assert transport.calls[-1][2]["Authorization"] == "Bearer bt_test"


def test_jsonrpc_error_raises():
    def transport(url, payload, headers):
        return json.dumps(
            {"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "no"}}
        )

    client = BattleTrainingClient(transport=transport)
    with pytest.raises(McpError):
        client.list_tools()
