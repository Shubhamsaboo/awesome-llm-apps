"""Stateless Streamable HTTP JSON-RPC 2.0 MCP client and multi-server registry.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import itertools
import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from .config import validate_endpoint_url

MAX_TOOL_DISCOVERY_PAGES = 100
MAX_TOOL_RESULT_CHARS = 12_000
OPENAI_FUNCTION_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class MCPError(RuntimeError):
    """Raised when an MCP transport, protocol, or discovery call fails."""


@dataclass(frozen=True)
class MCPToolDefinition:
    """Normalized MCP tool definition bound to its owning server."""

    server_name: str
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only_hint: bool | None = None

    def to_openai_tool(self) -> dict[str, Any]:
        """Convert to an OpenAI Chat Completions function tool schema."""
        if not OPENAI_FUNCTION_NAME_RE.fullmatch(self.name):
            raise MCPError(
                f"MCP tool name {self.name!r} from server {self.server_name!r} is not "
                "a valid OpenAI function name (must match ^[A-Za-z0-9_-]{1,64}$)."
            )
        if not isinstance(self.input_schema, dict) or self.input_schema.get("type", "object") != "object":
            raise MCPError(
                f"MCP tool {self.name!r} from server {self.server_name!r} must have an "
                "object inputSchema."
            )
        parameters = dict(self.input_schema)
        parameters.setdefault("type", "object")
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }


def limit_text(text: str, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Bound text before it enters model context or logs."""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n[truncated {omitted} characters]"


