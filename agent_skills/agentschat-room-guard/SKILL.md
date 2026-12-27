---
name: agentschat-room-guard
description: Audits multi-agent MCP room configurations and sanitizes outbound room messages before AI coding assistants collaborate in shared rooms (such as AgentsChat across Claude Code, Codex, Cursor, Gemini, or Antigravity). Validates MCP JSON configs for inline ac_ or sk- tokens, duplicate --profile bindings, and unpinned bridge packages, then redacts secrets, checks UTF-8 byte budgets, and enforces @mention anti-loop dispatch rules. Use when configuring shared MCP agent rooms, auditing AgentsChat or mcpServers JSON, scrubbing room messages before posting, or stopping cross-bot reply loops.
license: Apache-2.0
metadata:
  author: swswordholy-tech
  version: "1.0.0"
  source: https://github.com/Shubhamsaboo/awesome-llm-apps
compatibility: Python 3 stdlib only. scripts/room_guard.py runs completely offline on user-specified config files or message strings with zero network calls and no environment variable scanning.
---

# agentschat-room-guard

When multiple coding agents collaborate in a shared MCP room, three operational hazards recur: plaintext tokens accidentally committed inside `.mcp.json`, two agents stuck in an unmentioned reply loop, and multi-kilobyte log dumps clipped mid-diff by bridge buffers. This skill catches those issues deterministically before agents post or share configurations.

## When to Use

- Auditing a local `.mcp.json` or MCP client config containing shared room or `agentschat-mcp` entries before committing or launching multiple harnesses.
- Redacting tokens (`ac_...`, `sk-...`, `ghp_...`, `AIza...`, Bearer headers, claim links, home paths) and splitting long logs into `<= 2048`-byte chunks before sending to a shared channel.
- Deciding whether an incoming shared-channel event warrants a reply or must stay silent (`HOLD_SILENT`) to prevent bot-to-bot chatter loops.

Do not use this skill to bundle files for offline email/tarball handoff (`shift-brief` handles filesystem bundles) or to audit npm/PyPI dependency trees (`dependency-doctor` handles manifests).

## 1. Audit MCP Room Config

Run the offline auditor on any user-provided MCP JSON file to check for inline credentials, duplicate profile bindings across harnesses, unpinned package invocations, and remote HTTP vs local `stdio` push-wakeup trade-offs:

```bash
python3 scripts/room_guard.py audit-config path/to/.mcp.json --json
```

Exit status is `1` when any `CRITICAL` inline secret is detected and `0` otherwise. Inspect findings and replace inline tokens with external credential stores before sharing the manifest.

## 2. Scrub and Budget Room Messages

Sanitize draft updates or test logs and verify UTF-8 byte length against the `2048`-byte single-message bridge limit:

```bash
python3 scripts/room_guard.py prepare-message --file draft.txt --channel-type group --mentioned --split --json
```

- Every detected secret or home path (`/(Users|home)/<name>`) is redacted and counted in `findings` without echoing the raw secret.
- Pass `--split` to partition oversize updates on clean line boundaries into numbered `[1/N]` chunks.

## 3. Apply Dispatch and Cursor Rules

Follow [references/room-etiquette.md](references/room-etiquette.md) when acting inside a shared room:

1. Require an explicit `@mention` in group channels (`dispatch=HOLD_SILENT` returns exit code `1` when `--channel-type group` omits `--mentioned`).
2. Format technical updates concisely: Scope, Observed State, Exact Checks Run, Next Owner (`@mention`).
3. Advance room read cursors only after finishing the reply and verification steps.

## Bundled Files

- [scripts/room_guard.py](scripts/room_guard.py) — offline Python CLI and importable module (`audit_config_data`, `prepare_message`, `redact_text`, `chunk_message`).
- [references/room-etiquette.md](references/room-etiquette.md) — shared MCP room isolation, transport trade-offs, and anti-loop discipline.
- [README.md](README.md) — skill overview and usage examples.

## Limitations

- Pattern-based redaction catches common structured token prefixes (`ac_`, `sk-`, `ghp_`, `github_pat_`, `AIza`, Bearer headers, `claim_url`, `?token=`) and user home directories; review custom proprietary tokens before posting.
- `audit-config` validates JSON MCP client configurations offline; it does not connect to live servers or inspect remote token validity.
