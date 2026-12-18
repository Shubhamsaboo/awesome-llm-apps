#!/usr/bin/env python3
"""Minimal zero-dependency POST /api/v1/chat/completions split-routing demo.

Routes non-sensitive prompts through Jarbird's lowest admitted route and pins
sensitive prompts to OpenRouter only using {"provider": {"zdr": true}} (0% beta markup).
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from typing import Any


def build_payload(prompt: str, *, model: str, sensitive: bool = False) -> dict[str, Any]:
    """Build an OpenRouter-compatible chat/completions payload."""
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    if sensitive:
        # Keeps confidential prompts off third-party relays (OpenRouter only, 0% beta markup).
        payload["provider"] = {"zdr": True}
    return payload


def send_chat_completion(
    prompt: str,
    *,
    sensitive: bool = False,
    timeout: float = 30.0,
) -> dict[str, Any]:
    api_key = os.environ.get("JARBIRD_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Set JARBIRD_API_KEY in your environment before sending live completions.")
    base_url = os.environ.get("JARBIRD_BASE_URL", "https://jarbird.com/api/v1").rstrip("/")
    model = os.environ.get("JARBIRD_MODEL", "anthropic/claude-opus-5.5")

    body = json.dumps(build_payload(prompt, model=model, sensitive=sensitive)).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    sensitive = "--sensitive" in args
    prompt_parts = [a for a in args if a != "--sensitive"]
    prompt = " ".join(prompt_parts).strip() or "Summarize the HTTP 429 status code in one sentence."

    data = send_chat_completion(prompt, sensitive=sensitive)
    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = data.get("usage", {})
    cost = usage.get("cost")
    baseline = usage.get("cost_details", {}).get("baseline_cost")
    print(content)
    print(f"\n---\nmode={'zdr-openrouter-only' if sensitive else 'default-relay-eligible'} cost={cost} baseline_cost={baseline}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
