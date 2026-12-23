"""CLI entry point for the Zero-Chromium Web Research MCP Agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional for --list-tools/--check-health

    def load_dotenv() -> bool:
        return False

from agent import OpenAICompatibleClient, run_research
from config import AgentConfig
from mcp_stdio import DitingMcpClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Zero-Chromium web research agent powered by a local Rust + V8 MCP server (`diting mcp`)."
        )
    )
    parser.add_argument("query", nargs="?", help="Research question or URL analysis prompt.")
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Connect to `diting mcp`, print discovered tools, and exit (no LLM key required).",
    )
    parser.add_argument(
        "--check-health",
        action="store_true",
        help="Call `diting_health` over MCP stdio and print engine diagnostics (no LLM key required).",
    )
    parser.add_argument("--diting-bin", default=None, help="Path or command name for `diting`.")
    parser.add_argument("--model", default=None, help="Model ID (overrides OPENAI_MODEL).")
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=None,
        help="Maximum MCP tool calls per run (1-25, default 6).",
    )
    parser.add_argument(
        "--allow-tools",
        default=None,
        help="Comma-separated MCP tool allowlist (defaults to read-only research tools).",
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output.")
    return parser


async def _run_async(args: argparse.Namespace) -> int:
    load_dotenv()
    config = AgentConfig.from_env(
        diting_bin=args.diting_bin,
        model=args.model,
        max_tool_calls=args.max_tool_calls,
        allow_tools=args.allow_tools,
    )

    async with DitingMcpClient(
        config.diting_bin,
        timeout_seconds=config.tool_timeout_seconds,
        max_output_chars=config.max_tool_output_chars,
    ) as mcp_client:
        if args.list_tools:
            tools = await mcp_client.list_tools()
            if args.json:
                print(
                    json.dumps(
                        {
                            "server": mcp_client.server_info,
                            "allowed_by_default": list(config.allowed_tools),
                            "tools": [
                                {"name": t.name, "description": t.description} for t in tools
                            ],
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                )
            else:
                name = mcp_client.server_info.get("name", "diting")
                version = mcp_client.server_info.get("version", "unknown")
                print(f"Connected to {name} {version} ({len(tools)} MCP tools):")
                for tool in tools:
                    tag = " [enabled]" if tool.name in config.allowed_tools else ""
                    print(f"  - {tool.name}{tag}: {tool.description}")
            return 0

        if args.check_health:
            res = await mcp_client.call_tool("diting_health", {})
            print(res.text)
            return 0 if not res.is_error else 1

        if not args.query:
            print("Provide a research query, or use --list-tools / --check-health.", file=sys.stderr)
            return 2

        if not config.api_key:
            print(
                "OPENAI_API_KEY is required for research runs. "
                "Copy .env.example to .env, or use --list-tools / --check-health without a key.",
                file=sys.stderr,
            )
            return 2

        async with OpenAICompatibleClient(
            api_key=config.api_key,
            base_url=config.base_url,
        ) as llm_client:
            report = await run_research(
                args.query,
                config=config,
                mcp_backend=mcp_client,
                llm_client=llm_client,
            )

        if args.json:
            print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        else:
            print(report.to_markdown())
        return 0


def cli_main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return asyncio.run(_run_async(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(cli_main())
