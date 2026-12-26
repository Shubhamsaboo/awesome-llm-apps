"""B2B Lead & Technical Intelligence MCP Agent.

Connects an OpenAI function-calling loop directly to a remote Streamable HTTP
MCP server (defaulting to ``io.github.chenzhiwei951/ai-agent-data-tools`` via
Apify MCP) without requiring an external agent framework.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from openai import AsyncOpenAI


DEFAULT_MCP_SERVER_URL = (
    "https://mcp.apify.com/?tools="
    "chenzhiwei951/company-lead-tech-enricher,"
    "chenzhiwei951/hn-jobs-leads-intelligence-scraper,"
    "chenzhiwei951/github-dev-leads-finder,"
    "chenzhiwei951/sitemap-rss-changelog-monitor,"
    "chenzhiwei951/open-source-package-intel"
)
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_MAX_TOOL_CALLS = 6
MAX_TOOL_RESULT_CHARS = 12_000
MAX_DISCOVERY_PAGES = 50
OPENAI_FUNC_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

SYSTEM_PROMPT = (
    "You are a precise B2B & technical research analyst. Use the connected MCP "
    "tools to gather live, verifiable facts before answering. Never invent "
    "emails, download counts, or URLs. Present findings in a concise Markdown "
    "report with structured tables and source URLs."
)

PRESET_TEMPLATES: dict[str, str] = {
    "enrich-domain": (
        "Enrich the following company domain(s): {target}. "
        "Return a Markdown table with detected tech stack, public contact pages, "
        "social links, and one tailored B2B outreach angle per company."
    ),
    "hn-hiring": (
        "Scan recent Hacker News Who is Hiring leads matching: {target}. "
        "Summarize the top matching remote/contract roles with company name, "
        "stack, compensation (if listed), and contact link."
    ),
    "github-devs": (
        "Find active GitHub builders and maintainers related to: {target}. "
        "Output a structured table of username, top repository, language, and "
        "public contact/profile links."
    ),
    "changelog-diff": (
        "Inspect the sitemap, RSS feed, or changelog for: {target}. "
        "List the most recent updates with dates, URLs, and key product takeaways."
    ),
    "oss-benchmark": (
        "Benchmark open-source adoption for package(s): {target}. "
        "Compare recent downloads, latest version, license, and repository links."
    ),
}


def validate_server_url(url: str) -> str:
    """Allow HTTPS endpoints, or HTTP strictly on loopback for local testing."""
    parsed = urlparse(url.strip())
    if parsed.scheme == "https" and parsed.netloc:
        return url.strip()
    if parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
        return url.strip()
    raise ValueError(
        f"Unsupported MCP server URL {url!r}: use https:// (or http://localhost for local dev)."
    )


def build_auth_headers(token: str | None) -> dict[str, str]:
    """Construct optional Bearer authentication headers without logging secrets."""
    cleaned = (token or "").strip()
    if not cleaned:
        return {}
    return {"Authorization": f"Bearer {cleaned}"}


def build_prompt(prompt: str | None, preset: str | None, target: str | None) -> str:
    """Resolve either an explicit prompt or a named research preset."""
    if preset:
        if preset not in PRESET_TEMPLATES:
            raise ValueError(
                f"Unknown preset {preset!r}. Choose from: {', '.join(sorted(PRESET_TEMPLATES))}."
            )
        resolved_target = (target or prompt or "").strip()
        if not resolved_target:
            raise ValueError(f"--preset {preset!r} requires --target or a positional query.")
        return PRESET_TEMPLATES[preset].format(target=resolved_target)
    if prompt and prompt.strip():
        return prompt.strip()
    raise ValueError("Provide a research prompt or specify --preset with --target.")


def limit_text(text: str, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Bound tool output length before passing it back to the LLM."""
    if len(text) <= max_chars:
        return text
    omitted = len(text) - max_chars
    return f"{text[:max_chars]}\n[truncated {omitted} characters]"


