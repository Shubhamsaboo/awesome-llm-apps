"""Minimal Streamable HTTP JSON-RPC 2.0 client for remote MCP servers."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

try:
    import httpx
except ImportError:  # pragma: no cover - stdlib urllib fallback
    httpx = None  # type: ignore[assignment]


@dataclass
class _StdlibResponse:
    status_code: int
    headers: dict[str, str]
    text: str


def _stdlib_post(
    url: str,
    *,
    json_payload: dict[str, Any],
    headers: dict[str, str],
    timeout: float,
) -> _StdlibResponse:
    data = json.dumps(json_payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return _StdlibResponse(
                status_code=resp.status,
                headers={k.lower(): v for k, v in resp.headers.items()},
                text=resp.read().decode("utf-8", errors="replace"),
            )
    except urllib.error.HTTPError as exc:
        return _StdlibResponse(
            status_code=exc.code,
            headers={k.lower(): v for k, v in exc.headers.items()},
            text=exc.read().decode("utf-8", errors="replace"),
        )
    except urllib.error.URLError as exc:
        raise MCPClientError(f"Network error contacting {url}: {exc}") from exc

DEFAULT_MCP_URL = "https://api.nullclear.dev/mcp"
DEFAULT_TIMEOUT_SECONDS = 25.0


class MCPClientError(RuntimeError):
    """Raised when an MCP transport or JSON-RPC protocol error occurs."""


def parse_sse_or_json(content_type: str, body_text: str) -> dict[str, Any]:
    """Parse either direct application/json or text/event-stream MCP responses."""
    lowered = (content_type or "").lower()
    if "text/event-stream" in lowered:
        last_payload: dict[str, Any] | None = None
        for line in body_text.splitlines():
            if line.startswith("data:"):
                raw = line[len("data:") :].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict):
                    last_payload = parsed
        if last_payload is None:
            raise MCPClientError("SSE response contained no JSON-RPC payload.")
        return last_payload

    try:
        parsed = json.loads(body_text)
    except json.JSONDecodeError as exc:
        raise MCPClientError(f"Invalid JSON from MCP endpoint: {exc}") from exc
    if not isinstance(parsed, dict):
        raise MCPClientError("Expected JSON object in MCP JSON-RPC response.")
    return parsed


def extract_tool_payload(result: dict[str, Any]) -> Any:
    """Prefer structuredContent when present; otherwise parse MCP text blocks."""
    if not isinstance(result, dict):
        return result
    if "structuredContent" in result and result["structuredContent"] is not None:
        return result["structuredContent"]
    content = result.get("content")
    if isinstance(content, list):
        texts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        joined = "\n".join(t for t in texts if t).strip()
        if joined:
            try:
                return json.loads(joined)
            except json.JSONDecodeError:
                return joined
    return result


class StreamableHTTPMCPClient:
    """Lightweight client for stateless/sessioned Streamable HTTP MCP endpoints."""

    def __init__(
        self,
        server_url: str = DEFAULT_MCP_URL,
        *,
        api_key: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        post_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.server_url = server_url
        self.api_key = (api_key or "").strip() or None
        self.timeout_seconds = timeout_seconds
        self._post_fn = post_fn
        self._request_id = 0
        self._session_id: str | None = None

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "nullclear-web3-firewall-mcp-agent/0.1.0",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send a single JSON-RPC 2.0 request over Streamable HTTP."""
        self._request_id += 1
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params

        if self._post_fn is not None:
            response = self._post_fn(
                self.server_url,
                json=payload,
                headers=self._headers(),
                timeout=self.timeout_seconds,
            )
        elif httpx is not None:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    self.server_url,
                    json=payload,
                    headers=self._headers(),
                )
        else:
            response = _stdlib_post(
                self.server_url,
                json_payload=payload,
                headers=self._headers(),
                timeout=self.timeout_seconds,
            )

        if response.status_code >= 400:
            raise MCPClientError(
                f"MCP HTTP {response.status_code} for {method}: {response.text[:300]}"
            )

        session_id = response.headers.get("mcp-session-id") or response.headers.get(
            "Mcp-Session-Id"
        )
        if session_id:
            self._session_id = session_id

        body = parse_sse_or_json(response.headers.get("content-type", ""), response.text)
        if "error" in body and body["error"]:
            raise MCPClientError(f"MCP error on {method}: {body['error']}")
        result = body.get("result")
        if not isinstance(result, dict):
            raise MCPClientError(f"Missing result object on {method}.")
        return result

    def initialize(self) -> dict[str, Any]:
        """Perform MCP protocol handshake."""
        return self.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {
                    "name": "nullclear-web3-firewall-mcp-agent",
                    "version": "0.1.0",
                },
            },
        )

    def list_tools(self) -> list[dict[str, Any]]:
        """Discover all advertised MCP tools across pagination cursors."""
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(20):
            params = {"cursor": cursor} if cursor else {}
            result = self.rpc("tools/list", params)
            batch = result.get("tools") or []
            if isinstance(batch, list):
                tools.extend(t for t in batch if isinstance(t, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Invoke a named MCP tool and return its decoded JSON or text payload."""
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise MCPClientError(f"Tool {name!r} returned isError=true: {result}")
        return extract_tool_payload(result)
