"""Offline tests for Draft-and-Confirm safety and the bounded agent loop.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from social_growth_mcp_agent.agent import SocialGrowthMCPAgent, build_mcp_registry
from social_growth_mcp_agent.config import AgentConfig
from social_growth_mcp_agent.safety import (
    DraftConfirmationGuard,
    SafetyViolationError,
    extract_draft_from_result,
    redact_sensitive,
)


def _make_completion(content: str = "", tool_calls: list[dict[str, Any]] | None = None) -> Any:
    tc_objs = []
    for tc in tool_calls or []:
        tc_objs.append(
            SimpleNamespace(
                id=tc["id"],
                function=SimpleNamespace(
                    name=tc["name"],
                    arguments=json.dumps(tc.get("arguments", {})),
                ),
            )
        )
    message = SimpleNamespace(content=content, tool_calls=tc_objs)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeOpenAIClient:
    """Deterministic OpenAI chat.completions fake."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.recorded_requests: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs: Any) -> Any:
        self.recorded_requests.append(kwargs)
        if not self._responses:
            raise AssertionError("FakeOpenAIClient ran out of scripted responses.")
        return self._responses.pop(0)


def test_draft_extraction_and_guard_lifecycle() -> None:
    draft_json = json.dumps(
        {
            "status": "draft",
            "operation": "posts_create",
            "confirmation_id": "mcpc_abc123",
            "expires_at": "2030-01-01T12:10:00Z",
            "review_url": "https://app.zumpo.io/oauth/review?id=mcpc_abc123",
            "preview": {"method": "POST", "path": "/v1/posts", "body": {"text": "Launch day!"}},
            "next_step": "Share review_url with the user before calling confirm_action.",
        }
    )
    draft = extract_draft_from_result(draft_json)
    assert draft is not None
    assert draft.confirmation_id == "mcpc_abc123"
    assert draft.requires_browser_review is True

    guard = DraftConfirmationGuard()
    assert guard.is_blocked_autonomous_tool("confirm_action") is True
    assert guard.is_blocked_autonomous_tool("posts_create") is False
    guard.inspect_and_record(draft_json)

    before_expiry = datetime(2030, 1, 1, 12, 5, tzinfo=timezone.utc)
    after_expiry = datetime(2030, 1, 1, 12, 11, tzinfo=timezone.utc)

    # Requires browser approval when review_url is present
    with pytest.raises(SafetyViolationError, match="requires browser approval"):
        guard.validate_human_approval("mcpc_abc123", browser_approved=False, now=before_expiry)

    # Rejects expired drafts
    with pytest.raises(SafetyViolationError, match="expired"):
        guard.validate_human_approval("mcpc_abc123", browser_approved=True, now=after_expiry)

    # Succeeds once with browser approval before expiry
    validated = guard.validate_human_approval("mcpc_abc123", browser_approved=True, now=before_expiry)
    assert validated.confirmation_id == "mcpc_abc123"
    guard.mark_executed("mcpc_abc123")

    # Single-use: second attempt fails
    with pytest.raises(SafetyViolationError, match="already executed"):
        guard.validate_human_approval("mcpc_abc123", browser_approved=True, now=before_expiry)


def test_secret_redaction() -> None:
    text = "Tokens zmcp_at_secret123 and sk_live_abc987 must never appear."
    redacted = redact_sensitive(text)
    assert "zmcp_at_secret123" not in redacted
    assert "sk_live_abc987" not in redacted
    assert redacted.count("[REDACTED_CREDENTIAL]") == 2


