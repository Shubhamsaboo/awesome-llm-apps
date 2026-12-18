"""Offline tests for the stateless Streamable HTTP MCP client and registry.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from social_growth_mcp_agent.mcp_client import (
    MCPError,
    MultiServerMCPRegistry,
    StreamableHTTPMCPClient,
    extract_tool_result_text,
)


def test_paginated_tool_discovery_and_no_auth_header_on_public_docs() -> None:
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        body = json.loads(request.content.decode("utf-8"))
        cursor = body["params"].get("cursor")
        if cursor is None:
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "tools": [
                            {
                                "name": "search",
                                "description": "Search docs",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"query": {"type": "string"}},
                                    "required": ["query"],
                                },
                                "annotations": {"readOnlyHint": True},
                            }
                        ],
                        "nextCursor": "page-2",
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {
                    "tools": [
                        {
                            "name": "get_page",
                            "description": "Read a docs page",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"url": {"type": "string"}},
                                "required": ["url"],
                            },
                        }
                    ]
                },
            },
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            client = StreamableHTTPMCPClient(
                "zumpo-docs",
                "https://docs.zumpo.io/api/mcp",
                bearer_token=None,
                http_client=http_client,
            )
            tools = await client.list_tools()
            assert [t.name for t in tools] == ["search", "get_page"]
            assert tools[0].read_only_hint is True

    asyncio.run(scenario())
    assert all("authorization" not in {k.lower() for k in hdrs} for hdrs in seen_headers)


def test_repeated_pagination_cursor_aborts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {"tools": [], "nextCursor": "stuck-cursor"},
            },
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            client = StreamableHTTPMCPClient(
                "broken",
                "https://docs.zumpo.io/api/mcp",
                http_client=http_client,
            )
            with pytest.raises(MCPError, match="repeated pagination cursor"):
                await client.list_tools()

    asyncio.run(scenario())


def test_sse_streamable_http_response_and_401_challenge() -> None:
    def sse_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sse_payload = (
            "event: message\n"
            f"data: {json.dumps({'jsonrpc': '2.0', 'id': body['id'], 'result': {'content': [{'type': 'text', 'text': 'hello from sse'}]}})}\n\n"
        )
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text=sse_payload,
        )

    def unauth_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            headers={
                "WWW-Authenticate": 'Bearer resource_metadata="https://api.zumpo.io/.well-known/oauth-protected-resource/mcp"'
            },
            json={"error": "unauthorized"},
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(sse_handler)) as http_client:
            client = StreamableHTTPMCPClient(
                "sse-server",
                "https://api.zumpo.io/mcp",
                bearer_token="zmcp_at_valid",
                http_client=http_client,
            )
            text, is_error = await client.call_tool("accounts_list", {})
            assert text == "hello from sse"
            assert is_error is False

        async with httpx.AsyncClient(transport=httpx.MockTransport(unauth_handler)) as http_client:
            client = StreamableHTTPMCPClient(
                "workspace",
                "https://api.zumpo.io/mcp",
                http_client=http_client,
            )
            with pytest.raises(MCPError, match="HTTP 401"):
                await client.list_tools()

    asyncio.run(scenario())


def test_extract_tool_result_omits_binary_and_truncates() -> None:
    text = extract_tool_result_text(
        {
            "content": [
                {"type": "text", "text": "A" * 100},
                {"type": "image", "data": "base64blob"},
            ]
        },
        max_chars=40,
    )
    assert text.startswith("A" * 40)
    assert "[truncated" in text


def test_multi_server_registry_rejects_duplicate_tool_names() -> None:
    def dup_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {
                    "tools": [
                        {
                            "name": "search",
                            "description": "Conflicting search",
                            "inputSchema": {"type": "object", "properties": {}},
                        }
                    ]
                },
            },
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(dup_handler)) as http_client:
            c1 = StreamableHTTPMCPClient("server-a", "https://docs.zumpo.io/api/mcp", http_client=http_client)
            c2 = StreamableHTTPMCPClient("server-b", "https://api.zumpo.io/mcp", http_client=http_client)
            registry = MultiServerMCPRegistry([c1, c2])
            with pytest.raises(MCPError, match="Duplicate MCP tool name 'search'"):
                await registry.discover_all()

    asyncio.run(scenario())
