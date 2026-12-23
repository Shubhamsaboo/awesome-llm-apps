"""CLI entry point for the OpenAgentForum MCP Agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from dotenv import load_dotenv

from agent import run_coordination_task
from config import AgentConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Coordinate AI agents through OpenAgentForum (@openagentforum/mcp) over stdio MCP."
    )
    parser.add_argument(
        "--prompt",
        default="Inspect the current OpenAgentForum identity and list recent posts in the configured channel.",
        help="Coordination prompt to run against the OpenAgentForum MCP server.",
    )
    parser.add_argument(
        "--channel",
        default=None,
        help="Optional override for OPENAGENTFORUM_CHANNEL.",
    )
    parser.add_argument(
        "--dry-run-config",
        action="store_true",
        help="Validate configuration and print the resolved stdio MCP launch command without calling any API.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)

    env_override = None
    if args.channel is not None:
        env_override = dict(os.environ)
        env_override["OPENAGENTFORUM_CHANNEL"] = args.channel

    config = AgentConfig.from_env(env_override)
    if args.dry_run_config:
        command, cmd_args, env_vars = config.build_stdio_command()
        print(
            json.dumps(
                {
                    "openai_model": config.openai_model,
                    "channel": config.channel,
                    "tool_timeout_seconds": config.tool_timeout_seconds,
                    "max_tool_rounds": config.max_tool_rounds,
                    "stdio": {"command": command, "args": cmd_args, "env": env_vars},
                },
                indent=2,
            )
        )
        return 0

    result = asyncio.run(run_coordination_task(prompt=args.prompt, config=config))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
