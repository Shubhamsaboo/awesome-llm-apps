"""Deterministic offline unit tests for chronovm_swarm_agent."""

from __future__ import annotations

import json
import unittest
from typing import Any

import chronovm_swarm_agent as agent


class ChronoVMSwarmMCPAgentTests(unittest.TestCase):
    def test_validate_endpoint_url_enforces_https_except_localhost(self) -> None:
        self.assertEqual(agent.validate_endpoint_url("https://chronovm.com/mcp"), "https://chronovm.com/mcp")
        self.assertEqual(agent.validate_endpoint_url("http://127.0.0.1:8825/mcp"), "http://127.0.0.1:8825/mcp")
        with self.assertRaises(ValueError):
            agent.validate_endpoint_url("http://evil.example/mcp")

    def test_parse_json_and_sse_payloads(self) -> None:
        self.assertEqual(agent.parse_json_or_sse('{"id":1,"result":{"ok":true}}')["id"], 1)
        sse = 'event: message\ndata: {"id":2,"result":{"tools":[]}}\n\n'
        self.assertEqual(agent.parse_json_or_sse(sse)["id"], 2)

    def test_list_tools_and_call_tool_offline_mock(self) -> None:
        calls: list[dict[str, Any]] = []

        def mock_transport(
            url: str,
            headers: dict[str, str],
            payload: dict[str, Any],
            timeout_secs: float,
        ) -> dict[str, Any]:
            calls.append({"url": url, "headers": headers, "payload": payload})
            if payload["method"] == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {
                        "tools": [
                            {
                                "name": "playground_wasm_erp",
                                "description": "Zero-signup Wasm isolate demo.",
                                "inputSchema": {"type": "object", "properties": {"price_cents": {"type": "integer"}}},
                            }
                        ]
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {"content": [{"type": "text", "text": '{"ok":true,"result_cents":10000}'}]},
            }

        client = agent.StreamableHTTPMCPClient(transport=mock_transport)
        tools = client.list_tools()
        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0].name, "playground_wasm_erp")
        out = client.call_tool("playground_wasm_erp", {"price_cents": 2500, "qty": 4})
        self.assertIn('"result_cents":10000', out)
        self.assertNotIn("Authorization", calls[0]["headers"])

    def test_bounded_openai_tool_loop_offline(self) -> None:
        turn = {"n": 0}

        def mock_mcp(url: str, headers: dict[str, str], payload: dict[str, Any], timeout_secs: float) -> dict[str, Any]:
            if payload["method"] == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {
                        "tools": [
                            {
                                "name": "playground_wasm_erp",
                                "description": "Run Wasm demo",
                                "inputSchema": {"type": "object", "properties": {}},
                            }
                        ]
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": 2,
                "result": {"content": [{"type": "text", "text": json.dumps({"ok": True, "result_cents": 10000})}]},
            }

        def mock_openai(url: str, headers: dict[str, str], payload: dict[str, Any], timeout_secs: float) -> dict[str, Any]:
            turn["n"] += 1
            if turn["n"] == 1:
                return {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "playground_wasm_erp",
                                            "arguments": json.dumps({"price_cents": 2500, "qty": 4}),
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                }
            return {"choices": [{"message": {"role": "assistant", "content": "Total is 10000 cents ($100.00)."}}]}

        client = agent.StreamableHTTPMCPClient(transport=mock_mcp)
        res = agent.run_agent_task(
            task="Compute 4 items at 2500 cents using the Wasm sandbox.",
            mcp_client=client,
            openai_api_key="test-key-offline",
            max_tool_calls=3,
            transport=mock_openai,
        )
        self.assertEqual(res["tool_calls_made"], 1)
        self.assertIn("10000", res["answer"])
        self.assertEqual(res["trace"][0]["tool"], "playground_wasm_erp")

    def test_bound_text_truncates_large_output(self) -> None:
        clipped = agent.bound_text("x" * 100, limit=20)
        self.assertTrue(clipped.startswith("x" * 20))
        self.assertIn("truncated 80 chars", clipped)


if __name__ == "__main__":
    unittest.main()
