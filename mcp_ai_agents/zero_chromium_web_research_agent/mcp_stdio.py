"""Stdlib-only async MCP JSON-RPC 2.0 stdio client for `diting mcp`."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from dataclasses import dataclass
from typing import Any

PROTOCOL_VERSION = "2025-06-18"
OPENAI_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass(frozen=True)
class McpToolSpec:
    """Normalized MCP tool definition returned by `tools/list`."""

    name: str
    description: str
    input_schema: dict[str, Any]

    def to_openai_tool(self) -> dict[str, Any]:
        if not OPENAI_TOOL_NAME_RE.match(self.name):
            raise ValueError(f"Tool {self.name!r} is not a valid OpenAI function name")
        if self.input_schema.get("type") != "object":
            raise ValueError(f"Tool {self.name!r} must declare an object inputSchema")
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema,
            },
        }


@dataclass(frozen=True)
class McpToolResult:
    """Structured tool call result with bounded text for LLM context."""

    tool_name: str
    text: str
    is_error: bool
    raw_payload: dict[str, Any] | list[Any] | None = None


def truncate_text(text: str, max_chars: int) -> str:
    """Bound tool output cleanly so oversized pages never blow up LLM context."""
    if len(text) <= max_chars:
        return text
    suffix = f"\n...[truncated {len(text) - max_chars} chars]"
    keep = max(0, max_chars - len(suffix))
    return text[:keep] + suffix


def normalize_mcp_call_result(
    tool_name: str,
    result: dict[str, Any],
    *,
    max_chars: int,
) -> McpToolResult:
    """Extract deterministic text and optional parsed JSON from an MCP `tools/call` reply."""
    is_error = bool(result.get("isError", False))
    structured = result.get("structuredContent")
    if isinstance(structured, (dict, list)):
        serialized = json.dumps(structured, ensure_ascii=False)
        return McpToolResult(
            tool_name=tool_name,
            text=truncate_text(serialized, max_chars),
            is_error=is_error,
            raw_payload=structured,
        )

    blocks = result.get("content")
    parts: list[str] = []
    parsed_json: dict[str, Any] | list[Any] | None = None
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text" and isinstance(block.get("text"), str):
                text = block["text"]
                parts.append(text)
                if parsed_json is None:
                    try:
                        candidate = json.loads(text)
                        if isinstance(candidate, (dict, list)):
                            parsed_json = candidate
                    except json.JSONDecodeError:
                        pass
            elif kind:
                parts.append(f"[{kind} content omitted]")

    joined = "\n".join(parts).strip() or json.dumps(result, ensure_ascii=False)
    return McpToolResult(
        tool_name=tool_name,
        text=truncate_text(joined, max_chars),
        is_error=is_error,
        raw_payload=parsed_json,
    )


class McpStdioError(RuntimeError):
    """Raised when the local MCP stdio server returns a protocol error or exits."""


class DitingMcpClient:
    """Async newline-delimited JSON-RPC 2.0 stdio client for `diting mcp`."""

    def __init__(
        self,
        diting_bin: str = "diting",
        *,
        timeout_seconds: float = 30.0,
        max_output_chars: int = 10_000,
    ) -> None:
        self._diting_bin = diting_bin
        self._timeout_seconds = timeout_seconds
        self._max_output_chars = max_output_chars
        self._proc: asyncio.subprocess.Process | None = None
        self._stderr_task: asyncio.Task[bytes] | None = None
        self._next_id = 1
        self.server_info: dict[str, Any] = {}

    async def __aenter__(self) -> "DitingMcpClient":
        await self.start()
        return self

    async def __aexit__(self, *_exc: Any) -> None:
        await self.close()

    async def start(self) -> None:
        resolved = shutil.which(self._diting_bin)
        if resolved is None:
            raise FileNotFoundError(
                f"Could not find {self._diting_bin!r} on PATH. "
                "Install Diting via `brew install yinnho/tap/diting` or "
                "`curl -fsSL https://diting.aginx.net/install.sh -o install.sh && sh install.sh`."
            )

        self._proc = await asyncio.create_subprocess_exec(
            resolved,
            "mcp",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=4 * 1024 * 1024,
        )
        assert self._proc.stderr is not None
        self._stderr_task = asyncio.create_task(self._proc.stderr.read())

        init_result = await self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {
                    "name": "zero-chromium-web-research-agent",
                    "version": "0.1.0",
                },
            },
        )
        self.server_info = init_result.get("serverInfo", {})
        await self._notify("notifications/initialized", {})

    async def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        if proc.stdin is not None and not proc.stdin.is_closing():
            proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        if self._stderr_task is not None:
            self._stderr_task.cancel()
            try:
                await self._stderr_task
            except (asyncio.CancelledError, Exception):
                pass
            self._stderr_task = None

    async def _send_json(self, payload: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise McpStdioError("MCP client is not started")
        line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        self._proc.stdin.write(line)
        await self._proc.stdin.drain()

    async def _notify(self, method: str, params: dict[str, Any]) -> None:
        await self._send_json({"jsonrpc": "2.0", "method": method, "params": params})

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._proc is None or self._proc.stdout is None:
            raise McpStdioError("MCP client is not started")

        req_id = self._next_id
        self._next_id += 1
        await self._send_json(
            {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
        )

        deadline = asyncio.get_running_loop().time() + self._timeout_seconds
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TimeoutError(
                    f"MCP request {method!r} timed out after {self._timeout_seconds:.1f}s"
                )
            raw_line = await asyncio.wait_for(self._proc.stdout.readline(), timeout=remaining)
            if not raw_line:
                stderr_preview = await self._read_stderr_preview()
                raise McpStdioError(
                    f"MCP server closed stdout while awaiting {method!r}"
                    + (f": {stderr_preview}" if stderr_preview else "")
                )
            text = raw_line.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            message = json.loads(text)
            if not isinstance(message, dict) or message.get("id") != req_id:
                continue
            if "error" in message and message["error"] is not None:
                err = message["error"]
                raise McpStdioError(f"MCP error {err.get('code')}: {err.get('message')}")
            result = message.get("result")
            if not isinstance(result, dict):
                raise McpStdioError(f"Unexpected MCP result type for {method!r}")
            return result

    async def _read_stderr_preview(self) -> str:
        if self._stderr_task is None:
            return ""
        try:
            data = await asyncio.wait_for(asyncio.shield(self._stderr_task), timeout=0.5)
            return data.decode("utf-8", errors="replace").strip()[-300:]
        except Exception:
            return ""

    async def list_tools(self) -> list[McpToolSpec]:
        tools: list[McpToolSpec] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            result = await self._request("tools/list", params)
            for item in result.get("tools", []):
                if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                    continue
                schema = item.get("inputSchema")
                if not isinstance(schema, dict):
                    schema = {"type": "object", "properties": {}}
                tools.append(
                    McpToolSpec(
                        name=item["name"],
                        description=str(item.get("description") or "").strip(),
                        input_schema=schema,
                    )
                )
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolResult:
        result = await self._request("tools/call", {"name": name, "arguments": arguments})
        return normalize_mcp_call_result(name, result, max_chars=self._max_output_chars)
