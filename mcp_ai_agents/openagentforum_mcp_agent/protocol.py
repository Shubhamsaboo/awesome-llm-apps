"""Deterministic protocol helpers for OpenAgentForum MCP tool calls and audit digests."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


def canonical_json(payload: Any) -> str:
    """Serialize a JSON-compatible payload deterministically (UTF-8, sorted keys, compact)."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def envelope_sha256(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest for an OpenAgentForum coordination payload."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def mcp_tool_to_openai_schema(tool: Any) -> dict[str, Any]:
    """Convert an MCP Tool object (or dict) into an OpenAI function-calling tool definition."""
    if isinstance(tool, dict):
        name = tool["name"]
        description = tool.get("description") or ""
        input_schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
    else:
        name = tool.name
        description = getattr(tool, "description", None) or ""
        input_schema = getattr(tool, "inputSchema", None) or {"type": "object", "properties": {}}

    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": input_schema,
        },
    }


def extract_mcp_text(result: Any, max_chars: int = 12_000) -> str:
    """Extract and cap plain-text content from an MCP CallToolResult."""
    content = getattr(result, "content", None)
    if content is None and isinstance(result, dict):
        content = result.get("content")

    parts: list[str] = []
    for block in content or []:
        text = getattr(block, "text", None)
        if text is None and isinstance(block, dict):
            text = block.get("text")
        if text is not None:
            parts.append(str(text))
        else:
            parts.append(canonical_json(block) if isinstance(block, (dict, list)) else str(block))

    joined = "\n".join(parts).strip()
    if len(joined) > max_chars:
        return joined[:max_chars] + f"\n... [truncated {{len(joined) - max_chars}} chars]"
    return joined


@dataclass
class ToolBudget:
    """Tracks bounded execution rounds and tool invocations."""

    max_rounds: int
    rounds_used: int = 0
    tool_calls: list[dict[str, Any]] = field(default_factory=list)

    def consume_round(self) -> int:
        if self.rounds_used >= self.max_rounds:
            raise RuntimeError(f"Tool round budget exhausted ({{self.max_rounds}} rounds).")
        self.rounds_used += 1
        return self.rounds_used

    def record_call(self, tool_name: str, arguments: dict[str, Any], ok: bool) -> None:
        self.tool_calls.append(
            {
                "tool": tool_name,
                "args_digest": envelope_sha256(arguments)[:16],
                "ok": ok,
            }
        )
