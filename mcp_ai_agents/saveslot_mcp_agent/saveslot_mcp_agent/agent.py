"""Bounded async agent loop connecting OpenAI function calling to SaveSlot MCP."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import AsyncOpenAI

from saveslot_mcp_agent.config import AgentConfig
from saveslot_mcp_agent.mcp_bridge import (
    discover_saveslot_tools,
    extract_tool_result_text,
    is_write_tool,
    mcp_tool_to_openai_tool,
    parse_tool_arguments,
)

SYSTEM_PROMPT = """\
You are a structured-data assistant connected to SaveSlot over MCP.
SaveSlot stores user facts in versioned SQL tables backed by an append-only event log.

Operating rules:
- Inspect available slots and schemas with `saveslot_catalog` before guessing table or column names.
- Prefer `saveslot_query` or `saveslot_sql` for exact counts, sums, and lookups instead of estimating.
- Use `saveslot_history` or `saveslot_sources` when the user asks why a value changed or where it came from.
- When writing data with `saveslot_write`, record exact values and preserve the user's words as evidence.
- Present results clearly and concisely in Markdown.
"""


@dataclass
class ToolTrace:
    """Record of one MCP tool invocation during an agent turn."""

    tool_name: str
    arguments: dict[str, Any]
    result_preview: str
    blocked: bool = False


@dataclass
class AgentTurnResult:
    """Final response and tool traces produced for one user prompt."""

    answer: str
    traces: list[ToolTrace] = field(default_factory=list)
    rounds_used: int = 0


async def run_agent_turn(
    prompt: str,
    *,
    llm_client: Any,
    mcp_session: Any,
    config: AgentConfig,
    history: list[dict[str, Any]] | None = None,
) -> AgentTurnResult:
    """Execute one bounded tool-calling turn against an already-open MCP session."""
    mcp_tools = await discover_saveslot_tools(
        mcp_session, read_only=config.read_only
    )
    allowed_names = {tool.name for tool in mcp_tools}
    openai_tools = [mcp_tool_to_openai_tool(tool) for tool in mcp_tools]

    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": prompt})

    traces: list[ToolTrace] = []

    for round_index in range(1, config.max_tool_rounds + 1):
        create_kwargs: dict[str, Any] = {
            "model": config.openai_model,
            "messages": messages,
        }
        if openai_tools:
            create_kwargs["tools"] = openai_tools
            create_kwargs["tool_choice"] = "auto"

        completion = await asyncio.wait_for(
            llm_client.chat.completions.create(**create_kwargs),
            timeout=config.tool_timeout_seconds,
        )
        message = completion.choices[0].message
        tool_calls = getattr(message, "tool_calls", None) or []

        if not tool_calls:
            return AgentTurnResult(
                answer=(message.content or "").strip(),
                traces=traces,
                rounds_used=round_index,
            )

        messages.append(
            {
                "role": "assistant",
                "content": message.content or "",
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
            name = tc.function.name
            args, parse_error = parse_tool_arguments(tc.function.arguments)

            if parse_error is not None:
                tool_output = f"Error: {parse_error}"
                traces.append(
                    ToolTrace(
                        tool_name=name,
                        arguments={},
                        result_preview=tool_output,
                        blocked=True,
                    )
                )
            elif config.read_only and is_write_tool(name):
                tool_output = (
                    f"Blocked: {name} is a write tool and the agent is running in --read-only mode."
                )
                traces.append(
                    ToolTrace(
                        tool_name=name,
                        arguments=args or {},
                        result_preview=tool_output,
                        blocked=True,
                    )
                )
            elif name not in allowed_names:
                tool_output = f"Error: tool {name!r} is not exposed by this SaveSlot MCP session."
                traces.append(
                    ToolTrace(
                        tool_name=name,
                        arguments=args or {},
                        result_preview=tool_output,
                        blocked=True,
                    )
                )
            else:
                try:
                    raw_result = await asyncio.wait_for(
                        mcp_session.call_tool(name, args or {}),
                        timeout=config.tool_timeout_seconds,
                    )
                    tool_output = extract_tool_result_text(
                        raw_result, max_chars=config.max_result_chars
                    )
                except asyncio.TimeoutError:
                    tool_output = (
                        f"Error: SaveSlot tool {name!r} timed out after "
                        f"{config.tool_timeout_seconds}s."
                    )
                except Exception as exc:  # noqa: BLE001
                    tool_output = f"Error calling SaveSlot tool {name!r}: {exc}"

                traces.append(
                    ToolTrace(
                        tool_name=name,
                        arguments=args or {},
                        result_preview=tool_output[:240],
                    )
                )

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_output,
                }
            )

    return AgentTurnResult(
        answer=(
            f"Stopped after reaching the tool budget ({config.max_tool_rounds} rounds). "
            "Try narrowing your question or raising SAVESLOT_MAX_TOOL_ROUNDS."
        ),
        traces=traces,
        rounds_used=config.max_tool_rounds,
    )


def build_stdio_server_params(config: AgentConfig) -> StdioServerParameters:
    """Create stdio parameters for launching the local `saveslot mcp` bridge."""
    return StdioServerParameters(
        command=config.saveslot_command,
        args=["mcp"],
        env=config.build_mcp_env(),
    )


async def run_single_prompt(prompt: str, config: AgentConfig) -> AgentTurnResult:
    """Connect to `saveslot mcp` over stdio and execute a single user prompt."""
    server_params = build_stdio_server_params(config)
    llm_client = AsyncOpenAI(
        api_key=config.openai_api_key,
        base_url=config.openai_base_url,
    )
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            return await run_agent_turn(
                prompt,
                llm_client=llm_client,
                mcp_session=session,
                config=config,
            )


async def list_server_tools(config: AgentConfig) -> list[tuple[str, str]]:
    """Connect to `saveslot mcp` over stdio and return (name, description) pairs."""
    server_params = build_stdio_server_params(config)
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await discover_saveslot_tools(
                session, read_only=config.read_only
            )
            return [(t.name, (t.description or "").strip()) for t in tools]