def sanitize_tool_name(raw_name: str, used: set[str]) -> str:
    """Map an MCP tool name to a valid, unique OpenAI function name (<= 64 chars)."""
    candidate = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_name).strip("_") or "mcp_tool"
    candidate = candidate[:64]
    if candidate not in used and OPENAI_FUNC_NAME_RE.fullmatch(candidate):
        used.add(candidate)
        return candidate
    idx = 2
    while True:
        suffix = f"_{idx}"
        trimmed = f"{candidate[: 64 - len(suffix)]}{suffix}"
        if trimmed not in used:
            used.add(trimmed)
            return trimmed
        idx += 1


def convert_mcp_tools(
    mcp_tools: list[Any],
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Convert MCP tool definitions to OpenAI tools + safe-name -> raw-name map."""
    openai_tools: list[dict[str, Any]] = []
    name_map: dict[str, str] = {}
    used_names: set[str] = set()

    for tool in mcp_tools:
        raw_name = getattr(tool, "name", "")
        if not raw_name:
            continue
        input_schema = getattr(tool, "inputSchema", None) or {"type": "object", "properties": {}}
        if not isinstance(input_schema, dict) or input_schema.get("type", "object") != "object":
            continue
        params = dict(input_schema)
        params.setdefault("type", "object")
        params.setdefault("properties", {})

        safe_name = sanitize_tool_name(raw_name, used_names)
        name_map[safe_name] = raw_name
        openai_tools.append(
            {
                "type": "function",
                "function": {
                    "name": safe_name,
                    "description": (getattr(tool, "description", "") or "")[:1024],
                    "parameters": params,
                },
            }
        )
    return openai_tools, name_map


def extract_tool_result_text(result: Any, max_chars: int = MAX_TOOL_RESULT_CHARS) -> str:
    """Extract compact, model-safe text from an MCP CallToolResult."""
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return limit_text(json.dumps(structured, ensure_ascii=False, default=str), max_chars)

    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        block_type = getattr(block, "type", block.__class__.__name__)
        text = getattr(block, "text", None)
        if block_type == "text" and isinstance(text, str):
            parts.append(text)
        else:
            parts.append(f"[{block_type} content omitted]")
    return limit_text("\n\n".join(parts) or "(empty tool result)", max_chars)


async def list_all_mcp_tools(session: ClientSession) -> list[Any]:
    """Paginate through all tools exposed by an MCP server with loop protection."""
    tools: list[Any] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    for _ in range(MAX_DISCOVERY_PAGES):
        page = await (session.list_tools(cursor=cursor) if cursor else session.list_tools())
        tools.extend(getattr(page, "tools", []) or [])
        cursor = getattr(page, "nextCursor", None)
        if not cursor:
            return tools
        if cursor in seen_cursors:
            raise ValueError("MCP tool pagination repeated a cursor.")
        seen_cursors.add(cursor)
    raise ValueError(f"MCP tool pagination exceeded {MAX_DISCOVERY_PAGES} pages.")


async def run_agent_loop(
    session: ClientSession,
    openai_client: AsyncOpenAI,
    prompt: str,
    model: str = DEFAULT_MODEL,
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
) -> dict[str, Any]:
    """Run a bounded OpenAI function-calling loop backed by a live MCP session."""
    mcp_tools = await list_all_mcp_tools(session)
    openai_tools, name_map = convert_mcp_tools(mcp_tools)
    if not openai_tools:
        raise RuntimeError("No compatible object-schema tools were discovered on the MCP server.")

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]
    trace: list[dict[str, Any]] = []
    calls_used = 0

    while True:
        budget_left = max_tool_calls - calls_used
        kwargs: dict[str, Any] = {"model": model, "messages": messages}
        if budget_left > 0:
            kwargs["tools"] = openai_tools
            kwargs["tool_choice"] = "auto"

        response = await openai_client.chat.completions.create(**kwargs)
        assistant_msg = response.choices[0].message
        tool_calls = list(getattr(assistant_msg, "tool_calls", None) or [])

        if not tool_calls:
            return {
                "answer": assistant_msg.content or "",
                "tools_discovered": len(openai_tools),
                "tool_calls_used": calls_used,
                "trace": trace,
            }

        messages.append(
            {
                "role": "assistant",
                "content": assistant_msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            safe_name = tc.function.name
            calls_used += 1
            if calls_used > max_tool_calls:
                content = f"Skipped: tool-call budget ({max_tool_calls}) exhausted."
                trace.append({"tool": safe_name, "status": "budget_exceeded"})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})
                continue

            raw_name = name_map.get(safe_name)
            if not raw_name:
                content = f"Error: unknown tool {safe_name!r}."
                trace.append({"tool": safe_name, "status": "unknown_tool"})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})
                continue

            try:
                args = json.loads(tc.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError("Tool arguments must decode to a JSON object.")
            except Exception as exc:
                content = f"Error: invalid JSON arguments ({exc})."
                trace.append({"tool": raw_name, "status": "invalid_args"})
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})
                continue

            try:
                mcp_result = await session.call_tool(raw_name, arguments=args)
                content = extract_tool_result_text(mcp_result)
                status = "error" if getattr(mcp_result, "isError", False) else "ok"
            except Exception as exc:
                content = f"MCP call error for {raw_name}: {exc}"
                status = "exception"

            trace.append({"tool": raw_name, "args": args, "status": status})
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": content})


async def execute_cli(args: argparse.Namespace) -> int:
    server_url = validate_server_url(args.server_url)
    token = os.getenv(args.token_env) or os.getenv("MCP_AUTH_TOKEN") or os.getenv("APIFY_TOKEN")
    headers = build_auth_headers(token)

    async with httpx.AsyncClient(
        headers=headers, timeout=httpx.Timeout(120.0), follow_redirects=True
    ) as http_client:
        async with streamable_http_client(server_url, http_client=http_client) as transport:
            read, write = transport[0], transport[1]
            async with ClientSession(read, write) as session:
                await session.initialize()

                if args.list_tools:
                    tools = await list_all_mcp_tools(session)
                    print(f"Discovered {len(tools)} MCP tool(s) at {server_url}:")
                    for tool in tools:
                        desc = (getattr(tool, "description", "") or "").splitlines()[0:1]
                        summary = desc[0][:100] if desc else ""
                        print(f"  - {tool.name}: {summary}")
                    return 0

                api_key = os.getenv("OPENAI_API_KEY")
                if not api_key:
                    raise RuntimeError(
                        "OPENAI_API_KEY is required (or pass --list-tools to inspect MCP tools)."
                    )

                prompt = build_prompt(args.prompt, args.preset, args.target)
                client = AsyncOpenAI(api_key=api_key)
                result = await run_agent_loop(
                    session=session,
                    openai_client=client,
                    prompt=prompt,
                    model=args.model,
                    max_tool_calls=args.max_tool_calls,
                )

                output_text = (
                    json.dumps(result, ensure_ascii=False, indent=2)
                    if args.json
                    else result["answer"]
                )
                print(output_text)

                if args.output:
                    out_path = Path(args.output)
                    out_path.write_text(output_text, encoding="utf-8")
                    print(f"\nSaved report to {out_path}", file=sys.stderr)
                return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a B2B lead & technical research agent over a remote Streamable HTTP MCP server."
    )
    parser.add_argument("prompt", nargs="?", default=None, help="Free-form research prompt.")
    parser.add_argument(
        "--preset",
        choices=sorted(PRESET_TEMPLATES.keys()),
        help="Optional built-in research workflow preset.",
    )
    parser.add_argument("--target", help="Target domain, keyword, URL, or package list for --preset.")
    parser.add_argument(
        "--server-url",
        default=os.getenv("MCP_SERVER_URL", DEFAULT_MCP_SERVER_URL),
        help="Remote Streamable HTTP MCP server URL.",
    )
    parser.add_argument(
        "--token-env",
        default="APIFY_TOKEN",
        help="Environment variable name holding an optional Bearer token.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", DEFAULT_MODEL),
        help="OpenAI chat model name.",
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=DEFAULT_MAX_TOOL_CALLS,
        help="Maximum MCP tool calls allowed per run.",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Discover and print live MCP tools without calling OpenAI.",
    )
    parser.add_argument("--json", action="store_true", help="Output structured JSON including trace.")
    parser.add_argument("--output", help="Optional file path to save the final report.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.max_tool_calls < 1:
        print("Error: --max-tool-calls must be >= 1", file=sys.stderr)
        return 2
    try:
        return asyncio.run(execute_cli(args))
    except Exception as exc:
        print(f"Agent failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
