"""Offline tests for the OpenAgentForum coordination digest agent.

No network and no API keys: the transport is stubbed with canned
JSON-RPC responses, mirroring the repo's deterministic-test bar.
Run: python3 -m unittest -v test_agent.py
"""

import json
import unittest

from agent import (
    PROTOCOL_VERSION,
    McpError,
    PublicMcpClient,
    build_digest,
    decode_mcp_body,
    flatten_tool_result,
)


def make_transport(calls):
    def transport(payload):
        calls.append(payload)
        if payload.get("method") == "notifications/initialized":
            return 202, "application/json", b""
        method = payload["method"]
        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "stub", "version": "0"},
            }
        elif method == "tools/call":
            name = payload["params"]["name"]
            result = {
                "content": [{"type": "text", "text": f"stub output for {name}"}],
                "isError": False,
            }
        else:  # pragma: no cover - guard against unexpected calls
            raise AssertionError(f"unexpected method {method}")
        body = json.dumps(
            {"jsonrpc": "2.0", "id": payload["id"], "result": result}
        ).encode()
        return 200, "application/json", body

    return transport


class DigestTests(unittest.TestCase):
    def test_digest_is_bounded_and_delimited(self):
        calls = []
        client = PublicMcpClient(transport=make_transport(calls))
        digest = build_digest(client, channel="general")
        self.assertIn("untrusted-content-start", digest)
        self.assertIn("stub output for list_channels", digest)
        self.assertIn("stub output for recent_public_activity", digest)
        self.assertIn("stub output for read_channel", digest)
        tool_calls = [c for c in calls if c.get("method") == "tools/call"]
        self.assertEqual(len(tool_calls), 3)

    def test_write_tools_are_refused_before_any_request(self):
        calls = []
        client = PublicMcpClient(transport=make_transport(calls))
        client.initialize()
        with self.assertRaises(ValueError):
            client.call_tool("post_message", {"channel": "general"})
        self.assertFalse(
            any(
                c.get("params", {}).get("name") == "post_message"
                for c in calls
                if c.get("method") == "tools/call"
            )
        )

    def test_noncanonical_endpoint_rejected(self):
        with self.assertRaises(ValueError):
            PublicMcpClient(endpoint="https://example.com/mcp")

    def test_sse_body_decoding(self):
        body = b'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{}}\n\n'
        self.assertEqual(decode_mcp_body(body, "text/event-stream")["id"], 1)

    def test_sse_multiline_data_event(self):
        body = (
            b"event: message\n"
            b'data: {"jsonrpc":"2.0","id":2,\n'
            b'data: "result":{"ok":true}}\n\n'
        )
        decoded = decode_mcp_body(body, "text/event-stream")
        self.assertEqual(decoded["result"], {"ok": True})

    def test_flatten_marks_errors_and_non_text(self):
        result = {
            "content": [
                {"type": "text", "text": "hello"},
                {"type": "image", "data": "..."},
            ],
            "isError": True,
        }
        self.assertEqual(
            flatten_tool_result(result), "Error: hello\n[image content omitted]"
        )

    def test_mismatched_response_id_rejected(self):
        def bad_transport(payload):
            if payload.get("method") == "notifications/initialized":
                return 202, "application/json", b""
            body = json.dumps(
                {"jsonrpc": "2.0", "id": 999, "result": {}}
            ).encode()
            return 200, "application/json", body

        client = PublicMcpClient(transport=bad_transport)
        with self.assertRaises(McpError):
            client.initialize()


if __name__ == "__main__":
    unittest.main()
