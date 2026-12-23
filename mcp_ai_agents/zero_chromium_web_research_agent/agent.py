"""Bounded tool-calling research agent backed by local `diting mcp`."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from citations import CitationLedger, SourceReceipt
from config import AgentConfig
from mcp_stdio import McpToolResult, McpToolSpec

SYSTEM_PROMPT = """\
You are a concise, evidence-driven web research assistant connected to a local zero-Chromium \
Rust + V8 web engine (Diting) via MCP stdio.

Research rules:
1. Start with `diting_search` when you need fresh URLs, or call `diting_fetch` directly when the \
user gives you a URL.
2. When calling `diting_fetch`, prefer `format: "citations"` to receive token-efficient Markdown \
with numbered references, and set `tables: true` when extracting pricing or comparison tables.
3. Ground every factual claim in tool output. Never invent URLs, benchmarks, or dates.
4. Keep your final answer structured, concise, and include inline source links.
"""


class McpBackend(Protocol):
    async def list_tools(self) -> list[McpToolSpec]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolResult: ...


class ChatCompletionsClient(Protocol):
    async def create_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Any: ...


class OpenAICompatibleClient:
    """Thin async wrapper around `openai.AsyncOpenAI` for any OpenAI-compatible API."""

    def __init__(self, *, api_key: str, base_url: str | None = None) -> None:
        from openai import AsyncOpenAI

        kwargs: dict[str, Any] = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = AsyncOpenAI(**kwargs)

    async def __aenter__(self) -> "OpenAICompatibleClient":
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self._client.__aexit__(*exc)

    async def create_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Any:
        request: dict[str, Any] = {"model": model, "messages": messages}
        if tools:
            request["tools"] = tools
            request["tool_choice"] = "auto"
        return await self._client.chat.completions.create(**request)


@dataclass(frozen=True)
class ToolTraceEntry:
    tool_name: str
    arguments: dict[str, Any]
    is_error: bool
    output_chars: int


@dataclass(frozen=True)
class ResearchReport:
    query: str
    model: str
    answer: str
    tool_calls_used: int
    sources: list[SourceReceipt] = field(default_factory=list)
    trace: list[ToolTraceEntry] = field(default_factory=list)

    def to_markdown(self) -> str:
        ledger = CitationLedger()
        for src in self.sources:
            ledger._upsert(src)
        sources_md = ledger.format_markdown()
        if not sources_md or "## Verified Sources" in self.answer:
            return self.answer
        return f"{self.answer.rstrip()}\n\n{sources_md}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "model": self.model,
            "answer": self.answer,
            "tool_calls_used": self.tool_calls_used,
            "sources": [
                {
                    "url": s.url,
                    "title": s.title,
                    "tool": s.tool,
                    "tier": s.tier,
                    "content_hash": s.content_hash,
                }
                for s in self.sources
            ],
            "trace": [
                {
                    "tool_name": t.tool_name,
                    "arguments": t.arguments,
                    "is_error": t.is_error,
                    "output_chars": t.output_chars,
                }
                for t in self.trace
            ],
        }


def filter_allowed_tools(
    discovered: list[McpToolSpec],
    allowed_names: tuple[str, ...],
) -> list[McpToolSpec]:
    """Select only explicitly allowlisted tools in deterministic order."""
    by_name = {tool.name: tool for tool in discovered}
    selected = [by_name[name] for name in allowed_names if name in by_name]
    if not selected:
        available = ", ".join(sorted(by_name)) or "(none)"
        raise RuntimeError(
            f"None of the allowed tools {allowed_names!r} were exposed by the MCP server. "
            f"Available: {available}"
        )
    return selected


def _parse_tool_arguments(raw_arguments: str | None) -> tuple[dict[str, Any] | None, str | None]:
    if not raw_arguments or not raw_arguments.strip():
        return {}, None
    try:
        parsed = json.loads(raw_arguments)
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON arguments: {exc}"
    if not isinstance(parsed, dict):
        return None, "Tool arguments must be a JSON object"
    return parsed, None


async def run_research(
    query: str,
    *,
    config: AgentConfig,
    mcp_backend: McpBackend,
    llm_client: ChatCompletionsClient,
) -> ResearchReport:
    """Execute a bounded MCP research loop with deterministic source tracking."""
    if not query.strip():
        raise ValueError("Research query must not be empty")

    discovered = await mcp_backend.list_tools()
    allowed_specs = filter_allowed_tools(discovered, config.allowed_tools)
    allowed_name_set = {spec.name for spec in allowed_specs}
    openai_tools = [spec.to_openai_tool() for spec in allowed_specs]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": query.strip()},
    ]
    ledger = CitationLedger()
    trace: list[ToolTraceEntry] = []
    tool_calls_used = 0

    while True:
        budget_remaining = config.max_tool_calls - tool_calls_used
        response = await llm_client.create_completion(
            model=config.model,
            messages=messages,
            tools=openai_tools if budget_remaining > 0 else None,
        )
        message = response.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []
        content = (getattr(message, "content", None) or "").strip()

        if not tool_calls:
            if not content:
                raise RuntimeError("Model returned an empty final response")
            return ResearchReport(
                query=query.strip(),
                model=config.model,
                answer=content,
                tool_calls_used=tool_calls_used,
                sources=ledger.sources,
                trace=trace,
            )

        if budget_remaining <= 0:
            raise RuntimeError(
                f"Model kept requesting tools after exhausting the {config.max_tool_calls}-call budget"
            )

        assistant_tool_calls = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments or "{}",
                },
            }
            for tc in tool_calls
        ]
        messages.append(
            {
                "role": "assistant",
                "content": getattr(message, "content", None),
                "tool_calls": assistant_tool_calls,
            }
        )

        for tc in tool_calls:
            tool_name = tc.function.name
            if tool_calls_used >= config.max_tool_calls:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(
                            {"error": "Tool call budget exhausted; synthesize final answer now."}
                        ),
                    }
                )
                continue

            tool_calls_used += 1
            if tool_name not in allowed_name_set:
                error_msg = json.dumps({"error": f"Tool {tool_name!r} is not in the allowlist."})
                trace.append(ToolTraceEntry(tool_name, {}, True, len(error_msg)))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": error_msg})
                continue

            parsed_args, parse_err = _parse_tool_arguments(tc.function.arguments)
            if parse_err is not None or parsed_args is None:
                error_msg = json.dumps({"error": parse_err})
                trace.append(ToolTraceEntry(tool_name, {}, True, len(error_msg)))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": error_msg})
                continue

            try:
                result = await mcp_backend.call_tool(tool_name, parsed_args)
                ledger.record_tool_result(tool_name, parsed_args, result.raw_payload)
                trace.append(
                    ToolTraceEntry(tool_name, parsed_args, result.is_error, len(result.text))
                )
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result.text})
            except Exception as exc:
                error_msg = json.dumps({"error": f"{tool_name} failed: {exc}"})
                trace.append(ToolTraceEntry(tool_name, parsed_args, True, len(error_msg)))
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": error_msg})
