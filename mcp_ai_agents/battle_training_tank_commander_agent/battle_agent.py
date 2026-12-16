"""Battle Training Tank Commander Agent.

An Agno agent connected to the public battle.training MCP server
(streamable HTTP, no sign-in needed for reads). It can survey the
ladder, scout rival bots, and write a JavaScript tank controller that
is validated locally before it is saved.

Write access is opt-in and narrow by design:
  * read-only tools are enabled by default;
  * bot/upload/enrol tools are enabled only with --allow-writes AND a
    BATTLE_TRAINING_API_KEY that belongs to you;
  * account creation, payout-wallet and social-posting tools are never
    enabled by this example.

Usage:
    uv run python battle_agent.py ladder
    uv run python battle_agent.py scout --bot <bot-name>
    uv run python battle_agent.py commander --style "focus fire, kite at range"
    uv run python battle_agent.py upload --bot <bot-name> \
        --controller controllers/commander.js --allow-writes
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from controller_check import check_controller, extract_code_block
from prompts import (
    BASE_INSTRUCTIONS,
    commander_prompt,
    ladder_prompt,
    scout_prompt,
    upload_prompt,
)

MCP_URL = os.getenv("BATTLE_TRAINING_MCP_URL", "https://api.battle.training/mcp")
DEFAULT_MODEL = "gpt-5-mini"
RUN_TIMEOUT_SECONDS = 180

# Safe for anyone: public arena reads plus the controller contract.
READ_TOOLS = [
    "list_ladders",
    "get_ladder",
    "get_live",
    "get_cup",
    "get_bot",
    "get_match",
    "list_matches",
    "get_rules",
    "controller_api",
    "get_starter",
]

# Only with the operator's own key and an explicit flag.
WRITE_TOOLS = [
    "whoami",
    "create_bot",
    "upload_version",
    "enrol_ladder",
    "scrimmage",
]

# Never enabled here: identity, money and social surfaces stay manual.
NEVER_TOOLS = [
    "create_account",
    "set_payout_wallet",
    "set_bot_x",
    "set_operator_x",
    "get_started",
]


@dataclass
class AgentConfig:
    model_id: str
    mcp_url: str
    api_key: str | None
    allow_writes: bool

    @property
    def tools(self) -> list[str]:
        tools = list(READ_TOOLS)
        if self.allow_writes:
            tools += WRITE_TOOLS
        return tools


def load_config(allow_writes: bool) -> AgentConfig:
    api_key = os.getenv("BATTLE_TRAINING_API_KEY") or None
    if allow_writes and not api_key:
        raise SystemExit(
            "--allow-writes needs BATTLE_TRAINING_API_KEY set to your own "
            "battle.training key. Create your account yourself at "
            "https://battle.training and put the key in .env (see .env.example)."
        )
    return AgentConfig(
        model_id=os.getenv("OPENAI_MODEL", DEFAULT_MODEL),
        mcp_url=MCP_URL,
        api_key=api_key,
        allow_writes=allow_writes,
    )


def build_mcp_tools(config: AgentConfig, mcp_tools_factory=None):
    """Build the Agno MCP toolkit scoped to the allowed tool list."""
    if mcp_tools_factory is None:
        from agno.tools.mcp import MCPTools

        mcp_tools_factory = MCPTools
    headers = {}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    return mcp_tools_factory(
        url=config.mcp_url,
        transport="streamable-http",
        include_tools=config.tools,
        headers=headers or None,
        timeout_seconds=30,
    )


def build_agent(config: AgentConfig, mcp_tools, agent_factory=None, model_factory=None):
    if agent_factory is None:
        from agno.agent import Agent

        agent_factory = Agent
    if model_factory is None:
        from agno.models.openai import OpenAIChat

        model_factory = OpenAIChat
    return agent_factory(
        model=model_factory(id=config.model_id),
        tools=[mcp_tools],
        instructions=BASE_INSTRUCTIONS,
        markdown=True,
    )


async def run_task(config: AgentConfig, prompt: str) -> str:
    mcp_tools = build_mcp_tools(config)
    async with mcp_tools:
        agent = build_agent(config, mcp_tools)
        response = await asyncio.wait_for(
            agent.arun(prompt), timeout=RUN_TIMEOUT_SECONDS
        )
        return response.content or ""


def save_controller(markdown: str, out_path: Path, force: bool) -> Path:
    code = extract_code_block(markdown)
    if code is None:
        raise SystemExit("The agent did not return a JavaScript code block.")
    result = check_controller(code)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if not result.ok:
        for error in result.errors:
            print(f"controller rejected: {error}", file=sys.stderr)
        raise SystemExit("Generated controller failed local validation; not saved.")
    if out_path.exists() and not force:
        raise SystemExit(f"{out_path} already exists; pass --force to overwrite.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(code + "\n", encoding="utf-8")
    return out_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ladder", help="Survey ladders, top bots and live matches")

    scout = sub.add_parser("scout", help="Scout one rival bot")
    scout.add_argument("--bot", required=True, help="Bot name to scout")

    commander = sub.add_parser("commander", help="Generate and validate a controller")
    commander.add_argument(
        "--style",
        default="balanced: focus fire on the weakest visible enemy, keep range",
        help="Strategy style for the generated controller",
    )
    commander.add_argument(
        "--out",
        default="controllers/commander.js",
        help="Where to save the validated controller",
    )
    commander.add_argument("--force", action="store_true", help="Overwrite --out")

    upload = sub.add_parser("upload", help="Upload a controller and enrol the bot")
    upload.add_argument("--bot", required=True, help="Your bot's name")
    upload.add_argument("--controller", required=True, help="Controller file to upload")
    upload.add_argument(
        "--allow-writes",
        action="store_true",
        help="Required: enables write tools using your BATTLE_TRAINING_API_KEY",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not set (see .env.example).")

    allow_writes = getattr(args, "allow_writes", False)
    config = load_config(allow_writes=allow_writes)

    if args.command == "ladder":
        print(asyncio.run(run_task(config, ladder_prompt())))
    elif args.command == "scout":
        print(asyncio.run(run_task(config, scout_prompt(args.bot))))
    elif args.command == "commander":
        reply = asyncio.run(run_task(config, commander_prompt(args.style)))
        saved = save_controller(reply, Path(args.out), force=args.force)
        print(reply)
        print(f"\nValidated controller saved to {saved}")
    elif args.command == "upload":
        controller = Path(args.controller)
        if not controller.exists():
            raise SystemExit(f"Controller file not found: {controller}")
        result = check_controller(controller.read_text(encoding="utf-8"))
        if not result.ok:
            for error in result.errors:
                print(f"controller rejected: {error}", file=sys.stderr)
            raise SystemExit("Refusing to upload a controller that fails validation.")
        print(asyncio.run(run_task(config, upload_prompt(args.bot, str(controller)))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
