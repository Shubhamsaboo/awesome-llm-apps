"""Deterministic offline unit tests for NullClear Web3 Firewall MCP Agent."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from agent import run_llm_agent
from firewall_policy import (
    convert_mcp_tools_to_openai,
    evaluate_firewall_report,
    format_bounded_tool_output,
    validate_address,
    validate_calldata,
    validate_chain,
)
from mcp_client import MCPClientError, StreamableHTTPMCPClient, parse_sse_or_json


class FakeResponse:
    def __init__(
        self,
        body: str,
        *,
        status_code: int = 200,
        content_type: str = "application/json",
        session_id: str | None = None,
    ) -> None:
        self.text = body
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        if session_id:
            self.headers["Mcp-Session-Id"] = session_id


class FirewallPolicyTests(unittest.TestCase):
    def test_validate_chain_and_addresses(self) -> None:
        self.assertEqual(validate_chain("Base"), "base")
        self.assertEqual(
            validate_address("base", "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"),
            "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        )
        self.assertEqual(
            validate_address("solana", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"),
            "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
        )
        with self.assertRaises(ValueError):
            validate_chain("unknown-chain")
        with self.assertRaises(ValueError):
            validate_address("eth", "not-an-address")

    def test_validate_calldata(self) -> None:
        self.assertEqual(validate_calldata("0x095ea7b3"), "0x095ea7b3")
        with self.assertRaises(ValueError):
            validate_calldata("0x123")
        with self.assertRaises(ValueError):
            validate_calldata("095ea7b3")

    def test_evaluate_firewall_report_verdicts(self) -> None:
        safe = evaluate_firewall_report({"recommendedAgentAction": "EXECUTE_SAFE"})
        self.assertEqual(safe.verdict, "ALLOW")

        drainer = evaluate_firewall_report({"recommendedAgentAction": "ABORT_DRAINER_APPROVAL"})
        self.assertEqual(drainer.verdict, "BLOCK")

        caution_default = evaluate_firewall_report({"recommendedAgentAction": "CAUTION_HIGH_RISK"})
        self.assertEqual(caution_default.verdict, "BLOCK")

        caution_allowed = evaluate_firewall_report(
            {"recommendedAgentAction": "CAUTION_HIGH_RISK"}, allow_caution=True
        )
        self.assertEqual(caution_allowed.verdict, "WARN")

    def test_evaluate_firewall_report_fails_closed_on_missing_or_malformed(self) -> None:
        missing = evaluate_firewall_report(None)
        self.assertEqual(missing.verdict, "BLOCK")
        self.assertTrue(missing.fail_closed)

        unknown = evaluate_firewall_report({"recommendedAgentAction": "UNEXPECTED"})
        self.assertEqual(unknown.verdict, "BLOCK")
        self.assertTrue(unknown.fail_closed)

    def test_tool_conversion_and_truncation(self) -> None:
        tools = convert_mcp_tools_to_openai(
            [
                {
                    "name": "nullclear_scan_token",
                    "description": "Scan token",
                    "inputSchema": {"type": "object", "properties": {"chain": {"type": "string"}}},
                }
            ]
        )
        self.assertEqual(tools[0]["function"]["name"], "nullclear_scan_token")
        truncated = format_bounded_tool_output("x" * 200, max_chars=80)
        self.assertLessEqual(len(truncated), 80)
        self.assertIn("truncated", truncated)


class MCPClientAndAgentLoopTests(unittest.TestCase):
    def test_sse_response_parsing(self) -> None:
        sse = 'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"tools":[]}}\n\n'
        parsed = parse_sse_or_json("text/event-stream; charset=utf-8", sse)
        self.assertEqual(parsed["result"]["tools"], [])

    def test_mcp_client_discovery_and_call_tool(self) -> None:
        def fake_post(url: str, *, json: dict, headers: dict, timeout: float) -> FakeResponse:
            method = json["method"]
            if method == "initialize":
                return FakeResponse(
                    '{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-03-26"}}',
                    session_id="sess-1",
                )
            if method == "tools/list":
                return FakeResponse(
                    '{"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"nullclear_scan_token","description":"Scan token","inputSchema":{"type":"object","properties":{}}}]}}'
                )
            if method == "tools/call":
                return FakeResponse(
                    '{"jsonrpc":"2.0","id":3,"result":{"content":[{"type":"text","text":"{\\"recommendedAgentAction\\":\\"EXECUTE_SAFE\\"}"}]}}'
                )
            raise AssertionError(f"Unexpected method {method}")

        client = StreamableHTTPMCPClient("https://example.invalid/mcp", post_fn=fake_post)
        client.initialize()
        tools = client.list_tools()
        self.assertEqual([t["name"] for t in tools], ["nullclear_scan_token"])
        report = client.call_tool("nullclear_scan_token", {"chain": "base", "address": "0x" + "1" * 40})
        self.assertEqual(report["recommendedAgentAction"], "EXECUTE_SAFE")

    def test_mcp_client_raises_on_http_error(self) -> None:
        def fail_post(url: str, *, json: dict, headers: dict, timeout: float) -> FakeResponse:
            return FakeResponse("rate limited", status_code=402)

        client = StreamableHTTPMCPClient("https://example.invalid/mcp", post_fn=fail_post)
        with self.assertRaises(MCPClientError):
            client.initialize()

    def test_run_llm_agent_executes_bounded_tool_loop(self) -> None:
        def fake_post(url: str, *, json: dict, headers: dict, timeout: float) -> FakeResponse:
            method = json["method"]
            if method == "initialize":
                return FakeResponse('{"jsonrpc":"2.0","id":1,"result":{}}')
            if method == "tools/list":
                return FakeResponse(
                    '{"jsonrpc":"2.0","id":2,"result":{"tools":[{"name":"nullclear_preflight_guard","description":"Guard tx","inputSchema":{"type":"object","properties":{"chain":{"type":"string"}}}}]}}'
                )
            if method == "tools/call":
                return FakeResponse(
                    '{"jsonrpc":"2.0","id":3,"result":{"structuredContent":{"recommendedAgentAction":"ABORT_DRAINER_APPROVAL","risk":"unlimited approval"}}}'
                )
            raise AssertionError(f"Unexpected method {method}")

        class FakeCompletions:
            def __init__(self) -> None:
                self.turns = 0

            def create(self, **kwargs):
                self.turns += 1
                if self.turns == 1:
                    tc = SimpleNamespace(
                        id="call_1",
                        function=SimpleNamespace(
                            name="nullclear_preflight_guard",
                            arguments=json.dumps({"chain": "base"}),
                        ),
                    )
                    msg = SimpleNamespace(content="", tool_calls=[tc])
                else:
                    msg = SimpleNamespace(
                        content="Blocked: ABORT_DRAINER_APPROVAL due to unlimited approval.",
                        tool_calls=[],
                    )
                return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

        fake_openai = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
        mcp = StreamableHTTPMCPClient("https://example.invalid/mcp", post_fn=fake_post)
        result = run_llm_agent(
            "Check this Base approval before signing.",
            mcp,
            openai_client=fake_openai,
            max_tool_calls=2,
        )
        self.assertIn("ABORT_DRAINER_APPROVAL", result)


if __name__ == "__main__":
    unittest.main()
