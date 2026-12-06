"""Bounded Streamable HTTP MCP client for battle.training.

Uses the Python standard library only so tool discovery and arena queries work
out of the box without third-party dependencies or LLM API keys.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

DEFAULT_MCP_URL = "https://api.battle.training/mcp"
DEFAULT_PROTOCOL_VERSION = "2025-03-26"
DEFAULT_USER_AGENT = "battle-training-mcp-agent/1.0"
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MiB upper bound
DEFAULT_MAX_TOOL_RESULT_CHARS = 12_000
MAX_TOOL_DISCOVERY_PAGES = 50


class MCPError(RuntimeError):
    """Structured error raised for transport, protocol, or JSON-RPC failures."""

    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class MCPTool:
    """Normalized MCP tool descriptor returned by ``tools/list``."""

    name: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})
    title: str = ""


@dataclass(frozen=True)
class MCPToolResult:
    """Normalized response from ``tools/call``."""

    text: str
    structured_content: Any | None = None
    is_error: bool = False
    raw_content: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class HTTPResponseData:
    """Minimal HTTP response container for injectable transports."""

    status: int
    headers: dict[str, str]
    body: bytes


TransportFunc = Callable[[str, bytes, dict[str, str], float, int], HTTPResponseData]


def limit_text(text: str, max_chars: int = DEFAULT_MAX_TOOL_RESULT_CHARS) -> str:
    """Bound text length cleanly before passing it to an LLM context or terminal."""
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n[truncated {omitted} characters]"


def parse_mcp_response_body(raw_text: str) -> dict[str, Any]:
    """Parse either a direct JSON-RPC payload or an SSE ``event: message`` stream."""
    stripped = raw_text.strip()
    if not stripped:
        raise MCPError("Empty response body from MCP server.")

    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise MCPError(f"Invalid JSON response from MCP server: {exc}") from exc
        if not isinstance(parsed, dict):
            raise MCPError("Expected JSON object in MCP response.")
        return parsed

    # Streamable HTTP SSE format: collect one or more `data:` blocks per event.
    messages: list[dict[str, Any]] = []
    data_lines: list[str] = []

    def _flush_event() -> None:
        if not data_lines:
            return
        payload = "\n".join(data_lines).strip()
        data_lines.clear()
        if not payload or payload == "[DONE]":
            return
        try:
            obj = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise MCPError(f"Invalid JSON in SSE data frame: {exc}") from exc
        if isinstance(obj, dict):
            messages.append(obj)

    for line in raw_text.splitlines():
        if not line.strip():
            _flush_event()
            continue
        if line.startswith(":"):
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())

    _flush_event()

    if not messages:
        raise MCPError("No JSON-RPC message found in SSE response from MCP server.")

    # Prefer the last message that carries a JSON-RPC result or error.
    for msg in reversed(messages):
        if "result" in msg or "error" in msg:
            return msg
    return messages[-1]


def _default_http_transport(
    url: str,
    payload: bytes,
    headers: dict[str, str],
    timeout: float,
    max_response_bytes: int,
) -> HTTPResponseData:
    """Execute a bounded POST request via ``urllib.request``."""
    request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            resp_headers = {k.lower(): v for k, v in response.headers.items()}
            body = response.read(max_response_bytes + 1)
    except urllib.error.HTTPError as exc:
        err_snippet = ""
        try:
            err_snippet = exc.read(512).decode("utf-8", errors="replace").strip()
        except Exception:
            pass
        detail = f": {err_snippet}" if err_snippet else ""
        raise MCPError(
            f"MCP server returned HTTP {exc.code}{detail}",
            status=exc.code,
        ) from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            raise MCPError(f"MCP request timed out after {timeout:.1f}s.") from exc
        raise MCPError(f"Failed to reach MCP server at {url}: {reason}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise MCPError(f"MCP request timed out after {timeout:.1f}s.") from exc

    if len(body) > max_response_bytes:
        raise MCPError(
            f"MCP response exceeded maximum allowed size ({max_response_bytes} bytes)."
        )

    return HTTPResponseData(status=status, headers=resp_headers, body=body)


class BattleTrainingMCPClient:
    """Synchronous, bounded Streamable HTTP JSON-RPC 2.0 client for MCP."""

    def __init__(
        self,
        url: str = DEFAULT_MCP_URL,
        *,
        api_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        user_agent: str = DEFAULT_USER_AGENT,
        transport: TransportFunc | None = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if max_response_bytes <= 0:
            raise ValueError("max_response_bytes must be positive")

        self.url = url
        self._api_key = api_key.strip() if api_key else None
        self.timeout = float(timeout)
        self.max_response_bytes = int(max_response_bytes)
        self.user_agent = user_agent
        self._transport = transport or _default_http_transport
        self._request_id = 0
        self.session_id: str | None = None
        self.server_info: dict[str, Any] = {}
        self.instructions: str = ""

    def _next_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _build_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": self.user_agent,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send one JSON-RPC 2.0 request and return its ``result`` object."""
        envelope: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": method,
        }
        if params is not None:
            envelope["params"] = params

        payload = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
        response = self._transport(
            self.url,
            payload,
            self._build_headers(),
            self.timeout,
            self.max_response_bytes,
        )

        if response.status >= 400:
            snippet = response.body[:512].decode("utf-8", errors="replace").strip()
            raise MCPError(
                f"MCP server returned HTTP {response.status}: {snippet}",
                status=response.status,
            )

        sid = response.headers.get("mcp-session-id")
        if sid:
            self.session_id = sid

        raw_text = response.body.decode("utf-8", errors="replace")
        message = parse_mcp_response_body(raw_text)

        if "error" in message and message["error"] is not None:
            err = message["error"]
            if isinstance(err, dict):
                code = err.get("code")
                msg = err.get("message") or json.dumps(err, ensure_ascii=False)
                raise MCPError(f"MCP error ({code}): {msg}", code=code)
            raise MCPError(f"MCP error: {err}")

        result = message.get("result")
        if not isinstance(result, dict):
            raise MCPError(f"MCP response for '{method}' is missing a 'result' object.")
        return result

    def initialize(
        self,
        *,
        client_name: str = "battle-training-mcp-agent",
        client_version: str = "0.1.0",
    ) -> dict[str, Any]:
        """Perform the MCP ``initialize`` handshake."""
        result = self.rpc(
            "initialize",
            {
                "protocolVersion": DEFAULT_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": client_name, "version": client_version},
            },
        )
        server_info = result.get("serverInfo")
        if isinstance(server_info, dict):
            self.server_info = server_info
        instructions = result.get("instructions")
        if isinstance(instructions, str):
            self.instructions = instructions
        return result

    def list_tools(self) -> list[MCPTool]:
        """Discover every tool advertised by the server with bounded pagination."""
        tools: list[MCPTool] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()

        for _ in range(MAX_TOOL_DISCOVERY_PAGES):
            params: dict[str, Any] = {"cursor": cursor} if cursor else {}
            result = self.rpc("tools/list", params)
            raw_tools = result.get("tools", [])
            if not isinstance(raw_tools, list):
                raise MCPError("MCP 'tools/list' result has a non-list 'tools' field.")

            for item in raw_tools:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                    continue
                schema = item.get("inputSchema")
                if not isinstance(schema, dict):
                    schema = {"type": "object", "properties": {}}
                tools.append(
                    MCPTool(
                        name=item["name"],
                        title=str(item.get("title") or ""),
                        description=str(item.get("description") or ""),
                        input_schema=schema,
                    )
                )

            next_cursor = result.get("nextCursor")
            if not next_cursor:
                return tools
            if not isinstance(next_cursor, str) or next_cursor in seen_cursors:
                raise MCPError("MCP tool discovery repeated or returned invalid cursor.")
            seen_cursors.add(next_cursor)
            cursor = next_cursor

        raise MCPError(
            f"MCP tool discovery exceeded {MAX_TOOL_DISCOVERY_PAGES} pages."
        )

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> MCPToolResult:
        """Invoke one MCP tool and extract its text / structured payload."""
        result = self.rpc(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        is_error = bool(result.get("isError", False))
        structured = result.get("structuredContent")

        raw_blocks: list[dict[str, Any]] = []
        text_parts: list[str] = []
        for block in result.get("content") or []:
            if not isinstance(block, dict):
                continue
            raw_blocks.append(block)
            if block.get("type") == "text" and isinstance(block.get("text"), str):
                text_parts.append(block["text"])
            else:
                btype = block.get("type", "unknown")
                text_parts.append(f"[{btype} content omitted]")

        if structured is not None and not text_parts:
            text = json.dumps(structured, ensure_ascii=False)
        else:
            text = "\n\n".join(text_parts)

        return MCPToolResult(
            text=text,
            structured_content=structured,
            is_error=is_error,
            raw_content=tuple(raw_blocks),
        )

    def call_tool_json(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a JSON-returning MCP tool and decode its payload into a dict."""
        res = self.call_tool(name, arguments)
        if res.is_error:
            raise MCPError(f"MCP tool '{name}' failed: {res.text or 'unknown error'}")
        if isinstance(res.structured_content, dict):
            return res.structured_content
        try:
            parsed = json.loads(res.text)
        except json.JSONDecodeError as exc:
            raise MCPError(
                f"MCP tool '{name}' returned non-JSON text: {limit_text(res.text, 200)}"
            ) from exc
        if not isinstance(parsed, dict):
            raise MCPError(f"MCP tool '{name}' returned JSON of type {type(parsed).__name__}, expected object.")
        return parsed
