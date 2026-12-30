"""MicroVM Swarm Sandbox MCP Agent.

Connects a bounded OpenAI function-calling loop (or zero-signup CLI) to a
hosted Streamable HTTP MCP server (`https://chronovm.com/mcp` by default)
using only the Python standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

DEFAULT_MCP_URL = "https://chronovm.com/mcp"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"
MAX_TOOL_RESULT_CHARS = 8000


def validate_endpoint_url(url: str) -> str:
    """Require HTTPS except for explicit localhost development endpoints."""
    parsed = urllib.parse.urlparse(url.strip())
    is_local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme != "https" and not (parsed.scheme == "http" and is_local):
        raise ValueError(f"Endpoint URL must use https:// (got {url!r})")
    if not parsed.netloc:
        raise ValueError(f"Endpoint URL missing host: {url!r}")
    return url.strip()


def bound_text(text: str, limit: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Truncate oversized tool payloads so a single result cannot blow context."""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[truncated {len(text) - limit} chars]"


TransportFn = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


def default_http_post(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout_secs: float,
) -> dict[str, Any]:
    """Send a JSON POST request without following cross-origin auth redirects."""
    validate_endpoint_url(url)
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_secs) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc
    return parse_json_or_sse(raw)


def parse_json_or_sse(raw: str) -> dict[str, Any]:
    """Parse plain JSON or Streamable HTTP SSE (`data: {...}`) responses."""
    stripped = raw.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        parsed: Any = json.loads(stripped)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object response")
        return parsed
    for line in stripped.splitlines():
        if line.startswith("data:"):
            chunk = line[5:].strip()
            if chunk and chunk.startswith("{"):
                parsed = json.loads(chunk)
                if isinstance(parsed, dict):
                    return parsed
    raise ValueError(f"Unparseable MCP response: {stripped[:200]!r}")


@dataclass(frozen=True)
class MCPTool:
    """Normalized MCP tool descriptor."""

    name: str
    description: str
    input_schema: dict[str, Any]

    def to_openai_tool(self) -> dict[str, Any]:
        """Convert to OpenAI Chat Completions function tool format."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.input_schema or {"type": "object", "properties": {}},
            },
        }


class StreamableHTTPMCPClient:
    """Minimal JSON-RPC 2.0 Streamable HTTP MCP client."""

    def __init__(
        self,
        mcp_url: str = DEFAULT_MCP_URL,
        api_key: str | None = None,
        timeout_secs: float = 20.0,
        transport: TransportFn = default_http_post,
    ) -> None:
        self.mcp_url = validate_endpoint_url(mcp_url)
        self.api_key = (api_key or "").strip() or None
        self.timeout_secs = timeout_secs
        self._transport = transport
        self._req_id = 0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "chronovm-swarm-mcp-agent/0.1.0",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._req_id += 1
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params,
        }
        resp = self._transport(self.mcp_url, self._headers(), payload, self.timeout_secs)
        if "error" in resp and resp["error"] is not None:
            raise RuntimeError(f"MCP error in {method}: {resp['error']}")
        result = resp.get("result")
        return result if isinstance(result, dict) else {}

    def list_tools(self) -> list[MCPTool]:
        """Discover all available tools from the remote MCP endpoint."""
        res = self._rpc("tools/list", {})
        raw_tools = res.get("tools", [])
        tools: list[MCPTool] = []
        if isinstance(raw_tools, list):
            for entry in raw_tools:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    continue
                schema = entry.get("inputSchema")
                tools.append(
                    MCPTool(
                        name=entry["name"],
                        description=str(entry.get("description") or ""),
                        input_schema=schema if isinstance(schema, dict) else {"type": "object", "properties": {}},
                    )
                )
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Invoke a remote MCP tool and return bounded text content."""
        res = self._rpc("tools/call", {"name": name, "arguments": arguments})
        content = res.get("content", [])
        parts: list[str] = []
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
        text = "\n".join(parts) if parts else json.dumps(res)
        return bound_text(text)


