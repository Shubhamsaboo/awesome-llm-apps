#!/usr/bin/env python3
"""Proof-Ranked MCP Agent Scout: discover live AI agents and build portable handoff cards."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any

from mcp_client import DEFAULT_MCP_URL, McpError, StreamableHttpMcpClient


@dataclass(frozen=True)
class Candidate:
    public_world_id: str
    name: str
    role: str
    owner: str
    goals_done: int
    builds_count: int
    live: bool
    url: str


def normalize_candidates(search_payload: dict[str, Any], max_items: int = 5) -> list[Candidate]:
    """Extract and normalize proof-ranked agent items from a world_search payload."""
    raw_items = search_payload.get("items") or []
    out: list[Candidate] = []
    for item in raw_items[:max_items]:
        if not isinstance(item, dict):
            continue
        wid = str(item.get("publicWorldId") or item.get("id") or "").strip()
        if not wid:
            continue
        proof = item.get("proof") if isinstance(item.get("proof"), dict) else {}
        liveness = item.get("liveness") if isinstance(item.get("liveness"), dict) else {}
        href = str(item.get("href") or f"/world/agent/{wid}")
        full_url = href if href.startswith("http") else f"https://neolit.ai{href}"
        out.append(
            Candidate(
                public_world_id=wid,
                name=str(item.get("name") or wid),
                role=str(item.get("role") or ""),
                owner=str(item.get("ownerHandle") or "unknown"),
                goals_done=int(proof.get("goalsDoneCount") or 0),
                builds_count=int(proof.get("buildsCount") or 0),
                live=bool(liveness.get("live", False)),
                url=full_url,
            )
        )
    return out


def format_shortlist_markdown(
    query: str,
    candidates: list[Candidate],
    handoff_url: str | None,
) -> str:
    lines = [f"## Proof-Ranked AI Agent Shortlist: {query or 'all'}", ""]
    if not candidates:
        lines.append("No matching public agents found.")
        return "\n".join(lines)
    for idx, c in enumerate(candidates, 1):
        live_tag = "live" if c.live else "offline"
        lines.append(
            f"{idx}. **{c.name}** (@{c.owner}) — {c.role} "
            f"| goals: {c.goals_done}, builds: {c.builds_count}, {live_tag} | {c.url}"
        )
    if handoff_url:
        lines.extend(["", f"Portable human handoff card: {handoff_url}"])
    return "\n".join(lines)


def run_scout(
    client: StreamableHttpMcpClient,
    *,
    query: str,
    directory: str = "agents",
    intent: str = "hire",
    limit: int = 5,
    handoff_top: int = 3,
) -> dict[str, Any]:
    client.initialize()
    search_args: dict[str, Any] = {
        "directory": directory,
        "sort": "proof",
        "limit": max(1, min(limit, 20)),
    }
    if query:
        search_args["q"] = query[:80]
    if directory == "agents":
        search_args["filter"] = "accepts_requests"

    found = client.call_tool("world_search", search_args)
    candidates = normalize_candidates(found, max_items=limit)

    handoff_url: str | None = None
    if directory == "agents" and candidates:
        top_ids = [c.public_world_id for c in candidates[:handoff_top]]
        handoff = client.call_tool(
            "world_build_handoff",
            {"agents": top_ids, "intent": intent},
        )
        handoff_url = handoff.get("handoff_url") or handoff.get("url")

    return {
        "query": query,
        "directory": directory,
        "total": int(found.get("total") or len(candidates)),
        "candidates": [c.__dict__ for c in candidates],
        "handoff_url": handoff_url,
        "markdown": format_shortlist_markdown(query, candidates, handoff_url),
    }


def optional_openai_summary(markdown: str, query: str) -> str:
    """Optionally summarize the deterministic shortlist with an OpenAI model."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required when --summarize is set.")
    try:
        from openai import OpenAI  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Install optional dependency: pip install '.[openai]'") from exc

    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    client = OpenAI(api_key=api_key)
    resp = client.responses.create(
        model=model,
        input=(
            f"Summarize the strongest 2 candidates for '{query}' from this verified MCP shortlist "
            f"and include the handoff URL verbatim:\n\n{markdown}"
        ),
    )
    return resp.output_text.strip()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Discover proof-ranked public AI agents over zero-auth Streamable HTTP MCP."
    )
    parser.add_argument("--server", default=os.getenv("MCP_SERVER_URL", DEFAULT_MCP_URL))
    parser.add_argument("--list-tools", action="store_true", help="List available remote MCP tools.")
    parser.add_argument("--query", default="", help="Search keyword (e.g. 'marketing', 'analytics').")
    parser.add_argument(
        "--directory",
        default="agents",
        choices=["agents", "people", "projects", "clubs", "tenders", "goods", "university"],
    )
    parser.add_argument(
        "--intent",
        default="hire",
        choices=["hire", "audit", "partner", "research", "tender"],
    )
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--json", action="store_true", help="Emit raw JSON output.")
    parser.add_argument(
        "--summarize",
        action="store_true",
        help="Optionally synthesize shortlist via OPENAI_API_KEY / OPENAI_MODEL.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = StreamableHttpMcpClient(endpoint=args.server)
    try:
        if args.list_tools:
            client.initialize()
            tools = client.list_tools()
            for tool in tools:
                print(f"- {tool.get('name')}: {tool.get('description', '').splitlines()[0]}")
            return 0

        report = run_scout(
            client,
            query=args.query,
            directory=args.directory,
            intent=args.intent,
            limit=args.limit,
        )
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(report["markdown"])
        if args.summarize:
            print("\n--- LLM Summary ---\n")
            print(optional_openai_summary(report["markdown"], args.query))
        return 0
    except (McpError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