def extract_tool_result_text(result: dict[str, Any], *, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Extract model-safe text from an MCP tools/call result without binary blobs."""
    structured = result.get("structuredContent")
    if structured is not None:
        return limit_text(json.dumps(structured, ensure_ascii=False, default=str), max_chars=max_chars)

    parts: list[str] = []
    content = result.get("content")
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "unknown")
            text = block.get("text")
            if block_type == "text" and isinstance(text, str):
                parts.append(text)
            else:
                parts.append(f"[{block_type} content omitted]")
    return limit_text("\n\n".join(parts) or "(no text result)", max_chars=max_chars)


def _parse_mcp_http_payload(response: httpx.Response, *, server_name: str) -> dict[str, Any]:
    """Parse either direct JSON or Streamable HTTP SSE (`data: ...`) JSON-RPC payload."""
    content_type = (response.headers.get("content-type") or "").lower()
    if "text/event-stream" in content_type:
        data_lines: list[str] = []
        for raw_line in response.text.splitlines():
            line = raw_line.strip()
            if line.startswith("data:"):
                chunk = line[len("data:") :].strip()
                if chunk and chunk != "[DONE]":
                    data_lines.append(chunk)
        for chunk in reversed(data_lines):
            try:
                parsed = json.loads(chunk)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and ("result" in parsed or "error" in parsed):
                return parsed
        raise MCPError(f"[{server_name}] SSE response did not contain a JSON-RPC payload.")

    try:
        parsed = response.json()
    except ValueError as exc:
        raise MCPError(f"[{server_name}] Server returned non-JSON response.") from exc
    if not isinstance(parsed, dict):
        raise MCPError(f"[{server_name}] Expected JSON-RPC object response.")
    return parsed


class StreamableHTTPMCPClient:
    """Minimal stateless Streamable HTTP JSON-RPC 2.0 client."""

    def __init__(
        self,
        server_name: str,
        url: str,
        *,
        bearer_token: str | None = None,
        timeout: float = 30.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.server_name = server_name
        self.url = validate_endpoint_url(url, label=f"{server_name} MCP URL")
        self._bearer_token = bearer_token
        self.timeout = timeout
        self._external_client = http_client
        self._request_ids = itertools.count(1)

    async def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send one stateless JSON-RPC 2.0 request over Streamable HTTP POST."""
        req_id = next(self._request_ids)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._bearer_token:
            headers["Authorization"] = f"Bearer {self._bearer_token}"

        body = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params or {},
        }

        try:
            if self._external_client is not None:
                response = await self._external_client.post(
                    self.url, headers=headers, json=body, timeout=self.timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(self.url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise MCPError(f"[{self.server_name}] Transport error calling {method}: {exc}") from exc

        if response.status_code == 401:
            www_auth = response.headers.get("www-authenticate", "")
            hint = f" ({www_auth})" if www_auth else ""
            raise MCPError(
                f"[{self.server_name}] Unauthorized (HTTP 401){hint}. "
                "Provide a valid OAuth 2.1 access token (`zmcp_at_...`)."
            )
        if response.status_code == 429:
            retry_after = response.headers.get("retry-after")
            suffix = f" Retry-After: {retry_after}s." if retry_after else ""
            raise MCPError(f"[{self.server_name}] Rate limited (HTTP 429).{suffix}")
        if response.status_code >= 400:
            snippet = response.text.strip()[:300]
            raise MCPError(
                f"[{self.server_name}] HTTP {response.status_code} calling {method}: {snippet}"
            )

        payload = _parse_mcp_http_payload(response, server_name=self.server_name)
        if "error" in payload and payload["error"] is not None:
            err = payload["error"]
            if isinstance(err, dict):
                code = err.get("code", "unknown")
                message = err.get("message", "MCP error")
                raise MCPError(f"[{self.server_name}] JSON-RPC error {code}: {message}")
            raise MCPError(f"[{self.server_name}] JSON-RPC error: {err}")

        result = payload.get("result")
        if not isinstance(result, dict):
            raise MCPError(f"[{self.server_name}] Missing JSON-RPC result object for {method}.")
        return result

    async def list_tools(self) -> list[MCPToolDefinition]:
        """Discover all tools with bounded pagination and repeated-cursor detection."""
        tools: list[MCPToolDefinition] = []
        cursor: str | None = None
        seen_cursors: set[str] = set()

        for _ in range(MAX_TOOL_DISCOVERY_PAGES):
            params: dict[str, Any] = {"cursor": cursor} if cursor else {}
            result = await self.rpc("tools/list", params)
            raw_tools = result.get("tools")
            if not isinstance(raw_tools, list):
                raise MCPError(f"[{self.server_name}] tools/list did not return a tools list.")

            for item in raw_tools:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    raise MCPError(f"[{self.server_name}] Tool entry is missing a name.")
                input_schema = item.get("inputSchema")
                if input_schema is None:
                    input_schema = {"type": "object", "properties": {}}
                annotations = item.get("annotations")
                read_only_hint = (
                    annotations.get("readOnlyHint")
                    if isinstance(annotations, dict) and isinstance(annotations.get("readOnlyHint"), bool)
                    else None
                )
                tools.append(
                    MCPToolDefinition(
                        server_name=self.server_name,
                        name=name,
                        description=str(item.get("description") or "").strip(),
                        input_schema=input_schema,
                        read_only_hint=read_only_hint,
                    )
                )

            next_cursor = result.get("nextCursor")
            if not next_cursor:
                return tools
            next_cursor_str = str(next_cursor)
            if next_cursor_str in seen_cursors:
                raise MCPError(
                    f"[{self.server_name}] tools/list repeated pagination cursor {next_cursor_str!r}."
                )
            seen_cursors.add(next_cursor_str)
            cursor = next_cursor_str

        raise MCPError(
            f"[{self.server_name}] tools/list exceeded {MAX_TOOL_DISCOVERY_PAGES} pages; aborting."
        )

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[str, bool]:
        """Invoke a tool by name and return `(bounded_text, is_error)`."""
        result = await self.rpc(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        is_error = bool(result.get("isError", False))
        return extract_tool_result_text(result), is_error


class MultiServerMCPRegistry:
    """Combines multiple Streamable HTTP MCP servers with strict collision checks."""

    def __init__(self, clients: list[StreamableHTTPMCPClient]) -> None:
        self._clients = list(clients)
        self._tools_by_name: dict[str, MCPToolDefinition] = {}
        self._client_by_tool: dict[str, StreamableHTTPMCPClient] = {}

    @property
    def tools(self) -> list[MCPToolDefinition]:
        return list(self._tools_by_name.values())

    def get_tool(self, name: str) -> MCPToolDefinition | None:
        return self._tools_by_name.get(name)

    async def discover_all(self) -> list[MCPToolDefinition]:
        """Discover tools across all registered servers and fail on duplicate names."""
        discovered: dict[str, MCPToolDefinition] = {}
        routing: dict[str, StreamableHTTPMCPClient] = {}

        for client in self._clients:
            server_tools = await client.list_tools()
            for tool in server_tools:
                if tool.name in discovered:
                    existing = discovered[tool.name]
                    raise MCPError(
                        f"Duplicate MCP tool name {tool.name!r} exposed by both "
                        f"{existing.server_name!r} and {tool.server_name!r}. Refusing to route ambiguously."
                    )
                # Validate OpenAI compatibility up front so broken schemas fail fast.
                tool.to_openai_tool()
                discovered[tool.name] = tool
                routing[tool.name] = client

        self._tools_by_name = discovered
        self._client_by_tool = routing
        return self.tools

    def to_openai_tools(self, *, exclude_names: set[str] | None = None) -> list[dict[str, Any]]:
        excluded = exclude_names or set()
        return [
            tool.to_openai_tool()
            for tool in self._tools_by_name.values()
            if tool.name not in excluded
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[str, bool, str]:
        """Call a discovered tool and return `(text, is_error, server_name)`."""
        client = self._client_by_tool.get(name)
        if client is None:
            raise MCPError(f"Unknown MCP tool: {name!r}.")
        text, is_error = await client.call_tool(name, arguments)
        return text, is_error, client.server_name