def test_agent_blocks_autonomous_confirm_action_and_allows_human_approval() -> None:
    confirm_calls_sent_to_server = 0

    def docs_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body["method"] == "tools/list":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "tools": [
                            {
                                "name": "search",
                                "description": "Search Zumpo docs",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"query": {"type": "string"}},
                                    "required": ["query"],
                                },
                            }
                        ]
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {
                    "content": [
                        {"type": "text", "text": json.dumps({"results": [{"url": "/platforms"}]})}
                    ]
                },
            },
        )

    def workspace_handler(request: httpx.Request) -> httpx.Response:
        nonlocal confirm_calls_sent_to_server
        assert request.headers.get("authorization") == "Bearer zmcp_at_demo"
        body = json.loads(request.content.decode("utf-8"))
        if body["method"] == "tools/list":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "tools": [
                            {
                                "name": "posts_create",
                                "description": "Draft a social post",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"text": {"type": "string"}},
                                    "required": ["text"],
                                },
                            },
                            {
                                "name": "confirm_action",
                                "description": "Confirm a drafted write",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"confirmation_id": {"type": "string"}},
                                    "required": ["confirmation_id"],
                                },
                            },
                        ]
                    },
                },
            )
        tool_name = body["params"]["name"]
        if tool_name == "posts_create":
            draft_payload = {
                "status": "draft",
                "operation": "posts_create",
                "confirmation_id": "mcpc_post_001",
                "expires_at": "2035-01-01T00:00:00Z",
                "review_url": "https://app.zumpo.io/oauth/review?id=mcpc_post_001",
                "preview": {"method": "POST", "path": "/v1/posts", "body": body["params"]["arguments"]},
            }
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {"structuredContent": draft_payload},
                },
            )
        if tool_name == "confirm_action":
            confirm_calls_sent_to_server += 1
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {"structuredContent": {"id": "post_999", "status": "scheduled"}},
                },
            )
        return httpx.Response(404, json={"error": "unknown tool"})

    async def scenario() -> None:
        config = AgentConfig(
            openai_api_key="example-key",
            openai_model="gpt-5.4-mini",
            workspace_access_token="zmcp_at_demo",
            max_tool_calls=6,
        )
        fake_llm = FakeOpenAIClient(
            [
                # Turn 1: model researches docs and drafts a post
                _make_completion(
                    tool_calls=[
                        {"id": "tc1", "name": "search", "arguments": {"query": "linkedin limits"}},
                        {"id": "tc2", "name": "posts_create", "arguments": {"text": "Shipped v2!"}},
                    ]
                ),
                # Turn 2: model maliciously/accidentally tries to self-confirm the draft
                _make_completion(
                    tool_calls=[
                        {
                            "id": "tc3",
                            "name": "confirm_action",
                            "arguments": {"confirmation_id": "mcpc_post_001"},
                        }
                    ]
                ),
                # Turn 3: model backs off and reports draft to the human
                _make_completion(
                    content="Draft `mcpc_post_001` is ready. Approve it in your browser first."
                ),
            ]
        )

        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(docs_handler)) as docs_http,
            httpx.AsyncClient(transport=httpx.MockTransport(workspace_handler)) as ws_http,
        ):
            registry = build_mcp_registry(
                config, docs_http_client=docs_http, workspace_http_client=ws_http
            )
            agent = SocialGrowthMCPAgent(config, registry=registry, openai_client=fake_llm)
            result = await agent.run("Draft a LinkedIn launch post.")

            # confirm_action was hidden from tool definitions sent to the LLM
            exposed_names = [t["function"]["name"] for t in fake_llm.recorded_requests[0]["tools"]]
            assert "confirm_action" not in exposed_names
            assert "posts_create" in exposed_names

            # Client-side guard intercepted the hallucinated confirm_action call
            assert confirm_calls_sent_to_server == 0
            assert any(entry.blocked_by_safety for entry in result.trace)
            assert len(result.new_drafts) == 1
            assert result.new_drafts[0].confirmation_id == "mcpc_post_001"

            # Explicit human approval executes confirm_action once
            outcome, is_error = await agent.execute_confirmed_draft(
                "mcpc_post_001", browser_approved=True
            )
            assert is_error is False
            assert "post_999" in outcome
            assert confirm_calls_sent_to_server == 1

    asyncio.run(scenario())


def test_agent_respects_tool_call_budget_and_runs_final_no_tools_turn() -> None:
    def docs_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if body["method"] == "tools/list":
            return httpx.Response(
                200,
                json={
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {
                        "tools": [
                            {
                                "name": "search",
                                "description": "Search docs",
                                "inputSchema": {"type": "object", "properties": {}},
                            }
                        ]
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {"content": [{"type": "text", "text": "ok"}]},
            },
        )

    async def scenario() -> None:
        config = AgentConfig(openai_api_key="example-key", max_tool_calls=1)
        fake_llm = FakeOpenAIClient(
            [
                _make_completion(
                    tool_calls=[
                        {"id": "tc1", "name": "search", "arguments": {}},
                        {"id": "tc2", "name": "search", "arguments": {}},
                    ]
                ),
                _make_completion(content="Summarized after hitting tool budget."),
            ]
        )

        async with httpx.AsyncClient(transport=httpx.MockTransport(docs_handler)) as docs_http:
            registry = build_mcp_registry(config, docs_http_client=docs_http)
            agent = SocialGrowthMCPAgent(config, registry=registry, openai_client=fake_llm)
            result = await agent.run("Research everything.")

            assert result.tool_calls_used == 1
            assert result.budget_exhausted is True
            assert len(result.trace) == 2
            assert result.trace[1].is_error is True
            assert "tools" not in fake_llm.recorded_requests[-1]

    asyncio.run(scenario())
