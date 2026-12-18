"""Framework-light OpenAI + Multi-Server MCP agent with Draft-and-Confirm safety.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from openai import AsyncOpenAI

from .config import AgentConfig, ConfigurationError
from .mcp_client import MCPError, MultiServerMCPRegistry, StreamableHTTPMCPClient
from .safety import DraftConfirmationGuard, PendingDraft, SafetyViolationError, redact_sensitive

SYSTEM_PROMPT = """\
You are a Social & Paid Ads Growth Agent connected to Zumpo over Model Context Protocol (MCP).

Connected capabilities:
- Documentation MCP (always available, public, read-only): `search`, `get_page`, `list_pages`.
  Use these first to verify exact platform character limits, media specs, scheduling queue rules,
  paid ads reporting schemas, and API parameters before recommending or drafting anything.
- Hosted Workspace MCP (available when OAuth 2.1 is connected): read tools (`accounts_list`,
  `profiles_list`, `posts_list`, `search_tools`, `call_tool`, etc.) and drafted write tools.

Strict operating rules:
1. Ground every platform limit, endpoint field, and account detail in MCP tool outputs.
   Never invent connected account IDs, campaign IDs, or API fields.
2. NEVER attempt to call `confirm_action` yourself. Every write tool returns a preview draft
   with a `confirmation_id` (and a `review_url` for sensitive actions such as publishing posts,
   replies, automations, workflows, or YouTube operations). Present the exact preview,
   `confirmation_id`, and `review_url` (when present) clearly so the human operator can review
   and approve it in the approval panel or CLI.
3. If the Hosted Workspace MCP is not connected yet, stay helpful in Docs-only mode: research
   live platform capabilities and draft ready-to-publish copy, media checklists, and campaign
   plans grounded in the docs.
