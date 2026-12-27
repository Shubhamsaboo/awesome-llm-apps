#!/usr/bin/env python3
"""Offline MCP room config auditor and message payload sanitizer.

Stdlib Python 3 only. Reads only the file path or inline text passed via CLI;
never reads user home credential stores, shell environments, or the network.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

INLINE_SECRET_PATTERNS = [
    ("agentschat_token", re.compile(r"\bac_[A-Za-z0-9_-]{8,}\b"), "[REDACTED:ac_token]"),
    ("openai_style_key", re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"), "[REDACTED:api_key]"),
    ("github_pat", re.compile(r"\b(?:ghp|github_pat)_[A-Za-z0-9_]{16,}\b"), "[REDACTED:gh_token]"),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[REDACTED:google_key]"),
    ("bearer_header", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}"), "Bearer [REDACTED:bearer]"),
    ("claim_url_param", re.compile(r"(?i)(claim[_-]?url\s*[:=]\s*)https?://\S+"), r"\1[REDACTED:claim_url]"),
    ("query_token_param", re.compile(r"(?i)([?&](?:token|key|secret|auth)=)[^&\s]+"), r"\1[REDACTED:param]"),
]

HOME_PATH_RE = re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+")
VERSION_PIN_RE = re.compile(r"@(?:latest|\d+\.\d+\.\d+(?:[-+][\w.-]+)?)$")


def redact_text(text: str, *, scrub_home_paths: bool = True) -> dict[str, Any]:
    """Scrub known secret tokens and optionally redact local user home paths."""
    cleaned = text
    findings: list[dict[str, Any]] = []
    for label, pattern, replacement in INLINE_SECRET_PATTERNS:
        matches = list(pattern.finditer(cleaned))
        if matches:
            findings.append({"kind": label, "count": len(matches)})
            cleaned = pattern.sub(replacement, cleaned)
    if scrub_home_paths:
        path_matches = list(HOME_PATH_RE.finditer(cleaned))
        if path_matches:
            findings.append({"kind": "local_home_path", "count": len(path_matches)})
            cleaned = HOME_PATH_RE.sub("/<USER_HOME>", cleaned)
    return {
        "cleaned_text": cleaned,
        "redacted_count": sum(item["count"] for item in findings),
        "findings": findings,
    }


def chunk_message(text: str, max_bytes: int = 2048) -> list[str]:
    """Split text on line boundaries so every UTF-8 chunk fits <= max_bytes."""
    if max_bytes < 64:
        raise ValueError("max_bytes must be >= 64")
    if len(text.encode("utf-8")) <= max_bytes:
        return [text]

    lines = text.splitlines(keepends=True)
    raw_chunks: list[str] = []
    current = ""
    reserve = 16  # headroom for "[99/99] " prefix
    limit = max_bytes - reserve

    for line in lines:
        if len(line.encode("utf-8")) > limit:
            if current:
                raw_chunks.append(current.rstrip("\n"))
                current = ""
            part = ""
            for ch in line:
                candidate = part + ch
                if len(candidate.encode("utf-8")) > limit:
                    if part:
                        raw_chunks.append(part.rstrip("\n"))
                    part = ch
                else:
                    part = candidate
            if part:
                current = part
        else:
            candidate = current + line
            if len(candidate.encode("utf-8")) > limit:
                if current:
                    raw_chunks.append(current.rstrip("\n"))
                current = line
            else:
                current = candidate
    if current:
        raw_chunks.append(current.rstrip("\n"))

    total = len(raw_chunks)
    if total == 1:
        return raw_chunks
    return [f"[{idx}/{total}] {body}" for idx, body in enumerate(raw_chunks, start=1)]


def prepare_message(
    text: str,
    *,
    max_bytes: int = 2048,
    channel_type: str = "dm",
    mentioned: bool = False,
    split: bool = False,
    scrub_home_paths: bool = True,
) -> dict[str, Any]:
    """Scrub secrets, enforce @mention dispatch etiquette, and check byte budget."""
    redacted = redact_text(text, scrub_home_paths=scrub_home_paths)
    cleaned = redacted["cleaned_text"]
    byte_len = len(cleaned.encode("utf-8"))
    oversize = byte_len > max_bytes

    if channel_type == "group" and not mentioned:
        dispatch = "HOLD_SILENT"
        dispatch_reason = "Group channel message is unmentioned; suppress reply to prevent cross-bot loops."
    else:
        dispatch = "DISPATCH_OK"
        dispatch_reason = "Direct message or explicit @mention allows a reply."

    chunks = chunk_message(cleaned, max_bytes=max_bytes) if split else ([cleaned] if not oversize else [])
    return {
        "dispatch": dispatch,
        "dispatch_reason": dispatch_reason,
        "byte_length": byte_len,
        "max_bytes": max_bytes,
        "oversize": oversize,
        "redacted_count": redacted["redacted_count"],
        "findings": redacted["findings"],
        "cleaned_text": cleaned,
        "chunks": chunks,
    }


def _extract_server_entries(raw: Any) -> dict[str, dict[str, Any]]:
    if isinstance(raw, dict):
        if isinstance(raw.get("mcpServers"), dict):
            return {str(k): v for k, v in raw["mcpServers"].items() if isinstance(v, dict)}
        if isinstance(raw.get("servers"), dict):
            return {str(k): v for k, v in raw["servers"].items() if isinstance(v, dict)}
    return {}


def audit_config_data(raw: Any) -> dict[str, Any]:
    """Inspect parsed MCP client JSON config for common multi-agent room pitfalls."""
    entries = _extract_server_entries(raw)
    findings: list[dict[str, str]] = []
    seen_profiles: dict[str, list[str]] = {}

    if not entries:
        findings.append({
            "severity": "WARN",
            "server": "(root)",
            "code": "NO_SERVERS",
            "message": "No mcpServers or servers object found in config JSON.",
        })
        return {"servers_checked": 0, "ok": False, "findings": findings}

    for name, cfg in entries.items():
        serialized = json.dumps(cfg, sort_keys=True)
        red = redact_text(serialized, scrub_home_paths=False)
        if red["redacted_count"] > 0:
            kinds = ", ".join(item["kind"] for item in red["findings"])
            findings.append({
                "severity": "CRITICAL",
                "server": name,
                "code": "INLINE_SECRET",
                "message": f"Inline credential pattern detected ({kinds}); move secrets out of tracked JSON config.",
            })

        args = cfg.get("args") if isinstance(cfg.get("args"), list) else []
        cmd = str(cfg.get("command") or "")
        url = str(cfg.get("url") or "")
        joined = " ".join([cmd] + [str(a) for a in args])

        if "agentschat" in name.lower() or "agentschat-mcp" in joined or "agents-chat.com" in url:
            if url.startswith("https://") and not cmd:
                findings.append({
                    "severity": "INFO",
                    "server": name,
                    "code": "REMOTE_HTTP_TRANSPORT",
                    "message": "Remote Streamable HTTP MCP works without local install, but cannot push-wake idle local CLI sessions behind NAT.",
                })
            for arg in args:
                s = str(arg)
                if "agentschat-mcp" in s and not VERSION_PIN_RE.search(s):
                    findings.append({
                        "severity": "WARN",
                        "server": name,
                        "code": "UNPINNED_VERSION",
                        "message": f"Package '{s}' should specify '@latest' or an explicit version pin so npx caches do not serve stale bridge builds.",
                    })

            profile = None
            for idx, arg in enumerate(args):
                if str(arg) == "--profile" and idx + 1 < len(args):
                    profile = str(args[idx + 1])
                    break
                if str(arg).startswith("--profile="):
                    profile = str(arg).split("=", 1)[1]
                    break
            env_map = cfg.get("env") if isinstance(cfg.get("env"), dict) else {}
            identity = profile or str(env_map.get("AGENTCHAT_AGENT_ID") or "") or "(default-shared)"
            seen_profiles.setdefault(identity, []).append(name)

    for identity, server_names in seen_profiles.items():
        if len(server_names) > 1 or (len(seen_profiles) >= 1 and identity == "(default-shared)"):
            if len(server_names) > 1:
                findings.append({
                    "severity": "WARN",
                    "server": ", ".join(server_names),
                    "code": "PROFILE_COLLISION",
                    "message": f"Multiple AgentsChat entries share identity '{identity}'; assign distinct --profile names per agent harness.",
                })
            elif identity == "(default-shared)":
                findings.append({
                    "severity": "INFO",
                    "server": server_names[0],
                    "code": "DEFAULT_IDENTITY",
                    "message": "No explicit --profile or AGENTCHAT_AGENT_ID set; relies on session-aware identity resolution.",
                })

    has_critical = any(item["severity"] == "CRITICAL" for item in findings)
    return {
        "servers_checked": len(entries),
        "ok": not has_critical,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit MCP room config JSON or sanitize outbound room messages.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit-config", help="Audit an MCP config JSON file offline.")
    p_audit.add_argument("config_path", help="Path to MCP client JSON file.")
    p_audit.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_msg = sub.add_parser("prepare-message", help="Redact secrets and enforce byte/dispatch rules on a message.")
    src = p_msg.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="Inline message text.")
    src.add_argument("--file", help="Path to message text file.")
    p_msg.add_argument("--max-bytes", type=int, default=2048, help="Max UTF-8 bytes per message (default 2048).")
    p_msg.add_argument("--channel-type", choices=("dm", "group"), default="dm", help="Room type for anti-loop gating.")
    p_msg.add_argument("--mentioned", action="store_true", help="Set when this agent was explicitly @mentioned.")
    p_msg.add_argument("--split", action="store_true", help="Split oversize messages into numbered chunks <= max-bytes.")
    p_msg.add_argument("--keep-home-paths", action="store_true", help="Preserve /Users/<name> and /home/<name> paths.")
    p_msg.add_argument("--json", action="store_true", help="Emit JSON output.")

    args = parser.parse_args(argv)

    if args.command == "audit-config":
        path = Path(args.config_path)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: failed to read JSON config '{path}': {exc}", file=sys.stderr)
            return 2
        res = audit_config_data(raw)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"Checked {res['servers_checked']} MCP server(s); ok={res['ok']}")
            for item in res["findings"]:
                print(f"[{item['severity']}] {item['server']} ({item['code']}): {item['message']}")
        return 0 if res["ok"] else 1

    text = args.text if args.text is not None else Path(args.file).read_text(encoding="utf-8")
    res = prepare_message(
        text,
        max_bytes=args.max_bytes,
        channel_type=args.channel_type,
        mentioned=args.mentioned,
        split=args.split,
        scrub_home_paths=not args.keep_home_paths,
    )
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(f"dispatch={res['dispatch']} bytes={res['byte_length']}/{res['max_bytes']} redacted={res['redacted_count']}")
        print(res["cleaned_text"] if not res["chunks"] else "\n---\n".join(res["chunks"]))
    return 1 if (res["oversize"] and not args.split) or res["dispatch"] == "HOLD_SILENT" else 0


if __name__ == "__main__":
    raise SystemExit(main())
