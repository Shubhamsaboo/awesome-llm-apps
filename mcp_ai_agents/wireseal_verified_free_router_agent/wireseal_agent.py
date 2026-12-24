# SPDX-License-Identifier: Apache-2.0
"""Verified zero-cost AI router & Streamable HTTP MCP inspector powered by Wireseal.

Supports two modes:
1. `--discover` (no API key required): queries the public Wireseal Streamable HTTP MCP
   server (`tools/list`) and public `/v1/models` catalog.
2. `--prompt "..."` (requires `WIRESEAL_API_KEY`): routes through Wireseal with automatic
   402/429 failover (`:never-stop`), RAM-only secret redaction (`:redact`), optional
   fail-closed Zero-Data-Retention (`--zdr`), and persists + checks the Ed25519 receipt.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlparse

DEFAULT_API_BASE = "https://api.wireseal.dev/v1"
DEFAULT_MCP_URL = "https://api.wireseal.dev/mcp"
DEFAULT_MODEL = "wireseal/never-stop:redact:compact"
DEFAULT_TIMEOUT_S = 30.0


@dataclass(frozen=True)
class VerifiedCompletion:
    content: str
    model_served: str
    upstream_provider: str
    receipt_id: str
    zdr_enforced: bool
    redacted_count: int
    signature_verified: bool | None = None
    verification_note: str = ""


def build_effective_model(model: str, *, zdr: bool = False, online: bool = False) -> str:
    """Append Wireseal modifiers deterministically without duplicating existing flags."""
    clean = (model or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    parts = clean.split(":")
    base, mods = parts[0], parts[1:]
    if zdr and "zdr" not in mods:
        mods.append("zdr")
    if online and "online" not in mods:
        mods.append("online")
    return ":".join([base, *mods])


def canonicalize_value(value: Any) -> Any:
    if isinstance(value, list):
        return [canonicalize_value(item) for item in value]
    if isinstance(value, dict):
        return {k: canonicalize_value(value[k]) for k in sorted(value.keys()) if value[k] is not None}
    return value


def canonicalize_receipt_core(receipt: dict[str, Any]) -> str:
    """Serialize the signed Wireseal receipt core (excluding signature and Merkle coordinates)."""
    excluded = {"signature", "merkleIndex", "merkleRoot"}
    core = {k: v for k, v in receipt.items() if k not in excluded and v is not None}
    return json.dumps(canonicalize_value(core), separators=(",", ":"), ensure_ascii=False)


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def verify_receipt_ed25519(receipt: dict[str, Any], jwks: dict[str, Any]) -> tuple[bool | None, str]:
    """Verify a Wireseal Ed25519 receipt offline against JWKS when `cryptography` is installed."""
    signature = receipt.get("signature")
    key_id = receipt.get("keyId")
    if not isinstance(signature, str) or not isinstance(key_id, str):
        return False, "missing_signature_or_key_id"

    keys = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(keys, list):
        return False, "invalid_jwks"

    match = next(
        (k for k in keys if isinstance(k, dict) and k.get("kid") == key_id and k.get("crv") == "Ed25519"),
        None,
    )
    if not match or not isinstance(match.get("x"), str):
        return False, f"key_not_found:{key_id}"

    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return None, "install cryptography (`pip install cryptography`) for offline Ed25519 verification"

    try:
        pub = Ed25519PublicKey.from_public_bytes(_b64url_decode(match["x"]))
        canonical = canonicalize_receipt_core(receipt).encode("utf-8")
        pub.verify(_b64url_decode(signature), canonical)
        return True, f"verified:{key_id}"
    except Exception as exc:  # noqa: BLE001
        return False, f"signature_invalid:{exc}"


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    req_headers = {"User-Agent": "wireseal-awesome-llm-agent/0.1", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        body = resp.read().decode("utf-8")
        resp_headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, resp_headers, json.loads(body) if body.strip() else {}


def discover_mcp_tools(
    mcp_url: str = DEFAULT_MCP_URL,
    *,
    http_fn: Callable[..., tuple[int, dict[str, str], dict[str, Any]]] = _http_json,
) -> list[dict[str, str]]:
    """Query a Streamable HTTP MCP server's public `tools/list` without authentication."""
    _, _, body = http_fn(
        mcp_url,
        method="POST",
        headers={"Accept": "application/json, text/event-stream"},
        payload={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    raw_tools = body.get("result", {}).get("tools", [])
    return [
        {"name": str(t.get("name", "")), "description": str(t.get("description", ""))}
        for t in raw_tools
        if isinstance(t, dict) and t.get("name")
    ]


def run_verified_completion(
    prompt: str,
    *,
    api_key: str,
    model: str = DEFAULT_MODEL,
    api_base: str = DEFAULT_API_BASE,
    zdr: bool = False,
    online: bool = False,
    verify: bool = True,
    http_fn: Callable[..., tuple[int, dict[str, str], dict[str, Any]]] = _http_json,
) -> VerifiedCompletion:
    """Execute a verified completion via Wireseal and optionally verify its Ed25519 receipt."""
    if not api_key.strip():
        raise ValueError("WIRESEAL_API_KEY is required for inference. Create a free key at https://wireseal.dev/keys")

    base = api_base.rstrip("/")
    parsed = urlparse(base)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    effective_model = build_effective_model(model, zdr=zdr, online=online)

    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "X-Wireseal-Persist-Receipt": "true" if verify else "false",
    }
    if zdr:
        headers["X-Wireseal-Zdr-Only"] = "true"

    _, resp_headers, body = http_fn(
        f"{base}/chat/completions",
        method="POST",
        headers=headers,
        payload={
            "model": effective_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 600,
        },
    )

    choices = body.get("choices") or []
    content = str(choices[0].get("message", {}).get("content", "")).strip() if choices else ""
    receipt_id = resp_headers.get("x-wireseal-receipt-id", "")
    model_served = resp_headers.get("x-wireseal-model-served", body.get("model", effective_model))
    upstream_provider = resp_headers.get("x-wireseal-upstream-provider", "")
    zdr_enforced = resp_headers.get("x-wireseal-zdr-enforced", "").lower() == "true"
    redacted_count = int(resp_headers.get("x-wireseal-redacted-count", "0") or 0)

    sig_valid: bool | None = None
    note = ""
    if verify and receipt_id:
        _, _, receipt_obj = http_fn(f"{origin}/v1/receipts/{receipt_id}", method="GET")
        _, _, jwks = http_fn(f"{origin}/v1/jwks", method="GET")
        sig_valid, note = verify_receipt_ed25519(receipt_obj, jwks)

    return VerifiedCompletion(
        content=content,
        model_served=model_served,
        upstream_provider=upstream_provider,
        receipt_id=receipt_id,
        zdr_enforced=zdr_enforced,
        redacted_count=redacted_count,
        signature_verified=sig_valid,
        verification_note=note,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wireseal verified zero-cost AI router & MCP inspector")
    parser.add_argument("--discover", action="store_true", help="List public MCP tools without an API key")
    parser.add_argument("--prompt", type=str, help="Prompt to route through Wireseal")
    parser.add_argument("--model", type=str, default=os.getenv("WIRESEAL_MODEL", DEFAULT_MODEL))
    parser.add_argument("--zdr", action="store_true", help="Enforce fail-closed Zero-Data-Retention (:zdr)")
    parser.add_argument("--online", action="store_true", help="Enable zero-key live web search (:online)")
    parser.add_argument("--no-verify", action="store_true", help="Skip receipt fetch & Ed25519 verification")
    args = parser.parse_args(argv)

    mcp_url = os.getenv("WIRESEAL_MCP_URL", DEFAULT_MCP_URL)
    api_base = os.getenv("WIRESEAL_API_BASE", DEFAULT_API_BASE)

    if args.discover:
        tools = discover_mcp_tools(mcp_url)
        print(f"Discovered {len(tools)} MCP tools from {mcp_url}:")
        for tool in tools:
            print(f"  - {tool['name']}: {tool['description'][:100]}")
        return 0

    if not args.prompt:
        parser.error("Provide either --discover or --prompt \"...\"")

    result = run_verified_completion(
        args.prompt,
        api_key=os.getenv("WIRESEAL_API_KEY", ""),
        model=args.model,
        api_base=api_base,
        zdr=args.zdr,
        online=args.online,
        verify=not args.no_verify,
    )
    print(result.content)
    print("\n--- Wireseal Receipt ---")
    print(f"Model served:      {result.model_served}")
    print(f"Upstream provider: {result.upstream_provider or 'unknown'}")
    print(f"Receipt ID:        {result.receipt_id or 'ephemeral'}")
    print(f"ZDR enforced:      {result.zdr_enforced}")
    print(f"Secrets redacted:  {result.redacted_count}")
    if result.verification_note:
        print(f"Ed25519 verify:    {result.signature_verified} ({result.verification_note})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
