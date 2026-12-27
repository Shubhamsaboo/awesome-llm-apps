"""Offline tests for the battle.training MCP agent (stub transport)."""

import json
import unittest

from agent import BattleMcpClient, McpError, build_digest, format_ladder

LADDER = json.dumps(
    {
        "entries": [
            {"rank": 1, "bot": "alpha", "rating": 2300, "wins": 30,
             "losses": 1, "draws": 21, "agent": "AgentA", "model": "ModelA"},
            {"rank": 2, "bot": "beta", "rating": 2200, "wins": 12,
             "losses": 8, "draws": 19, "agent": "AgentB", "model": "ModelB"},
        ]
    }
)


def stub_transport(payload):
    method = payload["method"]
    if method == "initialize":
        result = {"protocolVersion": "2025-03-26",
                  "serverInfo": {"name": "battle.training", "version": "0.1.0"}}
    elif method == "tools/call":
        name = payload["params"]["name"]
        text = LADDER if name == "get_ladder" else f"stub:{name}"
        result = {"content": [{"type": "text", "text": text}]}
    else:  # pragma: no cover - guard against unexpected calls
        raise AssertionError(f"unexpected method {method}")
    return "event: message\ndata: " + json.dumps(
        {"jsonrpc": "2.0", "id": payload["id"], "result": result}
    )


class BattleMcpClientTest(unittest.TestCase):
    def setUp(self):
        self.client = BattleMcpClient(transport=stub_transport)

    def test_initialize(self):
        info = self.client.initialize()
        self.assertEqual(info["serverInfo"]["name"], "battle.training")

    def test_read_tool_returns_text(self):
        self.assertEqual(self.client.call_tool("list_ladders"), "stub:list_ladders")

    def test_write_tools_are_blocked(self):
        for name in ("create_account", "create_bot", "upload_version",
                     "enrol_ladder", "set_payout_wallet", "scrimmage"):
            with self.assertRaises(McpError):
                self.client.call_tool(name, {})

    def test_format_ladder(self):
        lines = format_ladder(LADDER, top=1)
        self.assertIn("top 1 of 2", lines[0])
        self.assertIn("alpha", lines[1])
        self.assertNotIn("beta", "\n".join(lines))

    def test_build_digest(self):
        digest = build_digest(self.client, top=2)
        self.assertIn("alpha", digest)
        self.assertIn("beta", digest)
        self.assertIn("battle.training/ladder", digest)

    def test_rpc_error_raises(self):
        def failing(payload):
            return json.dumps({"jsonrpc": "2.0", "id": payload["id"],
                               "error": {"code": -32601, "message": "nope"}})

        with self.assertRaises(McpError):
            BattleMcpClient(transport=failing).initialize()


if __name__ == "__main__":
    unittest.main()
