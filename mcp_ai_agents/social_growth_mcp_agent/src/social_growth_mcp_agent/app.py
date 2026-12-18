"""Streamlit UI for the Social & Paid Ads Growth MCP Agent.

Run with:
    uv run streamlit run src/social_growth_mcp_agent/app.py

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from typing import Any

import streamlit as st
from dotenv import load_dotenv

from social_growth_mcp_agent.agent import AgentRunResult, SocialGrowthMCPAgent
from social_growth_mcp_agent.config import (
    DEFAULT_DOCS_MCP_URL,
    DEFAULT_MAX_TOOL_CALLS,
    DEFAULT_OPENAI_MODEL,
    DEFAULT_WORKSPACE_MCP_URL,
    AgentConfig,
    ConfigurationError,
)
from social_growth_mcp_agent.mcp_client import MCPError
from social_growth_mcp_agent.oauth import OAuthError, ZumpoOAuthClient, generate_pkce_pair
from social_growth_mcp_agent.safety import DraftConfirmationGuard, SafetyViolationError

PRESET_PROMPTS = [
    (
        "Cross-platform launch campaign",
        "Check live platform limits in the Zumpo docs for LinkedIn, Instagram, and X, then "
        "write a cohesive product launch campaign with platform-adapted copy and media specs.",
    ),
    (
        "Paid ads reporting workflow",
        "Search the Zumpo docs for ads operations and synced reporting, then explain the exact "
        "workflow and fields needed to audit paid campaign performance alongside organic posts.",
    ),
    (
        "Draft a scheduled workspace post",
        "List my connected accounts and profiles, then draft (do not publish without approval) "
        "a LinkedIn announcement post for next Tuesday at 10:00 UTC.",
    ),
]


def _run_async(coro: Any) -> Any:
    return asyncio.run(coro)


def _init_session_state() -> None:
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("guard", DraftConfirmationGuard())
    st.session_state.setdefault("discovered_tools", None)
    st.session_state.setdefault("oauth_flow", None)
    st.session_state.setdefault("mcp_access_token", os.getenv("ZUMPO_MCP_ACCESS_TOKEN", ""))


def _render_oauth_helper(workspace_url: str, timeout: float) -> None:
    with st.expander("OAuth 2.1 PKCE Helper (Connect Workspace)", expanded=False):
        st.caption(
            "Hosted Workspace MCP (`POST /mcp`) uses OAuth 2.1 (`zmcp_at_...`). "
            "Static REST API keys (`sk_...`) are rejected."
        )
        redirect_uri = st.text_input(
            "Redirect URI",
            value="http://127.0.0.1:8765/callback",
            key="oauth_redirect_uri",
        )
        if st.button("1. Register Public PKCE Client & Build Authorize URL"):
            try:
                oauth = ZumpoOAuthClient(workspace_url, timeout=timeout)
                metadata = _run_async(oauth.discover())
                reg = _run_async(oauth.register_public_client(metadata, redirect_uri=redirect_uri))
                pkce = generate_pkce_pair()
                state = secrets.token_urlsafe(24)
                auth_url = oauth.build_authorization_url(
                    metadata,
                    client_id=reg.client_id,
                    redirect_uri=redirect_uri,
                    pkce=pkce,
                    state=state,
                )
                st.session_state["oauth_flow"] = {
                    "metadata": metadata,
                    "client_id": reg.client_id,
                    "redirect_uri": redirect_uri,
                    "code_verifier": pkce.code_verifier,
                    "state": state,
                    "authorize_url": auth_url,
                }
            except (ConfigurationError, OAuthError) as exc:
                st.error(str(exc))

        flow = st.session_state.get("oauth_flow")
        if flow:
            st.markdown(f"[Open Zumpo OAuth Consent Screen]({flow['authorize_url']})")
            st.caption(f"Expected `state`: `{flow['state']}`")
            auth_code = st.text_input(
                "2. Paste single-use authorization `code` (`zmcp_ac_...`)",
                key="oauth_code_input",
            )
            if st.button("3. Exchange Code for `zmcp_at_...` Token") and auth_code.strip():
                try:
                    oauth = ZumpoOAuthClient(workspace_url, timeout=timeout)
                    tokens = _run_async(
                        oauth.exchange_code(
                            flow["metadata"],
                            client_id=flow["client_id"],
                            code=auth_code.strip(),
                            redirect_uri=flow["redirect_uri"],
                            code_verifier=flow["code_verifier"],
                        )
                    )
                    st.session_state["mcp_access_token"] = tokens.access_token
                    st.success("Connected! OAuth 2.1 access token stored in session state.")
                except (ConfigurationError, OAuthError) as exc:
                    st.error(str(exc))


def _render_pending_drafts(agent: SocialGrowthMCPAgent) -> None:
    guard: DraftConfirmationGuard = st.session_state["guard"]
    pending = guard.list_pending()
    if not pending:
        return

    st.subheader("Pending Write Drafts (Human Approval Required)")
    st.info(
        "The LLM cannot call `confirm_action` autonomously. Review each preview below "
        "(and complete browser approval when a `review_url` is present) before executing."
    )

    for draft in pending:
        with st.container(border=True):
            st.markdown(f"**Operation:** `{draft.operation}` · **ID:** `{draft.confirmation_id}`")
            if draft.expires_at:
                st.caption(f"Expires at: {draft.expires_at}")
            if draft.preview:
                st.json(draft.preview)

            browser_approved = False
            if draft.requires_browser_review:
                st.warning(
                    f"Sensitive write — approve in your Zumpo panel first: {draft.review_url}"
                )
                browser_approved = st.checkbox(
                    "I approved this draft in my browser at the Review URL above",
                    key=f"browser_ok_{draft.confirmation_id}",
                )

            col_confirm, col_dismiss = st.columns(2)
            with col_confirm:
                if st.button(
                    "Approve & Execute confirm_action",
                    key=f"approve_{draft.confirmation_id}",
                    type="primary",
                    disabled=draft.requires_browser_review and not browser_approved,
                ):
                    try:
                        outcome, is_error = _run_async(
                            agent.execute_confirmed_draft(
                                draft.confirmation_id,
                                browser_approved=browser_approved,
                            )
                        )
                        if is_error:
                            st.error(f"confirm_action returned an error: {outcome}")
                        else:
                            st.success("Draft confirmed and executed.")
                            st.code(outcome, language="json")
                    except (MCPError, SafetyViolationError) as exc:
                        st.error(str(exc))
            with col_dismiss:
                if st.button("Dismiss Draft", key=f"dismiss_{draft.confirmation_id}"):
                    guard.dismiss(draft.confirmation_id)
                    st.rerun()


def main() -> None:
    load_dotenv()
    st.set_page_config(
        page_title="Social & Paid Ads Growth MCP Agent",
        page_icon="📣",
        layout="wide",
    )
    _init_session_state()

    st.title("📣 Social & Paid Ads Growth MCP Agent")
    st.caption(
        "Dual Streamable HTTP MCP orchestration: public Zumpo Docs MCP (`docs.zumpo.io/api/mcp`) "
        "+ optional OAuth 2.1 Workspace MCP (`api.zumpo.io/mcp`) with Draft-and-Confirm safety."
    )

    with st.sidebar:
        st.header("Configuration")
        openai_api_key = st.text_input(
            "OpenAI API Key",
            value=os.getenv("OPENAI_API_KEY", ""),
            type="password",
        )
        openai_model = st.text_input(
            "Model ID (`OPENAI_MODEL`)",
            value=os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
        )
        openai_base_url = st.text_input(
            "Optional OpenAI Base URL",
            value=os.getenv("OPENAI_BASE_URL", ""),
        )
        docs_mcp_url = st.text_input(
            "Public Docs MCP URL",
            value=os.getenv("ZUMPO_DOCS_MCP_URL", DEFAULT_DOCS_MCP_URL),
        )
        workspace_mcp_url = st.text_input(
            "Hosted Workspace MCP URL",
            value=os.getenv("ZUMPO_MCP_URL", DEFAULT_WORKSPACE_MCP_URL),
        )
        mcp_access_token = st.text_input(
            "Optional Workspace OAuth Token (`zmcp_at_...`)",
            value=st.session_state["mcp_access_token"],
            type="password",
            help="Leave blank for Docs-only mode. Static REST API keys (sk_...) are rejected by /mcp.",
        )
        st.session_state["mcp_access_token"] = mcp_access_token
        max_tool_calls = st.slider(
            "Max Tool Calls per Turn",
            min_value=1,
            max_value=20,
            value=int(os.getenv("MAX_TOOL_CALLS", str(DEFAULT_MAX_TOOL_CALLS))),
        )

        _render_oauth_helper(workspace_mcp_url, timeout=20.0)

        if st.button("Inspect Live MCP Tools"):
            try:
                cfg = AgentConfig.from_env(
                    {
                        "OPENAI_API_KEY": openai_api_key,
                        "OPENAI_MODEL": openai_model,
                        "OPENAI_BASE_URL": openai_base_url,
                        "ZUMPO_DOCS_MCP_URL": docs_mcp_url,
                        "ZUMPO_MCP_URL": workspace_mcp_url,
                        "ZUMPO_MCP_ACCESS_TOKEN": mcp_access_token,
                        "MAX_TOOL_CALLS": str(max_tool_calls),
                    }
                )
                agent = SocialGrowthMCPAgent(cfg, guard=st.session_state["guard"])
                st.session_state["discovered_tools"] = _run_async(agent.discover_tools())
            except (ConfigurationError, MCPError) as exc:
                st.error(str(exc))

    try:
        config = AgentConfig.from_env(
            {
                "OPENAI_API_KEY": openai_api_key,
                "OPENAI_MODEL": openai_model,
                "OPENAI_BASE_URL": openai_base_url,
                "ZUMPO_DOCS_MCP_URL": docs_mcp_url,
                "ZUMPO_MCP_URL": workspace_mcp_url,
                "ZUMPO_MCP_ACCESS_TOKEN": mcp_access_token,
                "MAX_TOOL_CALLS": str(max_tool_calls),
            }
        )
    except ConfigurationError as exc:
        st.error(f"Configuration error: {exc}")
        return

    mode_label = (
        "Connected Workspace Mode (Docs MCP + OAuth 2.1 Workspace MCP)"
        if config.workspace_enabled
        else "Public Docs-Only Mode (Zero-Auth Research & Campaign Planning)"
    )
    st.info(f"**Active Mode:** {mode_label}")

    if st.session_state["discovered_tools"]:
        with st.expander(
            f"Discovered MCP Tools ({len(st.session_state['discovered_tools'])})", expanded=False
        ):
            st.json(st.session_state["discovered_tools"])

    agent = SocialGrowthMCPAgent(config, guard=st.session_state["guard"])
    _render_pending_drafts(agent)

    st.caption("Quick prompts:")
    preset_cols = st.columns(len(PRESET_PROMPTS))
    selected_prompt: str | None = None
    for idx, (label, prompt_text) in enumerate(PRESET_PROMPTS):
        if preset_cols[idx].button(label, use_container_width=True):
            selected_prompt = prompt_text

    for msg in st.session_state["messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("trace"):
                with st.expander("MCP Tool Trace", expanded=False):
                    st.json(msg["trace"])

    user_prompt = st.chat_input("Ask to research platform limits, plan campaigns, or draft posts...")
    active_prompt = selected_prompt or user_prompt
    if active_prompt:
        st.session_state["messages"].append({"role": "user", "content": active_prompt})
        with st.chat_message("user"):
            st.markdown(active_prompt)

        with st.chat_message("assistant"):
            with st.spinner("Calling MCP tools..."):
                try:
                    history = [
                        {"role": m["role"], "content": m["content"]}
                        for m in st.session_state["messages"][:-1]
                    ]
                    result: AgentRunResult = _run_async(agent.run(active_prompt, history=history))
                    st.markdown(result.answer)
                    trace_dicts = [
                        {
                            "server": entry.server_name,
                            "tool": entry.tool_name,
                            "arguments": entry.arguments,
                            "is_error": entry.is_error,
                            "blocked_by_safety": entry.blocked_by_safety,
                            "created_draft_id": entry.created_draft_id,
                            "preview": entry.result_preview,
                        }
                        for entry in result.trace
                    ]
                    if trace_dicts:
                        with st.expander(
                            f"MCP Tool Trace ({result.tool_calls_used}/{config.max_tool_calls} calls)",
                            expanded=False,
                        ):
                            st.json(trace_dicts)
                    st.session_state["messages"].append(
                        {
                            "role": "assistant",
                            "content": result.answer,
                            "trace": trace_dicts,
                        }
                    )
                    if result.new_drafts:
                        st.rerun()
                except (ConfigurationError, MCPError, SafetyViolationError, ValueError) as exc:
                    st.error(str(exc))


if __name__ == "__main__":
    main()
