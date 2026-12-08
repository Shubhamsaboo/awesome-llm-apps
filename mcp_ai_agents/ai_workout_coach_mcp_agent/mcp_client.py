"""Streamable HTTP MCP client for MoveKit's keyless exercise catalog."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any, AsyncIterator

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

DEFAULT_MOVEKIT_MCP_URL = "https://movekit.com/mcp/catalog"
DEFAULT_TIMEOUT_SECONDS = 30.0


def extract_tool_payload(result: Any) -> dict[str, Any]:
    """Extract structured JSON from an MCP CallToolResult."""
    structured = getattr(result, "structuredContent", None)
    if isinstance(structured, dict):
        return structured

    chunks: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text:
            chunks.append(text)
    raw_text = "\n".join(chunks).strip()
    if not raw_text:
        return {}
    try:
        parsed = json.loads(raw_text)
        return parsed if isinstance(parsed, dict) else {"data": parsed}
    except json.JSONDecodeError:
        return {"text": raw_text}


class MoveKitMCPClient:
    """Thin typed wrapper over an open MCP ClientSession."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._session.list_tools()
        tools: list[dict[str, Any]] = []
        for tool in result.tools:
            tools.append(
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "inputSchema": tool.inputSchema or {"type": "object", "properties": {}},
                }
            )
        return tools

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        clean_args = {k: v for k, v in (arguments or {}).items() if v is not None}
        result = await self._session.call_tool(
            name,
            arguments=clean_args,
            read_timeout_seconds=timedelta(seconds=DEFAULT_TIMEOUT_SECONDS),
        )
        payload = extract_tool_payload(result)
        if getattr(result, "isError", False):
            message = payload.get("text") or json.dumps(payload)
            raise RuntimeError(f"MCP tool '{name}' failed: {message}")
        return payload

    async def list_filters(self) -> dict[str, Any]:
        return await self.call_tool("list_filters")

    async def search_exercises(
        self,
        *,
        query: str | None = None,
        muscle: str | None = None,
        equipment: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        payload = await self.call_tool(
            "search_exercises",
            {
                "query": query,
                "muscle": muscle,
                "equipment": equipment,
                "limit": max(1, min(limit, 20)),
            },
        )
        return list(payload.get("exercises") or [])

    async def get_exercise(self, id_or_slug: str) -> dict[str, Any]:
        payload = await self.call_tool("get_exercise", {"idOrSlug": id_or_slug})
        return dict(payload.get("exercise") or payload)

    async def get_exercise_cues(self, id_or_slug: str) -> dict[str, Any]:
        return await self.call_tool("get_exercise_cues", {"idOrSlug": id_or_slug})

    async def find_alternatives(
        self,
        id_or_slug: str,
        *,
        exclude_slugs: list[str] | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        payload = await self.call_tool(
            "find_alternatives",
            {
                "idOrSlug": id_or_slug,
                "excludeSlugs": exclude_slugs,
                "limit": max(1, min(limit, 10)),
            },
        )
        return list(payload.get("alternatives") or payload.get("exercises") or [])

    async def check_coverage(
        self, names: list[str], *, equipment: str | None = None
    ) -> dict[str, Any]:
        return await self.call_tool(
            "check_coverage",
            {"names": names[:200], "equipment": equipment},
        )


@asynccontextmanager
async def connect_movekit_mcp(
    server_url: str = DEFAULT_MOVEKIT_MCP_URL,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> AsyncIterator[MoveKitMCPClient]:
    """Open a Streamable HTTP MCP session against the MoveKit catalog endpoint."""
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_seconds),
        follow_redirects=True,
    )
    async with http_client:
        async with streamable_http_client(
            server_url, http_client=http_client
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield MoveKitMCPClient(session)
