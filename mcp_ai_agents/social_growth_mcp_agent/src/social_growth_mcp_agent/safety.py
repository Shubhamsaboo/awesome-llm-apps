"""Two-layer Draft-and-Confirm safety guard for MCP write operations.

Zumpo's hosted MCP server (`https://api.zumpo.io/mcp`) drafts every write on first call
and returns a single-use `confirmation_id` (`mcpc_...`) plus an optional browser
`review_url` for sensitive writes (publishing posts, comments, workflows, YouTube ops).

This module adds a deterministic client-side enforcement layer so the LLM can NEVER
invoke `confirm_action` autonomously: only an explicit human action in the UI or CLI
may confirm a pending draft.

SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

AUTONOMOUSLY_BLOCKED_TOOLS = frozenset({"confirm_action"})

_SENSITIVE_TOKEN_RE = re.compile(
    r"\b(?:zmcp_(?:at|rt|rat|ac|c)_[A-Za-z0-9._-]+|sk_[A-Za-z0-9._-]+|zs_[A-Za-z0-9._-]+)\b"
)


class SafetyViolationError(RuntimeError):
    """Raised when an operation violates Draft-and-Confirm safety policy."""


def redact_sensitive(text: str) -> str:
    """Scrub bearer tokens, OAuth codes, and API keys before displaying or logging."""
    return _SENSITIVE_TOKEN_RE.sub("[REDACTED_CREDENTIAL]", text)


def parse_iso_timestamp(raw: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime."""
    if not raw or not isinstance(raw, str):
        return None
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class PendingDraft:
    """A drafted MCP write awaiting explicit human review and confirmation."""

    confirmation_id: str
    operation: str
    preview: dict[str, Any] = field(default_factory=dict)
    expires_at: str | None = None
    review_url: str | None = None
    next_step: str | None = None
    executed: bool = False

    @property
    def requires_browser_review(self) -> bool:
        return bool(self.review_url)

    def is_expired(self, *, now: datetime | None = None) -> bool:
        expiry = parse_iso_timestamp(self.expires_at)
        if expiry is None:
            return False
        reference = now or datetime.now(timezone.utc)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=timezone.utc)
        return reference >= expiry


def extract_draft_from_result(raw_text: str) -> PendingDraft | None:
    """Extract a PendingDraft if an MCP tool returned a Zumpo draft envelope."""
    text = raw_text.strip()
    if not text.startswith("{"):
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("status") != "draft":
        return None
    confirmation_id = payload.get("confirmation_id")
    if not isinstance(confirmation_id, str) or not confirmation_id.strip():
        return None

    preview = payload.get("preview")
    return PendingDraft(
        confirmation_id=confirmation_id.strip(),
        operation=str(payload.get("operation") or "write_operation"),
        preview=preview if isinstance(preview, dict) else {},
        expires_at=str(payload["expires_at"]) if payload.get("expires_at") else None,
        review_url=str(payload["review_url"]) if payload.get("review_url") else None,
        next_step=str(payload["next_step"]) if payload.get("next_step") else None,
    )


class DraftConfirmationGuard:
    """Client-side state machine enforcing human-in-the-loop write confirmation."""

    def __init__(self) -> None:
        self._drafts: dict[str, PendingDraft] = {}

    def is_blocked_autonomous_tool(self, tool_name: str) -> bool:
        """Return True if the LLM must never invoke this tool autonomously."""
        return tool_name in AUTONOMOUSLY_BLOCKED_TOOLS

    def inspect_and_record(self, raw_tool_result: str) -> PendingDraft | None:
        """Inspect a tool output and register any draft for human approval."""
        draft = extract_draft_from_result(raw_tool_result)
        if draft is not None:
            self._drafts[draft.confirmation_id] = draft
        return draft

    def list_pending(self, *, now: datetime | None = None) -> list[PendingDraft]:
        """Return unexecuted, unexpired drafts in insertion order."""
        return [
            draft
            for draft in self._drafts.values()
            if not draft.executed and not draft.is_expired(now=now)
        ]

    def get(self, confirmation_id: str) -> PendingDraft | None:
        return self._drafts.get(confirmation_id)

    def dismiss(self, confirmation_id: str) -> bool:
        """Remove a pending draft without executing it."""
        return self._drafts.pop(confirmation_id, None) is not None

    def validate_human_approval(
        self,
        confirmation_id: str,
        *,
        browser_approved: bool = False,
        now: datetime | None = None,
    ) -> PendingDraft:
        """Validate that a draft can be executed via `confirm_action`."""
        draft = self._drafts.get(confirmation_id)
        if draft is None:
            raise SafetyViolationError(
                f"Unknown confirmation_id {confirmation_id!r}. Draft must originate from "
                "this session before it can be confirmed."
            )
        if draft.executed:
            raise SafetyViolationError(
                f"Draft {confirmation_id!r} was already executed (confirmation IDs are single-use)."
            )
        if draft.is_expired(now=now):
            raise SafetyViolationError(
                f"Draft {confirmation_id!r} expired at {draft.expires_at}. Create a fresh draft."
            )
        if draft.requires_browser_review and not browser_approved:
            raise SafetyViolationError(
                f"Draft {confirmation_id!r} requires browser approval at {draft.review_url} "
                "before calling confirm_action."
            )
        return draft

    def mark_executed(self, confirmation_id: str) -> None:
        draft = self._drafts.get(confirmation_id)
        if draft is not None:
            draft.executed = True
