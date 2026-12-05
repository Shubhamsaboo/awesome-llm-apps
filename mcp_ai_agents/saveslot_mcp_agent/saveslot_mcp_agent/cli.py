"""CLI entry point for the SaveSlot Shared Memory MCP Agent."""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Sequence

from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.stdio import stdio_client
from openai import AsyncOpenAI

from saveslot_mcp_agent.agent import (
    build_stdio_server_params,
    list_server_tools,
    run_agent_turn,
    run_single_prompt,
)
from saveslot_mcp_agent.config import AgentConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="saveslot-mcp-agent",
        description=(
            "Query and update a shared local SaveSlot database over MCP "
            "using any OpenAI-compatible LLM."
        ),
    )
    parser.add_argument(
        "-p",
        "--prompt",
        help="Run a single prompt and exit. Omit to start an interactive session.",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Hide and block all SaveSlot write/schema tools.",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Connect to `saveslot mcp`, print discovered tools, and exit.",
    )
    parser.add_argument(
        "--show-traces",
        action="store_true",
        help="Print MCP tool calls executed during each turn.",
    )
    return parser


async def _run_repl(config: AgentConfig, *, show_traces: bool) -> None:
    server_params = build_stdio_server_params(config)
    llm_client = AsyncOpenAI(
        api_key=config.openai_api_key,
        base_url=config.openai_base_url,
    )
    history: list[dict[str, str]] = []

    print("Connected to SaveSlot MCP. Type 'exit' or 'quit' to stop.")
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            while True:
                try:
                    user_input = input("\nyou> ").strip()
                except (EOFError, KeyboardInterrupt):
                    print()
                    return
                if not user_input:
                    continue
                if user_input.lower() in {"exit", "quit"}:
                    return

                result = await run_agent_turn(
                    user_input,
                    llm_client=llm_client,
                    mcp_session=session,
                    config=config,
                    history=history,
                )
                if show_traces and result.traces:
                    for trace in result.traces:
                        status = "BLOCKED" if trace.blocked else "OK"
                        print(f"  [tool:{status}] {trace.tool_name}({trace.arguments})")
                print(f"\nagent> {result.answer}")

                history.append({"role": "user", "content": user_input})
                history.append({"role": "assistant", "content": result.answer})


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)

    try:
        config = AgentConfig.from_env(
            read_only=args.read_only,
            require_api_key=not args.list_tools,
        )
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    try:
        if args.list_tools:
            tools = asyncio.run(list_server_tools(config))
            for name, description in tools:
                first_line = description.splitlines()[0] if description else ""
                print(f"- {name}: {first_line}")
            return 0

        if args.prompt:
            result = asyncio.run(run_single_prompt(args.prompt, config))
            if args.show_traces and result.traces:
                for trace in result.traces:
                    status = "BLOCKED" if trace.blocked else "OK"
                    print(f"[tool:{status}] {trace.tool_name}({trace.arguments})", file=sys.stderr)
            print(result.answer)
            return 0

        asyncio.run(_run_repl(config, show_traces=args.show_traces))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Runtime error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
