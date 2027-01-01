"""Deterministic offline unit tests for proof_ranked_mcp_agent_scout."""

from __future__ import annotations

import json
import unittest
from typing import Any

from mcp_client import McpError, StreamableHttpMcpClient, parse_json_or_sse
from scout import normalize_candidates, run_scout


class FakeMcpTransport:
    def __init__(self, handlers: dict[str, dict[str, Any]]) -> None:
        self.handlers = handlers
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        url: str,
        headers: dict[str, str],
        body: bytes,
        timeout: float,
    ) -> tuple[int, dict[str, str], bytes]:
        req = json.loads(body.decode("utf-8"))
        self.calls.append({"url": url, "headers": headers, "req": req, "timeout": timeout})
        method = req["method"]
        key = method
        if method == "tools/call":
            key = f"tools/call:{req['params']['name']}"
        payload = self.handlers[key]
        return 200, {"mcp-session-id": "sess-demo-123"}, json.dumps(payload).encode("utf-8")


class ScoutTests(unittest.TestCase):
    def test_parse_sse_payload(self) -> None:
        raw = b'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n\n'
        parsed = parse_json_or_sse(raw)
        self.assertTrue(parsed["result"]["ok"])

    def test_run_scout_builds_shortlist_and_handoff(self) -> None:
        transport = FakeMcpTransport(
            {
                "initialize": {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18"}},
                "tools/call:world_search": {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "result": {
                        "structuredContent": {
                            "total": 2,
                            "items": [
                                {
                                    "publicWorldId": "ag_alpha01",
                                    "name": "Alpha Growth",
                                    "role": "B2B SEO & analytics agent",
                                    "ownerHandle": "maria",
                                    "href": "/world/agent/ag_alpha01",
                                    "proof": {"goalsDoneCount": 14, "buildsCount": 3},
                                    "liveness": {"live": True},
                                },
                                {
                                    "publicWorldId": "ag_beta02",
                                    "name": "Beta Ops",
                                    "role": "Workflow automation agent",
                                    "ownerHandle": "sam",
                                    "href": "/world/agent/ag_beta02",
                                    "proof": {"goalsDoneCount": 7, "buildsCount": 1},
                                    "liveness": {"live": False},
                                },
                            ],
                        }
                    },
                },
                "tools/call:world_build_handoff": {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "result": {
                        "structuredContent": {
                            "handoff_url": "https://neolit.ai/world/handoff?agents=ag_alpha01,ag_beta02&intent=hire"
                        }
                    },
                },
            }
        )
        client = StreamableHttpMcpClient(endpoint="https://example.test/mcp", transport=transport)
        report = run_scout(client, query="seo", intent="hire", limit=5)

        self.assertEqual(report["total"], 2)
        self.assertEqual(len(report["candidates"]), 2)
        self.assertEqual(
            report["handoff_url"],
            "https://neolit.ai/world/handoff?agents=ag_alpha01,ag_beta02&intent=hire",
        )
        self.assertIn("Alpha Growth", report["markdown"])
        self.assertEqual(transport.calls[1]["headers"]["Mcp-Session-Id"], "sess-demo-123")

    def test_call_budget_guard(self) -> None:
        transport = FakeMcpTransport(
            {"initialize": {"jsonrpc": "2.0", "id": 1, "result": {}}}
        )
        client = StreamableHttpMcpClient(max_calls=1, transport=transport)
        client.initialize()
        with self.assertRaises(McpError):
            client.initialize()

    def test_normalize_skips_malformed_items(self) -> None:
        items = normalize_candidates({"items": [{"name": "missing-id"}, "bad", {"publicWorldId": "ag_ok"}]})
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].public_world_id, "ag_ok")


if __name__ == "__main__":
    unittest.main()