4. Be concise, structured, and transparent about any tool error or budget limit.
"""


@dataclass(frozen=True)
class ToolTraceEntry:
    """Structured record of one tool call executed during an agent turn."""

    tool_name: str
    server_name: str
    arguments: dict[str, Any]
    result_preview: str
    is_error: bool = False
    blocked_by_safety: bool = False
    created_draft_id: str | None = None


@dataclass
class AgentRunResult:
    """Final answer, trace, and any pending drafts produced by one agent turn."""

    answer: str
    model: str
    tool_calls_used: int
    budget_exhausted: bool
    trace: list[ToolTraceEntry] = field(default_factory=list)
    new_drafts: list[PendingDraft] = field(default_factory=list)


def build_mcp_registry(
    config: AgentConfig,
    *,
    docs_http_client: Any = None,
    workspace_http_client: Any = None,
) -> MultiServerMCPRegistry:
    """Construct the Docs MCP client and optional OAuth-authenticated Workspace MCP client."""
    clients = [
        StreamableHTTPMCPClient(
            "zumpo-docs",
            config.docs_mcp_url,
            bearer_token=None,  # Public docs MCP must never receive credentials.
            timeout=config.http_timeout_seconds,
            http_client=docs_http_client,
        )
    ]
    if config.workspace_access_token:
        clients.append(
            StreamableHTTPMCPClient(
                "zumpo-workspace",
                config.workspace_mcp_url,
                bearer_token=config.workspace_access_token,
                timeout=config.http_timeout_seconds,
                http_client=workspace_http_client,
            )
        )
    return MultiServerMCPRegistry(clients)


class SocialGrowthMCPAgent:
    """Bounded OpenAI tool-calling loop over Docs MCP + optional Workspace MCP."""

    def __init__(
        self,
        config: AgentConfig,
        *,
        registry: MultiServerMCPRegistry | None = None,
        guard: DraftConfirmationGuard | None = None,
        openai_client: Any | None = None,
    ) -> None:
        self.config = config
        self.registry = registry or build_mcp_registry(config)
        self.guard = guard or DraftConfirmationGuard()
        self._openai_client = openai_client
        self._discovered = False

    def _get_openai_client(self) -> Any:
        if self._openai_client is not None:
            return self._openai_client
        if not self.config.openai_api_key:
            raise ConfigurationError(
                "OPENAI_API_KEY is required to run the agent. Set it in your environment "
                "or run `--list-tools` to inspect live MCP tools without an LLM key."
            )
        kwargs: dict[str, Any] = {"api_key": self.config.openai_api_key}
        if self.config.openai_base_url:
            kwargs["base_url"] = self.config.openai_base_url
        self._openai_client = AsyncOpenAI(**kwargs)
        return self._openai_client

    async def discover_tools(self) -> list[dict[str, Any]]:
        """Discover all MCP tools once and return summary dicts."""
        tools = await self.registry.discover_all()
        self._discovered = True
        return [
            {
                "server": tool.server_name,
                "name": tool.name,
                "description": tool.description,
                "read_only": tool.read_only_hint,
                "autonomously_blocked": self.guard.is_blocked_autonomous_tool(tool.name),
            }
            for tool in tools
        ]

    async def run(
        self,
        user_task: str,
        *,
        history: list[dict[str, str]] | None = None,
    ) -> AgentRunResult:
        """Run one bounded user task with automatic Draft-and-Confirm interception."""
        task = user_task.strip()
        if not task:
            raise ValueError("Task must not be empty.")

        if not self._discovered:
            await self.registry.discover_all()
            self._discovered = True

        client = self._get_openai_client()
        # Exclude confirm_action from the model's tool schema AND enforce in dispatch
        # so defense-in-depth holds even if a model hallucinates the call.
        openai_tools = self.registry.to_openai_tools(exclude_names={"confirm_action"})

        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        if history:
            for item in history:
                role = item.get("role")
                content = item.get("content")
                if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
                    messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": task})

        trace: list[ToolTraceEntry] = []
        new_drafts: list[PendingDraft] = []
        tool_calls_used = 0
        budget_exhausted = False
        max_calls = self.config.max_tool_calls

        while True:
            request_kwargs: dict[str, Any] = {
                "model": self.config.openai_model,
                "messages": messages,
            }
            if openai_tools and tool_calls_used < max_calls:
                request_kwargs["tools"] = openai_tools
                request_kwargs["tool_choice"] = "auto"

            completion = await client.chat.completions.create(**request_kwargs)
            assistant_msg = completion.choices[0].message
            tool_calls = getattr(assistant_msg, "tool_calls", None) or []

            if not tool_calls:
                answer = (assistant_msg.content or "").strip() or "(empty model response)"
                return AgentRunResult(
                    answer=redact_sensitive(answer),
                    model=self.config.openai_model,
                    tool_calls_used=tool_calls_used,
                    budget_exhausted=budget_exhausted,
                    trace=trace,
                    new_drafts=new_drafts,
                )

            messages.append(
                {
                    "role": "assistant",
                    "content": assistant_msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments or "{}",
                            },
                        }
                        for tc in tool_calls
                    ],
                }
            )

            for tc in tool_calls:
                tool_name = tc.function.name
                raw_args = tc.function.arguments or "{}"

                # Every requested tool call counts toward the budget, even malformed/blocked ones.
                if tool_calls_used >= max_calls:
                    budget_exhausted = True
                    skipped_msg = json.dumps(
                        {
                            "error": "tool_call_budget_exhausted",
                            "message": f"Reached MAX_TOOL_CALLS={max_calls}; tool call skipped.",
                        }
                    )
                    messages.append(
                        {"role": "tool", "tool_call_id": tc.id, "content": skipped_msg}
                    )
                    trace.append(
                        ToolTraceEntry(
                            tool_name=tool_name,
                            server_name="guard",
                            arguments={},
                            result_preview=skipped_msg,
                            is_error=True,
                        )
                    )
                    continue

                tool_calls_used += 1
                if tool_calls_used >= max_calls:
                    budget_exhausted = True

                # Layer 2 client-side safety: block autonomous confirm_action.
                if self.guard.is_blocked_autonomous_tool(tool_name):
                    refusal = json.dumps(
                        {
                            "error": "human_approval_required",
                            "message": (
                                "Autonomous confirm_action is disabled by DraftConfirmationGuard. "
                                "Present the draft preview, confirmation_id, and review_url (if any) "
                                "so the human operator can explicitly approve execution."
                            ),
                        }
                    )
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": refusal})
                    trace.append(
                        ToolTraceEntry(
                            tool_name=tool_name,
                            server_name="safety-guard",
                            arguments={},
                            result_preview=refusal,
                            is_error=True,
                            blocked_by_safety=True,
                        )
                    )
                    continue

                try:
                    parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    if not isinstance(parsed_args, dict):
                        raise ValueError("Tool arguments must be a JSON object.")
                except ValueError as exc:
                    err_text = json.dumps({"error": "invalid_arguments", "message": str(exc)})
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": err_text})
                    trace.append(
                        ToolTraceEntry(
                            tool_name=tool_name,
                            server_name="validator",
                            arguments={},
                            result_preview=err_text,
                            is_error=True,
                        )
                    )
                    continue

                try:
                    result_text, is_error, server_name = await self.registry.call_tool(
                        tool_name, parsed_args
                    )
                except MCPError as exc:
                    result_text = json.dumps({"error": "mcp_call_failed", "message": str(exc)})
                    is_error = True
                    server_name = "mcp"

                draft = None if is_error else self.guard.inspect_and_record(result_text)
                if draft is not None:
                    new_drafts.append(draft)

                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result_text})
                trace.append(
                    ToolTraceEntry(
                        tool_name=tool_name,
                        server_name=server_name,
                        arguments=parsed_args,
                        result_preview=redact_sensitive(result_text[:500]),
                        is_error=is_error,
                        created_draft_id=draft.confirmation_id if draft else None,
                    )
                )

    async def execute_confirmed_draft(
        self,
        confirmation_id: str,
        *,
        browser_approved: bool = False,
        now: datetime | None = None,
    ) -> tuple[str, bool]:
        """Execute a human-approved draft by calling `confirm_action` on the Workspace MCP."""
        if not self._discovered:
            await self.registry.discover_all()
            self._discovered = True

        draft = self.guard.validate_human_approval(
            confirmation_id, browser_approved=browser_approved, now=now
        )
        if self.registry.get_tool("confirm_action") is None:
            raise SafetyViolationError(
                "Workspace MCP server with `confirm_action` is not connected."
            )

        result_text, is_error, _server = await self.registry.call_tool(
            "confirm_action", {"confirmation_id": draft.confirmation_id}
        )
        if not is_error:
            self.guard.mark_executed(draft.confirmation_id)
        return redact_sensitive(result_text), is_error
