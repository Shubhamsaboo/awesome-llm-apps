"""NullClear Web3 Pre-Sign Firewall MCP Agent CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional for zero-dependency CLI & tests

    def load_dotenv() -> bool:
        return False

from firewall_policy import (
    convert_mcp_tools_to_openai,
    evaluate_firewall_report,
    format_bounded_tool_output,
    validate_address,
    validate_calldata,
    validate_chain,
)
from mcp_client import DEFAULT_MCP_URL, MCPClientError, StreamableHTTPMCPClient

SYSTEM_PROMPT = (
    "You are a conservative Web3 pre-sign transaction security analyst. "
    "Before recommending any on-chain transaction, call NullClear MCP tools to verify "
    "tokens, contracts, calldata, or simulations. Always surface NullClear's "
    "recommendedAgentAction verdict explicitly and default to blocking on missing or "
    "ambiguous results."
)

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_MAX_TOOL_CALLS = 4


def run_llm_agent(
    prompt: str,
    mcp_client: StreamableHTTPMCPClient,
    *,
    openai_client: Any,
    model: str = DEFAULT_MODEL,
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
    allowed_tools: set[str] | None = None,
) -> str:
    """Run a bounded OpenAI function-calling loop backed by NullClear MCP tools."""
    mcp_client.initialize()
    discovered = mcp_client.list_tools()
    if allowed_tools:
        discovered = [t for t in discovered if t.get("name") in allowed_tools]
    known_names = {str(t["name"]) for t in discovered}
    openai_tools = convert_mcp_tools_to_openai(discovered)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]

    calls_used = 0
    while True:
        use_tools = openai_tools if calls_used < max_tool_calls else None
        kwargs: dict[str, Any] = {"model": model, "messages": messages}
        if use_tools:
            kwargs["tools"] = use_tools
            kwargs["tool_choice"] = "auto"

        response = openai_client.chat.completions.create(**kwargs)
        msg = response.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None) or []

        if not tool_calls:
            return (msg.content or "").strip()

        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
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
            calls_used += 1
            tool_name = tc.function.name
            if calls_used > max_tool_calls:
                output = json.dumps(
                    {"error": f"Tool budget exhausted ({max_tool_calls} calls max)."}
                )
            elif tool_name not in known_names:
                output = json.dumps({"error": f"Unknown MCP tool: {tool_name}"})
            else:
                try:
                    parsed_args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(parsed_args, dict):
                        raise ValueError("Tool arguments must decode to a JSON object.")
                    raw_result = mcp_client.call_tool(tool_name, parsed_args)
                    output = format_bounded_tool_output(raw_result)
                except (ValueError, json.JSONDecodeError, MCPClientError) as exc:
                    output = json.dumps({"error": str(exc)})

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": output,
                }
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Screen EVM & Solana tokens and transactions over NullClear's remote MCP server."
    )
    parser.add_argument(
        "--server-url",
        default=os.getenv("NULLCLEAR_MCP_URL", DEFAULT_MCP_URL),
        help="Remote Streamable HTTP MCP URL (default: https://api.nullclear.dev/mcp).",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", DEFAULT_MODEL),
        help="OpenAI model ID for natural-language mode.",
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=DEFAULT_MAX_TOOL_CALLS,
        help="Maximum MCP tool calls permitted in natural-language mode.",
    )
    parser.add_argument(
        "--allow-caution",
        action="store_true",
        help="Treat CAUTION_HIGH_RISK as WARN instead of blocking.",
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--list-tools",
        action="store_true",
        help="Discover live MCP tools from NullClear (no OpenAI key required).",
    )
    mode.add_argument(
        "--scan-token",
        nargs=2,
        metavar=("CHAIN", "ADDRESS"),
        help="Deterministically scan a token across base|eth|arbitrum|optimism|polygon|bsc|solana.",
    )
    mode.add_argument(
        "--guard",
        metavar="CHAIN",
        help="Run 1-call pre-sign firewall guard (requires --to and --data).",
    )

    parser.add_argument("--to", help="Target contract address for --guard.")
    parser.add_argument("--data", help="0x-prefixed hex calldata for --guard.")
    parser.add_argument("--from-addr", dest="from_addr", help="Optional sender address for --guard.")
    parser.add_argument("--value", default="0", help="Optional wei value for --guard.")
    parser.add_argument("prompt", nargs="?", help="Natural-language security question for LLM mode.")
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    client = StreamableHTTPMCPClient(
        args.server_url,
        api_key=os.getenv("NULLCLEAR_API_KEY"),
    )

    try:
        if args.list_tools:
            client.initialize()
            tools = client.list_tools()
            for tool in tools:
                print(f"- {tool.get('name')}: {str(tool.get('description', '')).splitlines()[0]}")
            return 0

        if args.scan_token:
            chain = validate_chain(args.scan_token[0])
            address = validate_address(chain, args.scan_token[1])
            client.initialize()
            report = client.call_tool("nullclear_scan_token", {"chain": chain, "address": address})
            decision = evaluate_firewall_report(
                report if isinstance(report, dict) else None,
                allow_caution=args.allow_caution,
            )
            print(json.dumps({"decision": decision.__dict__, "report": report}, indent=2))
            return 0 if decision.verdict != "BLOCK" else 2

        if args.guard:
            if not args.to or not args.data:
                print("Error: --guard requires --to and --data.", file=sys.stderr)
                return 1
            chain = validate_chain(args.guard)
            to_addr = validate_address(chain, args.to)
            calldata = validate_calldata(args.data)
            payload: dict[str, Any] = {
                "chain": chain,
                "to": to_addr,
                "data": calldata,
                "value": args.value,
            }
            if args.from_addr:
                payload["from"] = validate_address(chain, args.from_addr)
            client.initialize()
            report = client.call_tool("nullclear_preflight_guard", payload)
            decision = evaluate_firewall_report(
                report if isinstance(report, dict) else None,
                allow_caution=args.allow_caution,
            )
            print(json.dumps({"decision": decision.__dict__, "report": report}, indent=2))
            return 0 if decision.verdict != "BLOCK" else 2

        if not args.prompt:
            print(
                "Provide --list-tools, --scan-token, --guard, or a natural-language prompt.",
                file=sys.stderr,
            )
            return 1

        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            print(
                "OPENAI_API_KEY is required for natural-language mode. "
                "Use --list-tools, --scan-token, or --guard to run zero-key checks.",
                file=sys.stderr,
            )
            return 1

        from openai import OpenAI

        answer = run_llm_agent(
            args.prompt,
            client,
            openai_client=OpenAI(api_key=api_key),
            model=args.model,
            max_tool_calls=max(1, args.max_tool_calls),
        )
        print(answer)
        return 0
    except (ValueError, MCPClientError) as exc:
        print(f"Firewall error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
