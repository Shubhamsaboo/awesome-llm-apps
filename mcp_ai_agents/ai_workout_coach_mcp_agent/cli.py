"""CLI entrypoint for the AI Workout Coach MCP Agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from dotenv import load_dotenv
from openai import AsyncOpenAI

from agent import (
    DEFAULT_MAX_TOOL_CALLS,
    DEFAULT_MODEL,
    audit_exercise_list,
    build_deterministic_plan,
    run_llm_coach,
)
from balance import SPLIT_TEMPLATES, format_plan_markdown
from mcp_client import DEFAULT_MOVEKIT_MCP_URL, connect_movekit_mcp


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "AI Workout Coach powered by MoveKit's keyless remote MCP catalog "
            "(https://movekit.com/mcp/catalog)."
        )
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Natural-language coaching request (uses OpenAI + MoveKit MCP tools).",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Connect to the MoveKit MCP server and print available tools (no API key needed).",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Build a balanced workout routine directly from MoveKit MCP tools with zero API keys.",
    )
    parser.add_argument(
        "--split",
        choices=sorted(SPLIT_TEMPLATES),
        default="push-pull-legs",
        help="Workout split template for --no-llm mode (default: push-pull-legs).",
    )
    parser.add_argument(
        "--equipment",
        default=None,
        help="Optional equipment filter, e.g. Dumbbell, Barbell, Bodyweight, Cable Machine.",
    )
    parser.add_argument(
        "--check-balance",
        default=None,
        help="Comma-separated exercise names to verify against MoveKit and audit for muscle balance.",
    )
    parser.add_argument(
        "--server-url",
        default=os.getenv("MOVEKIT_MCP_URL") or DEFAULT_MOVEKIT_MCP_URL,
        help="MoveKit MCP Streamable HTTP endpoint.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL") or DEFAULT_MODEL,
        help="OpenAI model ID for LLM coaching mode (env: OPENAI_MODEL).",
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=DEFAULT_MAX_TOOL_CALLS,
        help=f"Maximum tool calls per coaching run (default: {DEFAULT_MAX_TOOL_CALLS}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit machine-readable JSON output.",
    )
    return parser


async def _run_async(args: argparse.Namespace) -> int:
    async with connect_movekit_mcp(args.server_url) as client:
        if args.list_tools:
            tools = await client.list_tools()
            if args.as_json:
                print(json.dumps(tools, indent=2))
            else:
                print(f"Connected to {args.server_url} ({len(tools)} tools):")
                for tool in tools:
                    print(f"- {tool['name']}: {tool['description']}")
            return 0

        if args.check_balance:
            names = [n.strip() for n in args.check_balance.split(",") if n.strip()]
            if not names:
                print("Provide at least one exercise name to --check-balance.", file=sys.stderr)
                return 2
            result = await audit_exercise_list(client, names, equipment=args.equipment)
            if args.as_json:
                print(json.dumps(result, indent=2))
            else:
                print(f"Matched {len(result['matched'])}/{len(names)} exercises in MoveKit.")
                if result["unmatched"]:
                    print("Unmatched:", ", ".join(result["unmatched"]))
                bal = result["balance"]
                status = "Balanced" if bal["balanced"] else "Imbalance detected"
                print(f"Status: {status} ({bal['total_sets']} total sets)")
                for warning in bal["warnings"]:
                    print(f"  - Warning: {warning}")
                if result["recommended_additions"]:
                    print("Recommended additions from MoveKit:")
                    for rec in result["recommended_additions"]:
                        print(f"  - {rec['name']} ({', '.join(rec.get('muscles', []))}): {rec.get('preview', '')}")
            return 0

        if args.no_llm or not args.prompt:
            if not args.no_llm and not args.prompt:
                print(
                    "No prompt provided. Running keyless deterministic planner (--no-llm).",
                    file=sys.stderr,
                )
            days, report = await build_deterministic_plan(
                client, split=args.split, equipment=args.equipment
            )
            title = f"{args.split.replace('-', ' ').title()} Workout Plan"
            if args.equipment:
                title += f" ({args.equipment})"
            if args.as_json:
                print(
                    json.dumps(
                        {
                            "title": title,
                            "days": [d.to_dict() for d in days],
                            "balance": report.to_dict(),
                        },
                        indent=2,
                    )
                )
            else:
                print(format_plan_markdown(title, days, report))
            return 0

        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            print(
                "OPENAI_API_KEY is not set. Export OPENAI_API_KEY for LLM coaching mode, "
                "or pass --no-llm / --list-tools / --check-balance to use MoveKit MCP with zero API keys.",
                file=sys.stderr,
            )
            return 2

        base_url = os.getenv("OPENAI_BASE_URL") or None
        openai_client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        try:
            result = await run_llm_coach(
                client,
                args.prompt,
                openai_client=openai_client,
                model=args.model,
                max_tool_calls=max(1, args.max_tool_calls),
            )
        finally:
            await openai_client.close()

        if args.as_json:
            print(
                json.dumps(
                    {
                        "model": result.model,
                        "tool_calls": result.tool_calls_made,
                        "answer": result.answer,
                    },
                    indent=2,
                )
            )
        else:
            print(f"[model: {result.model} | tools used: {', '.join(result.tool_calls_made) or 'none'}]\n")
            print(result.answer)
        return 0


def _format_exception(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup):
        parts = [_format_exception(sub) for sub in exc.exceptions]
        return "; ".join(p for p in parts if p)
    return str(exc) or exc.__class__.__name__


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return asyncio.run(_run_async(args))
    except KeyboardInterrupt:
        return 130
    except BaseException as exc:
        print(f"Error: {_format_exception(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
