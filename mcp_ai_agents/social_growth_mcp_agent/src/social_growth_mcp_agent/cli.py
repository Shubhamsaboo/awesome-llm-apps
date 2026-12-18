"""CLI entry point for inspecting MCP tools, bootstrapping OAuth 2.1, and running tasks.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import argparse
import asyncio
import json
import secrets
import sys
from typing import Sequence

from dotenv import load_dotenv

from .agent import SocialGrowthMCPAgent
from .config import AgentConfig, ConfigurationError
from .mcp_client import MCPError
from .oauth import OAuthError, ZumpoOAuthClient, generate_pkce_pair
from .safety import SafetyViolationError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="social-growth-mcp-agent",
        description=(
            "Social & Paid Ads Growth MCP Agent with OAuth 2.1 PKCE and "
            "Draft-and-Confirm write safety."
        ),
    )
    parser.add_argument(
        "task",
        nargs="?",
        help="Growth or campaign task to run (omit when using --list-tools or --oauth-setup).",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Discover and print live MCP tools without requiring OPENAI_API_KEY.",
    )
    parser.add_argument(
        "--oauth-setup",
        action="store_true",
        help="Discover OAuth 2.1 metadata, register a public PKCE client, and print the authorize URL.",
    )
    parser.add_argument(
        "--redirect-uri",
        default="http://127.0.0.1:8765/callback",
        help="Loopback or HTTPS redirect URI for --oauth-setup.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override OPENAI_MODEL for this run.",
    )
    parser.add_argument(
        "--max-tool-calls",
        type=int,
        default=None,
        help="Override MAX_TOOL_CALLS budget for this run.",
    )
    return parser


async def _run_list_tools(config: AgentConfig) -> int:
    agent = SocialGrowthMCPAgent(config)
    tools = await agent.discover_tools()
    mode = "Docs + Workspace (OAuth 2.1)" if config.workspace_enabled else "Docs-only (public)"
    print(f"Connected mode: {mode}")
    print(f"Discovered {len(tools)} MCP tools:")
    for item in tools:
        suffix = " [human-approval-only]" if item["autonomously_blocked"] else ""
        print(f"  - [{item['server']}] {item['name']}{suffix}: {item['description']}")
    return 0


async def _run_oauth_setup(config: AgentConfig, redirect_uri: str) -> int:
    oauth = ZumpoOAuthClient(config.workspace_mcp_url, timeout=config.http_timeout_seconds)
    metadata = await oauth.discover()
    registration = await oauth.register_public_client(metadata, redirect_uri=redirect_uri)
    pkce = generate_pkce_pair()
    state = secrets.token_urlsafe(24)
    authorize_url = oauth.build_authorization_url(
        metadata,
        client_id=registration.client_id,
        redirect_uri=redirect_uri,
        pkce=pkce,
        state=state,
    )
    print(
        json.dumps(
            {
                "resource": metadata.resource,
                "client_id": registration.client_id,
                "redirect_uri": redirect_uri,
                "state": state,
                "code_verifier": pkce.code_verifier,
                "authorize_url": authorize_url,
                "next_step": (
                    "Open authorize_url in your browser, approve the consent screen, "
                    "then exchange the returned `code` using POST /oauth/token with "
                    "client_id, redirect_uri, code_verifier, and resource."
                ),
            },
            indent=2,
        )
    )
    return 0


async def _run_task(config: AgentConfig, task: str) -> int:
    agent = SocialGrowthMCPAgent(config)
    result = await agent.run(task)

    print(f"[model] {result.model} | tool_calls={result.tool_calls_used}/{config.max_tool_calls}")
    for entry in result.trace:
        status = "BLOCKED" if entry.blocked_by_safety else ("ERROR" if entry.is_error else "OK")
        print(f"  [{status}] {entry.server_name}.{entry.tool_name}({json.dumps(entry.arguments)})")
    print("\n--- Assistant Response ---")
    print(result.answer)

    if result.new_drafts:
        print("\n--- Pending Write Drafts (Human Approval Required) ---")
        for draft in result.new_drafts:
            print(f"Draft ID   : {draft.confirmation_id}")
            print(f"Operation  : {draft.operation}")
            print(f"Expires At : {draft.expires_at or 'unknown'}")
            if draft.review_url:
                print(f"Review URL : {draft.review_url}")
            print(f"Preview    : {json.dumps(draft.preview, indent=2)}")

            if not sys.stdin.isatty():
                print("Non-interactive terminal detected; draft left unexecuted.")
                continue

            browser_ok = False
            if draft.requires_browser_review:
                ans = input("Have you approved this draft in your browser at the Review URL? [y/N]: ")
                browser_ok = ans.strip().lower() == "y"
                if not browser_ok:
                    print("Skipped: browser approval is required before confirm_action.")
                    continue

            confirm = input(f"Execute confirm_action for {draft.confirmation_id}? [y/N]: ")
            if confirm.strip().lower() != "y":
                print("Skipped.")
                continue

            outcome, is_error = await agent.execute_confirmed_draft(
                draft.confirmation_id, browser_approved=browser_ok
            )
            label = "ERROR" if is_error else "EXECUTED"
            print(f"[{label}] {outcome}")

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = AgentConfig.from_env()
        if args.model is not None or args.max_tool_calls is not None:
            config = AgentConfig(
                openai_api_key=config.openai_api_key,
                openai_model=args.model or config.openai_model,
                openai_base_url=config.openai_base_url,
                docs_mcp_url=config.docs_mcp_url,
                workspace_mcp_url=config.workspace_mcp_url,
                workspace_access_token=config.workspace_access_token,
                max_tool_calls=args.max_tool_calls or config.max_tool_calls,
                http_timeout_seconds=config.http_timeout_seconds,
            )

        if args.list_tools:
            return asyncio.run(_run_list_tools(config))
        if args.oauth_setup:
            return asyncio.run(_run_oauth_setup(config, args.redirect_uri))
        if not args.task:
            parser.error("Provide a task, or pass --list-tools / --oauth-setup.")
        return asyncio.run(_run_task(config, args.task))
    except (ConfigurationError, MCPError, OAuthError, SafetyViolationError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
