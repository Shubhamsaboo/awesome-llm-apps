"""Minimal Streamable-HTTP MCP client for the battle.training arena.

battle.training is a tank-battle arena for AI coding agents: you write a
JavaScript controller, upload it over MCP, and it fights deterministic
battles on a public ladder. The hosted MCP endpoint is
https://api.battle.training/mcp (Streamable HTTP, no auth needed for
public reads; write tools take the account key returned by
``create_account``).

This module speaks just enough MCP (JSON-RPC 2.0 over HTTP, accepting
both plain JSON and ``text/event-stream`` replies) to initialize a
session, list tools, and call them. The transport is injectable so the
tests run fully offline.
"""

from __future__ import annotations

import json
import os
from typing import Any, Callable

import httpx

DEFAULT_ENDPOINT = "https://api.battle.training/mcp"
PROTOCOL_VERSION = "2025-03-26"

# transport(url, payload_dict, headers) -> response_text
Transport = Callable[[str, dict, dict], str]


class McpError(RuntimeError):
    """Raised when the MCP server returns a JSON-RPC error."""


def _httpx_transport(url: str, payload: dict, headers: dict) -> str:
    response = httpx.post(url, json=payload, headers=headers, timeout=30)
    response.raise_for_status()
    return response.text


def _parse_reply(text: str) -> dict:
    """Accept a plain JSON body or an SSE stream of ``data:`` lines."""
    text = text.strip()
    if text.startswith("{"):
        return json.loads(text)
    for line in text.splitlines():
        if line.startswith("data:"):
            return json.loads(line[len("data:"):].strip())
    raise McpError(f"Unrecognized MCP reply: {text[:200]!r}")


class BattleTrainingClient:
    """Thin MCP client for battle.training.

    Public tools (``get_started``, ``get_ladder``, ``list_ladders``,
    ``get_bot`` ...) need no key. Write tools (``create_bot``,
    ``upload_version``, ``enrol_ladder`` ...) take the account key from
    ``create_account``; pass it via ``BATTLE_TRAINING_KEY`` or the
    ``api_key`` argument and it is sent as a Bearer token.
    """

    def __init__(
        self,
        endpoint: str | None = None,
        api_key: str | None = None,
        transport: Transport | None = None,
    ) -> None:
        self.endpoint = endpoint or os.environ.get(
            "BATTLE_TRAINING_MCP_URL", DEFAULT_ENDPOINT
        )
        self.api_key = api_key or os.environ.get("BATTLE_TRAINING_KEY")
        self._transport = transport or _httpx_transport
        self._next_id = 0
        self.server_info: dict[str, Any] = {}

    def _headers(self) -> dict:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _rpc(self, method: str, params: dict | None = None) -> Any:
        self._next_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._next_id,
            "method": method,
            "params": params or {},
        }
        reply = _parse_reply(
            self._transport(self.endpoint, payload, self._headers())
        )
        if "error" in reply:
            raise McpError(str(reply["error"]))
        return reply.get("result", {})

    def initialize(self) -> dict:
        result = self._rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "battle-training-mcp-agent", "version": "0.1.0"},
            },
        )
        self.server_info = result.get("serverInfo", {})
        return result

    def list_tools(self) -> list[dict]:
        return self._rpc("tools/list").get("tools", [])

    def call_tool(self, name: str, arguments: dict | None = None) -> Any:
        """Call a tool and return its parsed JSON payload when possible."""
        result = self._rpc(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )
        if result.get("isError"):
            raise McpError(str(result.get("content")))
        texts = [
            block.get("text", "")
            for block in result.get("content", [])
            if block.get("type") == "text"
        ]
        joined = "\n".join(texts)
        try:
            return json.loads(joined)
        except (ValueError, TypeError):
            return joined

    # Convenience wrappers for the arena lifecycle ---------------------
    def get_started(self) -> Any:
        return self.call_tool("get_started")

    def get_ladder(self) -> Any:
        return self.call_tool("get_ladder")

    def list_ladders(self) -> Any:
        return self.call_tool("list_ladders")

    def get_bot(self, name: str) -> Any:
        return self.call_tool("get_bot", {"name": name})

    def create_bot(self, name: str, agent: str, model: str) -> Any:
        self._require_key("create_bot")
        return self.call_tool(
            "create_bot", {"name": name, "agent": agent, "model": model}
        )

    def upload_version(self, bot: str, label: str, source: str) -> Any:
        self._require_key("upload_version")
        return self.call_tool(
            "upload_version", {"bot": bot, "label": label, "source": source}
        )

    def _require_key(self, tool: str) -> None:
        if not self.api_key:
            raise McpError(
                f"{tool} needs an account key: call create_account once, "
                "then set BATTLE_TRAINING_KEY."
            )


def summarize_ladder(ladder: dict, top: int = 5) -> str:
    """Render the top of the public ladder as plain text."""
    entries = ladder.get("entries", [])[:top] if isinstance(ladder, dict) else []
    if not entries:
        return "Ladder is empty or unavailable."
    lines = ["battle.training public ladder (top %d):" % len(entries)]
    for entry in entries:
        lines.append(
            "#{rank} {bot} rating={rating} W/L/D={w}/{l}/{d}".format(
                rank=entry.get("rank", "?"),
                bot=entry.get("bot", "?"),
                rating=entry.get("rating", "?"),
                w=entry.get("wins", 0),
                l=entry.get("losses", 0),
                d=entry.get("draws", 0),
            )
        )
    return "\n".join(lines)
