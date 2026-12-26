"""Scheduler-facing API for AgentScout.

Run locally with:
    uvicorn scheduler_api:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import base64
import hmac
import json
import os
from json import JSONDecodeError
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

try:
    from .delivery import send_brief
    from .scout import run_ambient_scout
except ImportError:
    from delivery import send_brief
    from scout import run_ambient_scout

app = FastAPI(
    title="AgentScout Scheduler API",
    description="HTTP and Pub/Sub hooks for scheduled Hacker News briefing runs.",
)


def _as_bool(value: Any, *, default: bool | None = None) -> bool | None:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.lower()
        if lowered in {"1", "true", "yes"}:
            return True
        if lowered in {"0", "false", "no"}:
            return False
    return default


def _as_top_n(value: Any) -> int:
    try:
        top_n = int(value)
    except (TypeError, ValueError):
        return 5
    return max(1, min(top_n, 10))


def run_scheduled_scout(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run AgentScout from a scheduler payload.

    Payload fields:
        dry_run: defaults to true. Set false to call configured delivery.
        live: optional override for live Hacker News mode.
        top_n: number of stories, clamped to 1-10.
    """

    payload = payload if isinstance(payload, dict) else {}
    dry_run = _as_bool(payload.get("dry_run"), default=True)
    live = _as_bool(payload.get("live"), default=None)
    top_n = _as_top_n(payload.get("top_n"))

    brief = run_ambient_scout(live=live, top_n=top_n)
    delivery = {
        "attempted": False,
        "sent": False,
        "status": "dry_run",
        "detail": "Set dry_run=false to use configured Gmail or webhook delivery.",
    }
    if dry_run is False:
        delivery = {"attempted": True, **send_brief(brief)}

    return {
        "dry_run": dry_run,
        "top_n": top_n,
        "delivery": delivery,
        "brief": brief,
    }


TRIGGER_SECRET_ENV = "AGENTSCOUT_TRIGGER_SECRET"


def _needs_secret(payload: Any) -> bool:
    """A real send and a live Hacker News scan need the shared secret; a sample dry run does not."""

    payload = payload if isinstance(payload, dict) else {}
    live = _as_bool(payload.get("live"), default=None)
    if live is None:
        live = _as_bool(os.environ.get("AGENTSCOUT_LIVE_HN"), default=False)
    return _as_bool(payload.get("dry_run"), default=True) is False or bool(live)


def _require_secret(payload: Any, supplied: Any) -> None:
    if not _needs_secret(payload):
        return
    secret = os.environ.get(TRIGGER_SECRET_ENV, "")
    supplied = supplied.encode("utf-8", "surrogatepass") if isinstance(supplied, str) else b""
    if not secret or not hmac.compare_digest(supplied, secret.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail=(
                f"A real send or a live scan needs {TRIGGER_SECRET_ENV} on the server and the same "
                "value in the X-Trigger-Secret header or the Pub/Sub attribute trigger_secret."
            ),
        )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/agent-scout/dry-run")
def dry_run_preview(
    request: Request, top_n: int = 5, live: Optional[bool] = None
) -> dict[str, Any]:
    payload = {"dry_run": True, "top_n": top_n, "live": live}
    _require_secret(payload, request.headers.get("x-trigger-secret"))
    return run_scheduled_scout(payload)


@app.post("/agent-scout/trigger")
async def scheduler_trigger(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json() if request.headers.get("content-length") else {}
    except JSONDecodeError:
        payload = {}
    _require_secret(payload, request.headers.get("x-trigger-secret"))
    return await run_in_threadpool(run_scheduled_scout, payload)


@app.post("/agent-scout/pubsub")
async def pubsub_trigger(request: Request) -> dict[str, Any]:
    """Cloud Scheduler -> Pub/Sub push compatible endpoint.

    Pub/Sub push cannot send custom headers, so the shared secret travels as the
    message attribute ``trigger_secret``.
    """

    envelope = await request.json()
    message = envelope.get("message", {}) if isinstance(envelope, dict) else {}
    payload: dict[str, Any] = {}
    encoded_data = message.get("data")
    if encoded_data:
        try:
            decoded = base64.b64decode(encoded_data).decode("utf-8")
            payload = json.loads(decoded)
        except (ValueError, JSONDecodeError):
            payload = {}
    attributes = message.get("attributes")
    supplied = attributes.get("trigger_secret") if isinstance(attributes, dict) else None
    _require_secret(payload, supplied or request.headers.get("x-trigger-secret"))
    return await run_in_threadpool(run_scheduled_scout, payload)
