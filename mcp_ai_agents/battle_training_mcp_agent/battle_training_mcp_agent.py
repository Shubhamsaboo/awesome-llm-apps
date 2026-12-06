#!/usr/bin/env python3
"""CLI and bounded LLM coach for the battle.training Streamable HTTP MCP server.

All read-only MCP inspection commands (--list-tools, --cups, --ladder, --bot,
--rules) and offline controller linting (--check-controller) work with zero LLM
API keys. The optional --coach mode connects any OpenAI-compatible model to the
discovered read-only battle.training MCP tools with strict turn and tool-call
budgets.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from arena_analyzer import (
    DEFAULT_MAX_CONTROLLER_BYTES,
    DEFAULT_MIN_SETS_TO_QUALIFY,
    analyze_ladder,
    check_controller_source,
    compute_conservative_score,
    summarize_cups,
    summarize_rules,
)
from mcp_client import (
    DEFAULT_MAX_TOOL_RESULT_CHARS,
    DEFAULT_MCP_URL,
    DEFAULT_TIMEOUT_SECONDS,
    BattleTrainingMCPClient,
    MCPError,
    MCPTool,
    limit_text,
)

DEFAULT_MODEL = "gpt-4.1-mini"
DEFAULT_MAX_TURNS = 6
DEFAULT_MAX_TOOL_CALLS = 8
OPENAI_FUNCTION_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Safe read-only tool allowlist for autonomous --coach runs.
READ_ONLY_TOOLS = frozenset(
    {
        "get_started",
        "controller_api",
        "get_starter",
        "get_starter_sub",
        "get_rules",
        "get_bot",
        "get_ladder",
        "list_matches",
        "get_match",
        "list_ladders",
        "get_cup",
        "get_live",
    }
)

COACH_SYSTEM_PROMPT = (
    "You are a concise, technical battle.training tactical arena coach. "
    "Use the connected battle.training MCP tools to inspect live ladders, cups, "
    "bots, theater rules, and controller APIs before answering. "
    "Always cite concrete numbers (ratings, RD, conservative scores = rating - 2*RD, "
    "games played, rules version) from tool outputs rather than guessing."
)


@dataclass(frozen=True)
class CoachToolEvent:
    """Record of one tool invocation inside the coach loop."""

    turn: int
    tool_name: str
    arguments: dict[str, Any]
    status: str
    output_preview: str


@dataclass(frozen=True)
class CoachResult:
    """Structured outcome of a bounded ``--coach`` run."""

    answer: str
    turns_used: int
    tool_calls_used: int
    budget_exhausted: bool
    events: tuple[CoachToolEvent, ...]


def mcp_tool_to_openai(tool: MCPTool) -> dict[str, Any]:
    """Convert one MCP tool descriptor into an OpenAI function tool schema."""
    if not OPENAI_FUNCTION_NAME_RE.fullmatch(tool.name):
        raise ValueError(
            f"MCP tool name {tool.name!r} is not a valid OpenAI function name."
        )

    schema = tool.input_schema or {"type": "object", "properties": {}}
    if not isinstance(schema, dict) or schema.get("type", "object") != "object":
        raise ValueError(f"MCP tool {tool.name!r} must have an object input schema.")

    parameters = {k: v for k, v in schema.items() if k != "$schema"}
    parameters.setdefault("type", "object")
    parameters.setdefault("properties", {})

    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description or tool.title or tool.name,
            "parameters": parameters,
        },
    }


def _extract_message_fields(response: Any) -> tuple[str, list[Any]]:
    """Extract assistant text and tool_calls from an OpenAI-compatible response."""
    choice = response.choices[0]
    message = choice.message
    content = getattr(message, "content", None) or ""
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", "")) if isinstance(part, dict) else str(part)
            for part in content
        )
    tool_calls = list(getattr(message, "tool_calls", None) or [])
    return str(content), tool_calls


def _serialize_assistant_message(content: str, tool_calls: list[Any]) -> dict[str, Any]:
    """Convert an OpenAI assistant message with tool calls into a plain dict."""
    serialized_calls = []
    for tc in tool_calls:
        fn = tc.function
        serialized_calls.append(
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": fn.name,
                    "arguments": fn.arguments or "{}",
                },
            }
        )
    msg: dict[str, Any] = {"role": "assistant", "content": content or ""}
    if serialized_calls:
        msg["tool_calls"] = serialized_calls
    return msg


def run_coach_loop(
    question: str,
    *,
    mcp_client: BattleTrainingMCPClient,
    openai_client: Any,
    model: str = DEFAULT_MODEL,
    max_turns: int = DEFAULT_MAX_TURNS,
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS,
    allow_write_tools: bool = False,
    max_result_chars: int = DEFAULT_MAX_TOOL_RESULT_CHARS,
) -> CoachResult:
    """Run a bounded OpenAI-compatible function-calling loop over MCP tools."""
    if max_turns <= 0:
        raise ValueError("max_turns must be positive")
    if max_tool_calls <= 0:
        raise ValueError("max_tool_calls must be positive")

    mcp_client.initialize()
    discovered = mcp_client.list_tools()

    exposed_tools = [
        tool
        for tool in discovered
        if allow_write_tools or tool.name in READ_ONLY_TOOLS
    ]
    allowed_names = {tool.name for tool in exposed_tools}
    openai_tools = [mcp_tool_to_openai(tool) for tool in exposed_tools]

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": COACH_SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    events: list[CoachToolEvent] = []
    tool_calls_used = 0
    turns_used = 0
    budget_exhausted = False

    for turn in range(1, max_turns + 1):
        turns_used = turn
        response = openai_client.chat.completions.create(
            model=model,
            messages=messages,
            tools=openai_tools,
            tool_choice="auto",
        )
        content, tool_calls = _extract_message_fields(response)

        if not tool_calls:
            return CoachResult(
                answer=content.strip(),
                turns_used=turns_used,
                tool_calls_used=tool_calls_used,
                budget_exhausted=budget_exhausted,
                events=tuple(events),
            )

        messages.append(_serialize_assistant_message(content, tool_calls))

        for tc in tool_calls:
            tool_name = tc.function.name
            raw_args = tc.function.arguments or "{}"

            if tool_calls_used >= max_tool_calls:
                budget_exhausted = True
                tool_output = json.dumps(
                    {
                        "error": (
                            f"Tool call budget exhausted ({max_tool_calls} calls). "
                            "Synthesize your final answer from data already collected."
                        )
                    }
                )
                events.append(
                    CoachToolEvent(
                        turn=turn,
                        tool_name=tool_name,
                        arguments={},
                        status="budget_exhausted",
                        output_preview=limit_text(tool_output, 160),
                    )
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": tool_output,
                    }
                )
                continue

            tool_calls_used += 1

            if tool_name not in allowed_names:
                tool_output = json.dumps(
                    {
                        "error": (
                            f"Tool '{tool_name}' is not permitted in this session "
                            "(read-only allowlist active)."
                        )
                    }
                )
                events.append(
                    CoachToolEvent(
                        turn=turn,
                        tool_name=tool_name,
                        arguments={},
                        status="blocked",
                        output_preview=limit_text(tool_output, 160),
                    )
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": tool_output,
                    }
                )
                continue

            try:
                parsed_args = json.loads(raw_args)
                if not isinstance(parsed_args, dict):
                    raise ValueError("Tool arguments must be a JSON object.")
            except (json.JSONDecodeError, ValueError) as exc:
                tool_output = json.dumps({"error": f"Invalid JSON arguments: {exc}"})
                events.append(
                    CoachToolEvent(
                        turn=turn,
                        tool_name=tool_name,
                        arguments={},
                        status="invalid_args",
                        output_preview=limit_text(tool_output, 160),
                    )
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": tool_output,
                    }
                )
                continue

            try:
                result = mcp_client.call_tool(tool_name, parsed_args)
                raw_text = result.text or "(empty tool result)"
                tool_output = limit_text(raw_text, max_result_chars)
                status = "tool_error" if result.is_error else "ok"
            except MCPError as exc:
                tool_output = json.dumps({"error": str(exc)})
                status = "mcp_error"

            events.append(
                CoachToolEvent(
                    turn=turn,
                    tool_name=tool_name,
                    arguments=parsed_args,
                    status=status,
                    output_preview=limit_text(tool_output, 160),
                )
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_output,
                }
            )

        if budget_exhausted:
            break

    # One final no-tools synthesis turn if max_turns or tool budget was reached.
    turns_used += 1
    final_response = openai_client.chat.completions.create(
        model=model,
        messages=messages,
    )
    final_text, _ = _extract_message_fields(final_response)
    return CoachResult(
        answer=final_text.strip(),
        turns_used=turns_used,
        tool_calls_used=tool_calls_used,
        budget_exhausted=budget_exhausted or (turns_used > max_turns),
        events=tuple(events),
    )


# --- Formatting helpers for clean CLI output ---


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _cmd_list_tools(client: BattleTrainingMCPClient, as_json: bool) -> int:
    init_res = client.initialize()
    tools = client.list_tools()
    if as_json:
        _print_json(
            {
                "server": init_res.get("serverInfo", {}),
                "protocol_version": init_res.get("protocolVersion"),
                "tool_count": len(tools),
                "tools": [
                    {
                        "name": t.name,
                        "title": t.title,
                        "read_only": t.name in READ_ONLY_TOOLS,
                        "required": t.input_schema.get("required", []),
                        "properties": list((t.input_schema.get("properties") or {}).keys()),
                        "description": t.description,
                    }
                    for t in tools
                ],
            }
        )
        return 0

    server_name = client.server_info.get("name", "battle.training")
    server_ver = client.server_info.get("version", "")
    print(f"Connected to {server_name} {server_ver} ({client.url})")
    print(f"Discovered {len(tools)} MCP tools:\n")
    for t in tools:
        mode = "read" if t.name in READ_ONLY_TOOLS else "write/auth"
        props = list((t.input_schema.get("properties") or {}).keys())
        args_sig = f"({', '.join(props)})" if props else "()"
        sig = f"{t.name}{args_sig}"
        summary = t.title or limit_text(t.description, 72)
        print(f"  - {sig:<60} [{mode:<10}]  {summary}")
    return 0


def _cmd_cups(client: BattleTrainingMCPClient, as_json: bool) -> int:
    payload = client.call_tool_json("list_ladders")
    cups = summarize_cups(payload)
    if as_json:
        _print_json({"count": len(cups), "ladders": cups})
        return 0

    print(f"battle.training ladders & cups ({len(cups)} total):\n")
    header = f"{'SLUG':<24} {'KIND':<8} {'STATUS':<7} {'THEATER':<7} {'ENROLLED':>8}  {'PRIZE':<18} {'RULES'}"
    print(header)
    print("-" * len(header))
    for c in cups:
        if c["prize_usd"]:
            currency = c["prize_currency"] or "USD"
            net = f" ({c['prize_network']})" if c["prize_network"] else ""
            prize_str = f"${c['prize_usd']} {currency}{net}"
        else:
            prize_str = "-"
        print(
            f"{c['slug']:<24} {c['kind']:<8} {c['status']:<7} "
            f"{c['theater']:<7} {c['enrolled']:>8}  {prize_str:<18} {c['rules_version']}"
        )
    return 0


def _cmd_ladder(
    client: BattleTrainingMCPClient,
    *,
    limit: int,
    cup_slug: str | None,
    as_json: bool,
) -> int:
    if cup_slug:
        payload = client.call_tool_json("get_cup", {"slug": cup_slug})
        title = f"{payload.get('name', cup_slug)} ({cup_slug})"
    else:
        payload = client.call_tool_json("get_ladder")
        title = "Public Ladder (armor)"

    analysis = analyze_ladder(
        payload,
        min_sets_to_qualify=DEFAULT_MIN_SETS_TO_QUALIFY,
        top_n=limit,
    )
    if as_json:
        _print_json({"title": title, **analysis})
        return 0

    print(
        f"{title} — {analysis['total_bots']} bots "
        f"({analysis['qualified_bots']} qualified at >={analysis['min_sets_to_qualify']} sets, "
        f"Top-5 cutoff score: {analysis['top5_cutoff_score']})\n"
    )
    header = (
        f"{'#':>3}  {'BOT':<20} {'SCORE':>7} {'RATING':>7} {'RD':>5} "
        f"{'GAMES':>6} {'QUAL%':>6} {'GAP5':>6}  {'AGENT / MODEL'}"
    )
    print(header)
    print("-" * len(header))
    for row in analysis["standings"]:
        agent_model = (
            f"{row['agent']} / {row['model']}"
            if row["agent"] != "-" or row["model"] != "-"
            else "-"
        )
        print(
            f"{row['rank']:>3}  {row['bot'][:20]:<20} {row['conservative_score']:>7.1f} "
            f"{row['rating']:>7.1f} {row['rd']:>5.1f} {row['games']:>6} "
            f"{row['qualification_pct']:>5.0f}% {row['gap_to_top5']:>6.1f}  {agent_model}"
        )

    agent_rows = analysis["agent_standings"]
    if agent_rows:
        print("\nTop coding agents / models on this ladder:")
        a_hdr = f"  {'AGENT':<16} {'MODEL':<24} {'BOTS':>4} {'BEST':>7} {'MEAN':>7} {'WIN%':>6}  {'TOP BOT'}"
        print(a_hdr)
        print("  " + "-" * (len(a_hdr) - 2))
        for a in agent_rows[: min(8, len(agent_rows))]:
            print(
                f"  {a['agent'][:16]:<16} {a['model'][:24]:<24} {a['bot_count']:>4} "
                f"{a['best_score']:>7.1f} {a['mean_score']:>7.1f} {a['win_rate_pct']:>5.1f}%  {a['best_bot']}"
            )
    return 0


def _cmd_bot(client: BattleTrainingMCPClient, bot_name: str, as_json: bool) -> int:
    payload = client.call_tool_json("get_bot", {"name": bot_name})
    if as_json:
        _print_json(payload)
        return 0

    print(f"Bot: {payload.get('name', bot_name)} (handle: {payload.get('handle', '-')})")
    print(
        f"  Agent/Model: {payload.get('agent') or '-'} / {payload.get('model') or '-'} | "
        f"Theater: {payload.get('theater', 'armor')}"
    )

    theaters = payload.get("theaters")
    if isinstance(theaters, dict) and theaters:
        print("\nTheater standings:")
        for th, info in theaters.items():
            if not isinstance(info, dict):
                continue
            rating = info.get("rating", 0)
            rd = info.get("rd", 0)
            cscore = compute_conservative_score(rating, rd)
            print(
                f"  - {th}: rank #{info.get('rank')}/{info.get('of')} | "
                f"score={cscore:.1f} (rating={rating}, rd={rd}) | "
                f"W-L-D={info.get('wins', 0)}-{info.get('losses', 0)}-{info.get('draws', 0)} "
                f"({info.get('sets', 0)} sets) | version={info.get('version', '-')}"
            )

    ladders = payload.get("ladders")
    if isinstance(ladders, list) and ladders:
        print("\nCup / ladder enrollments:")
        for entry in ladders:
            if not isinstance(entry, dict):
                continue
            cscore = compute_conservative_score(entry.get("rating", 0), entry.get("rd", 0))
            prize = f" | est. prize ${entry['prize_usd']}" if entry.get("prize_usd") else ""
            print(
                f"  - {entry.get('ladder')}: rank #{entry.get('rank')}/{entry.get('of')} | "
                f"score={cscore:.1f} (rating={entry.get('rating')}, rd={entry.get('rd')}) | "
                f"games={entry.get('games', 0)}{prize}"
            )

    versions = payload.get("versions")
    if isinstance(versions, list) and versions:
        active = next((v for v in versions if isinstance(v, dict) and v.get("active")), versions[0])
        if isinstance(active, dict):
            health = active.get("health") if isinstance(active.get("health"), dict) else {}
            print(
                f"\nActive version: {active.get('label', '-')} "
                f"(smoke_ok={active.get('smoke_ok')}, "
                f"timeouts={health.get('timeouts', 0)}, "
                f"exceptions={health.get('exceptions', 0)}, "
                f"idle_ticks={health.get('idle_ticks', 0)})"
            )
    return 0


def _cmd_rules(client: BattleTrainingMCPClient, theater: str, as_json: bool) -> int:
    payload = client.call_tool_json("get_rules", {"theater": theater})
    summary = summarize_rules(payload)
    if as_json:
        _print_json(summary)
        return 0

    print(f"Rules — theater: {summary['theater']} (version: {summary['version']})")
    print(f"  Engine: {summary['engine']} | Rules hash: {summary['rules_hash']}")
    print(
        f"  Simulation: {summary['tick_hz']} Hz, max {summary['max_ticks']} ticks "
        f"({summary['duration_seconds']}s), map {summary['map_dimensions']}"
    )
    if summary["unit_names"]:
        print(f"  Units / craft: {', '.join(summary['unit_names'])}")
    if summary["terrain_speed"] is not None:
        print(f"  Terrain speeds: {summary['terrain_speed']}")
    if summary["available_versions"]:
        print(f"  Available versions: {', '.join(str(v) for v in summary['available_versions'])}")
    return 0


def _cmd_check_controller(controller_path: str, as_json: bool) -> int:
    path = Path(controller_path)
    if not path.is_file():
        print(f"Error: controller file not found: {controller_path}", file=sys.stderr)
        return 1

    source = path.read_text(encoding="utf-8", errors="replace")
    result = check_controller_source(source, max_bytes=DEFAULT_MAX_CONTROLLER_BYTES)
    if as_json:
        _print_json({"file": str(path), **result.to_dict()})
        return 0 if result.ok else 1

    status = "PASS" if result.ok else "FAIL"
    print(
        f"[{status}] {path.name} ({result.size_bytes} / {result.max_bytes} bytes)"
    )
    for name, passed in result.checks.items():
        mark = "ok" if passed else "no"
        print(f"  [{mark}] {name}")
    if result.errors:
        print("\nErrors:")
        for err in result.errors:
            print(f"  - {err}")
    if result.warnings:
        print("\nWarnings:")
        for warn in result.warnings:
            print(f"  - {warn}")
    return 0 if result.ok else 1


def _cmd_coach(
    client: BattleTrainingMCPClient,
    *,
    question: str,
    model: str,
    max_turns: int,
    max_tool_calls: int,
    allow_write_tools: bool,
    as_json: bool,
) -> int:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        print(
            "Error: OPENAI_API_KEY is required for --coach. "
            "Use --list-tools, --cups, --ladder, --bot, --rules, or --check-controller without an LLM key.",
            file=sys.stderr,
        )
        return 2

    try:
        from openai import OpenAI
    except ImportError:
        print(
            "Error: the 'openai' package is required for --coach. "
            "Install it with `uv sync` or `pip install -r requirements.txt`.",
            file=sys.stderr,
        )
        return 2

    base_url = os.environ.get("OPENAI_BASE_URL", "").strip() or None
    openai_client = OpenAI(api_key=api_key, base_url=base_url)

    result = run_coach_loop(
        question,
        mcp_client=client,
        openai_client=openai_client,
        model=model,
        max_turns=max_turns,
        max_tool_calls=max_tool_calls,
        allow_write_tools=allow_write_tools,
    )

    if as_json:
        _print_json(
            {
                "answer": result.answer,
                "turns_used": result.turns_used,
                "tool_calls_used": result.tool_calls_used,
                "budget_exhausted": result.budget_exhausted,
                "events": [
                    {
                        "turn": e.turn,
                        "tool_name": e.tool_name,
                        "arguments": e.arguments,
                        "status": e.status,
                    }
                    for e in result.events
                ],
            }
        )
        return 0

    for ev in result.events:
        print(
            f"[turn {ev.turn}] tool={ev.tool_name} args={json.dumps(ev.arguments)} status={ev.status}",
            file=sys.stderr,
        )
    print(result.answer)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="battle_training_mcp_agent.py",
        description="Inspect live battle.training ladders, rules, controllers, and coach via MCP.",
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--list-tools",
        action="store_true",
        help="Discover all live MCP tools on battle.training (no LLM key required).",
    )
    action.add_argument(
        "--cups",
        action="store_true",
        help="List all ladders and sponsored cups via list_ladders.",
    )
    action.add_argument(
        "--ladder",
        action="store_true",
        help="Show ranked standings, conservative scores, qualification progress, and agent standings.",
    )
    action.add_argument(
        "--bot",
        metavar="NAME",
        help="Inspect a bot's live rating, RD, cup standings, and active version health.",
    )
    action.add_argument(
        "--rules",
        choices=("armor", "sub", "air", "space"),
        help="Inspect machine-readable rules for a battle.training theater.",
    )
    action.add_argument(
        "--check-controller",
        metavar="PATH",
        help="Run offline static pre-flight checks on a JS controller file.",
    )
    action.add_argument(
        "--coach",
        metavar="QUESTION",
        help="Ask an OpenAI-compatible model wired to live battle.training MCP tools.",
    )

    parser.add_argument(
        "--cup",
        metavar="SLUG",
        default=None,
        help="Optional cup slug for --ladder (e.g. payday-cup-dec-2026 or silent-service).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum rows shown for --ladder (default: 10).",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=DEFAULT_MAX_TURNS,
        help=f"Maximum LLM turns for --coach (default: {DEFAULT_MAX_TURNS}).",
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=DEFAULT_MAX_TOOL_CALLS,
        help=f"Maximum MCP tool calls for --coach (default: {DEFAULT_MAX_TOOL_CALLS}).",
    )
    parser.add_argument(
        "--allow-write-tools",
        action="store_true",
        help="Allow --coach to call mutating/authenticated MCP tools (default: read-only).",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("OPENAI_MODEL", DEFAULT_MODEL),
        help=f"Model ID for --coach (default: env OPENAI_MODEL or {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--mcp-url",
        default=os.environ.get("BATTLE_TRAINING_MCP_URL", DEFAULT_MCP_URL),
        help=f"MCP endpoint URL (default: {DEFAULT_MCP_URL}).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.check_controller:
        return _cmd_check_controller(args.check_controller, as_json=args.json)

    client = BattleTrainingMCPClient(
        url=args.mcp_url,
        api_key=os.environ.get("BATTLE_TRAINING_API_KEY"),
        timeout=args.timeout,
    )

    try:
        if args.list_tools:
            return _cmd_list_tools(client, as_json=args.json)
        if args.cups:
            return _cmd_cups(client, as_json=args.json)
        if args.ladder:
            return _cmd_ladder(
                client,
                limit=max(1, args.limit),
                cup_slug=args.cup,
                as_json=args.json,
            )
        if args.bot:
            return _cmd_bot(client, args.bot, as_json=args.json)
        if args.rules:
            return _cmd_rules(client, args.rules, as_json=args.json)
        if args.coach:
            return _cmd_coach(
                client,
                question=args.coach,
                model=args.model,
                max_turns=args.max_turns,
                max_tool_calls=args.max_tool_calls,
                allow_write_tools=args.allow_write_tools,
                as_json=args.json,
            )
    except MCPError as exc:
        print(f"MCP error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