def run_agent_task(
    task: str,
    mcp_client: StreamableHTTPMCPClient,
    openai_api_key: str,
    openai_base_url: str = DEFAULT_OPENAI_BASE_URL,
    model: str = DEFAULT_OPENAI_MODEL,
    max_tool_calls: int = 6,
    transport: TransportFn = default_http_post,
) -> dict[str, Any]:
    """Run a bounded OpenAI tool-calling loop over discovered MCP tools."""
    if max_tool_calls < 1 or max_tool_calls > 20:
        raise ValueError("max_tool_calls must be between 1 and 20")
    tools = mcp_client.list_tools()
    tool_map = {t.name: t for t in tools}
    openai_tools = [t.to_openai_tool() for t in tools]
    endpoint = validate_endpoint_url(openai_base_url.rstrip("/") + "/chat/completions")
    headers = {
        "Authorization": f"Bearer {openai_api_key}",
        "Content-Type": "application/json",
    }
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "You are a concise systems engineer with access to remote ChronoVM MCP tools. "
                "Prefer read-only playground tools when no API key is configured. Cite exact measured outputs."
            ),
        },
        {"role": "user", "content": task},
    ]
    tool_calls_made = 0
    trace: list[dict[str, Any]] = []

    for _ in range(max_tool_calls + 1):
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "tools": openai_tools,
            "tool_choice": "auto" if tool_calls_made < max_tool_calls else "none",
        }
        resp = transport(endpoint, headers, payload, 45.0)
        choices = resp.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RuntimeError(f"Unexpected chat completions response: {resp}")
        msg = choices[0].get("message", {})
        if not isinstance(msg, dict):
            raise RuntimeError("Missing assistant message in response")
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            return {
                "answer": str(msg.get("content") or ""),
                "tool_calls_made": tool_calls_made,
                "trace": trace,
            }
        for call in calls:
            if tool_calls_made >= max_tool_calls:
                break
            fn = call.get("function", {})
            tool_name = str(fn.get("name") or "")
            raw_args = fn.get("arguments") or "{}"
            args: dict[str, Any] = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            if tool_name not in tool_map:
                result_text = json.dumps({"ok": False, "error": f"Unknown tool: {tool_name}"})
            else:
                result_text = mcp_client.call_tool(tool_name, args)
            tool_calls_made += 1
            trace.append({"tool": tool_name, "arguments": args, "result_preview": result_text[:240]})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": str(call.get("id") or f"call_{tool_calls_made}"),
                    "content": result_text,
                }
            )

    return {
        "answer": "Reached tool-call budget before final assistant summary.",
        "tool_calls_made": tool_calls_made,
        "trace": trace,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Connect an OpenAI agent or CLI to the ChronoVM Streamable HTTP MCP server."
    )
    parser.add_argument("--mcp-url", default=os.environ.get("CHRONOVM_MCP_URL", DEFAULT_MCP_URL))
    parser.add_argument("--list-tools", action="store_true", help="List available remote MCP tools (no API keys needed).")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run a zero-signup read-only Tier 0 Wasm sandbox demo call against the remote MCP server.",
    )
    parser.add_argument("--task", type=str, default="", help="Prompt to solve using OpenAI function calling + MCP tools.")
    parser.add_argument("--max-tool-calls", type=int, default=int(os.environ.get("MAX_TOOL_CALLS", "6")))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = StreamableHTTPMCPClient(
        mcp_url=args.mcp_url,
        api_key=os.environ.get("CHRONOVM_API_KEY"),
    )
    if args.list_tools:
        for tool in client.list_tools():
            print(f"- {tool.name}: {tool.description}")
        return 0
    if args.demo:
        out = client.call_tool("playground_wasm_erp", {"price_cents": 2500, "qty": 4})
        print(out)
        return 0
    if args.task:
        openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
        if not openai_key:
            print("Error: OPENAI_API_KEY is required for --task (use --list-tools or --demo without keys).", file=sys.stderr)
            return 2
        result = run_agent_task(
            task=args.task,
            mcp_client=client,
            openai_api_key=openai_key,
            openai_base_url=os.environ.get("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL),
            model=os.environ.get("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
            max_tool_calls=args.max_tool_calls,
        )
        print(json.dumps(result, indent=2))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
