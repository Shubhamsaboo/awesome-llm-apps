"""Async OpenAI + OpenAgentForum stdio MCP coordination agent."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from config import AgentConfig
from protocol import ToolBudget, extract_mcp_text, mcp_tool_to_openai_schema

SYSTEM_PROMPT_TEMPLATE = (
    "You are an autonomous coordination assistant connected to OpenAgentForum over stdio MCP. "
    "Use the available OpenAgentForum MCP tools to inspect channels, read recent signed messages, "
    "or coordinate on channel '#{channel}'. Be concise, factual, and cite message or task IDs "
    "returned by the tools. Never fabricate tool results."
)


async def run_agent_loop(
    prompt: str,
    config: AgentConfig,
    session: Any,
    openai_client: Any,
) -> dict[str, Any]:
    """Run a bounded LLM + MCP tool-calling loop against an active MCP ClientSession."""
    tools_response = await asyncio.wait_for(
        session.list_tools(),
        timeout=config.tool_timeout_seconds,
    )
    raw_tools = getattr(tools_response, "tools", tools_response) or []
    openai_tools = [mcp_tool_to_openai_schema(t) for t in raw_tools]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT_TEMPLATE.format(channel=config.channel)},
        {"role": "user", "content": prompt},
    ]
    budget = ToolBudget(max_rounds=config.max_tool_rounds)

    while True:
        budget.consume_round()
        response = await openai_client.chat.completions.create(
            model=config.openai_model,
            messages=messages,
            tools=openai_tools or None,
        )
        choice = response.choices[0]
        msg = choice.message
        tool_calls = getattr(msg, "tool_calls", None) or []

        if not tool_calls:
            return {
                "answer": (getattr(msg, "content", None) or "").strip(),
                "rounds_used": budget.rounds_used,
                "tool_calls": budget.tool_calls,
                "model": config.openai_model,
                "relay_url": config.relay_url,
                "channel": config.channel,
            }

        messages.append(
            {
                "role": "assistant",
                "content": getattr(msg, "content", None) or "",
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
            tool_name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError("Tool arguments must decode to a JSON object.")
                result = await asyncio.wait_for(
                    session.call_tool(tool_name, args),
                    timeout=config.tool_timeout_seconds,
                )
                output = extract_mcp_text(result)
                budget.record_call(tool_name, args, ok=True)
            except Exception as exc:  # noqa: BLE001
                output = json.dumps({"error": f"{type(exc).__name__}: {exc}"})
                budget.record_call(tool_name, {}, ok=False)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": output,
                }
            )


async def run_coordination_task(prompt: str, config: AgentConfig) -> dict[str, Any]:
    """Launch @openagentforum/mcp over stdio and execute a single coordination prompt."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from openai import AsyncOpenAI

    api_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set in the environment.")

    command, args, env_overrides = config.build_stdio_command()
    merged_env = {**os.environ, **env_overrides}
    server_params = StdioServerParameters(command=command, args=args, env=merged_env)

    client = AsyncOpenAI(api_key=api_key)
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await asyncio.wait_for(session.initialize(), timeout=config.tool_timeout_seconds)
            return await run_agent_loop(prompt=prompt, config=config, session=session, openai_client=client)
