"""Minimal Streamable HTTP JSON-RPC 2.0 client for read-only remote MCP servers."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

DEFAULT_MCP_URL = "https://neolit.ai/world/mcp"
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
DEFAULT_TIMEOUT_SECONDS = 15.0


class McpError(RuntimeError):
    """Raised when a remote MCP endpoint returns an HTTP or JSON-RPC error."""


TransportFn = Callable[[str, dict[str, str], bytes, float], tuple[int, dict[str, str], bytes]]


def _urllib_transport(
    url: str,
    headers: dict[str, str],
    body: bytes,
    timeout: float,
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, resp_headers, resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise McpError(f"HTTP {exc.code} from {url}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise McpError(f"Network error calling {url}: {exc.reason}") from exc


def parse_json_or_sse(raw: bytes) -> dict[str, Any]:
    """Parse either plain application/json or text/event-stream MCP payloads."""
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        raise McpError("Empty response body from MCP server")
    if text.startswith("{"):
        return json.loads(text)
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("data:"):
            candidate = line[5:].strip()
            if candidate and candidate != "[DONE]":
                return json.loads(candidate)
    raise McpError(f"Unsupported MCP response payload: {text[:160]}")


@dataclass
class StreamableHttpMcpClient:
    """Bounded, zero-dependency Streamable HTTP MCP client."""

    endpoint: str = DEFAULT_MCP_URL
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    max_calls: int = 8
    user_agent: str = "proof-ranked-mcp-agent-scout/0.1"
    transport: TransportFn = _urllib_transport
    session_id: str | None = field(default=None, init=False)
    _call_count: int = field(default=0, init=False)
    _next_id: int = field(default=1, init=False)

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._call_count >= self.max_calls:
            raise McpError(f"Tool call budget exceeded ({self.max_calls} calls)")
        self._call_count += 1
        req_id = self._next_id
        self._next_id += 1

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": self.user_agent,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id

        payload = json.dumps(
            {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
        ).encode("utf-8")

        status, resp_headers, raw = self.transport(self.endpoint, headers, payload, self.timeout)
        if status < 200 or status >= 300:
            raise McpError(f"Unexpected HTTP {status} for {method}")
        if "mcp-session-id" in resp_headers:
            self.session_id = resp_headers["mcp-session-id"]

        data = parse_json_or_sse(raw)
        if "error" in data and data["error"] is not None:
            raise McpError(f"JSON-RPC error on {method}: {data['error']}")
        return data.get("result") or {}

    def initialize(self) -> dict[str, Any]:
        return self.rpc(
            "initialize",
            {
                "protocolVersion": DEFAULT_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "proof-ranked-mcp-agent-scout", "version": "0.1.0"},
            },
        )

    def list_tools(self) -> list[dict[str, Any]]:
        result = self.rpc("tools/list", {})
        tools = result.get("tools")
        return tools if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = self.rpc("tools/call", {"name": name, "arguments": arguments or {}})
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        content = result.get("content") or []
        if content and isinstance(content[0], dict) and isinstance(content[0].get("text"), str):
            try:
                parsed = json.loads(content[0]["text"])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                return {"text": content[0]["text"]}
        return result
