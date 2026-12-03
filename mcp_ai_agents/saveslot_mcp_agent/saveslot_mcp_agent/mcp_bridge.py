"""Deterministic MCP tool discovery, validation, and read-only safety guards."""

from __future__ import annotations

import json
import re
from typing import Any

MAX_TOOL_DISCOVERY_PAGES = 20
OPENAI_FUNCTION_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# SaveSlot MCP write/mutating tools as defined in SaveSlot's MCP surface spec.
WRITE_TOOLS = frozenset(
    {
        "saveslot_write",
        "saveslot_resolve",
        "saveslot_schema_draft",
        "saveslot_delete",
        "saveslot_extract_claim",
        "saveslot_extract_submit",
    }
)


def is_write_tool(tool_name: str) -> bool:
    """Return True when a SaveSlot MCP tool mutates state or schema."""
    return tool_name in WRITE_TOOLS


def truncate_text(text: str, max_chars: int) -> str:
    """Bound tool output length before passing it back to the LLM."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive.")
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n[truncated {omitted} characters]"


async def discover_saveslot_tools(
    session: Any,
    *,
    read_only: bool = False,
) -> list[Any]:
    """Fetch all MCP tools with bounded pagination and optional read-only filtering."""
    tools: list[Any] = []
    cursor = None
    seen_cursors: set[str] = set()

    for _ in range(MAX_TOOL_DISCOVERY_PAGES):
        page = await session.list_tools(cursor=cursor)
        for tool in getattr(page, "tools", []) or []:
            name = getattr(tool, "name", "")
            if read_only and is_write_tool(name):
                continue
            tools.append(tool)
        cursor = getattr(page, "nextCursor", None)
        if not cursor:
            return tools
        if cursor in seen_cursors:
            raise ValueError("MCP tool discovery repeated a pagination cursor.")
        seen_cursors.add(cursor)

    raise ValueError(
        f"MCP tool discovery exceeded {MAX_TOOL_DISCOVERY_PAGES} pages."
    )


def mcp_tool_to_openai_tool(tool: Any) -> dict[str, Any]:
    """Convert an MCP tool descriptor into an OpenAI function-calling definition."""
    name = getattr(tool, "name", "")
    if not isinstance(name, str) or not OPENAI_FUNCTION_NAME_RE.fullmatch(name):
        raise ValueError(f"Invalid MCP tool name for OpenAI function calling: {name!r}")

    raw_schema = getattr(tool, "inputSchema", None)
    if raw_schema is None:
        raw_schema = {"type": "object", "properties": {}}
    if not isinstance(raw_schema, dict) or raw_schema.get("type", "object") != "object":
        raise ValueError(f"MCP tool {name!r} must expose an object JSON schema.")

    parameters = dict(raw_schema)
    parameters.setdefault("type", "object")
    parameters.setdefault("properties", {})

    return {
        "type": "function",
        "function": {
            "name": name,
            "description": getattr(tool, "description", "") or "",
            "parameters": parameters,
        },
    }


def parse_tool_arguments(raw_arguments: str | None) -> tuple[dict[str, Any] | None, str | None]:
    """Parse JSON arguments emitted by the LLM into a dict or an error string."""
    if raw_arguments is None or not raw_arguments.strip():
        return {}, None
    try:
        parsed = json.loads(raw_arguments)
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON arguments: {exc.msg}"
    if not isinstance(parsed, dict):
        return None, "Tool arguments must be a JSON object."
    return parsed, None


def extract_tool_result_text(result: Any, max_chars: int = 16_000) -> str:
    """Extract bounded text from an MCP CallToolResult."""
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        block_type = getattr(block, "type", "text")
        text = getattr(block, "text", None)
        if block_type == "text" and isinstance(text, str):
            parts.append(text)
        else:
            parts.append(f"[{block_type} content omitted]")

    rendered = "\n\n".join(parts).strip() or "(empty tool response)"
    if getattr(result, "isError", False):
        rendered = f"[MCP tool error]\n{rendered}"
    return truncate_text(rendered, max_chars)
