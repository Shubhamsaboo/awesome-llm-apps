---
name: claude-mem
description: >-
  Persistent cross-session agent memory via Claude-Mem progressive disclosure
  (search -> timeline -> get_observations) over local worker HTTP API or MCP
  (stdio and OAuth 2.1 Streamable-HTTP). Use when the user asks to recall past
  decisions, search session memory, inspect chronological observation timelines,
  save durable project notes, or configure claude-mem MCP with strict workspace
  isolation and secret redaction. Not for git commit archaeology or
  single-session handoff briefs.
license: Apache-2.0
compatibility: >-
  Python 3.10+ stdlib only. Connects over localhost HTTP to the local Claude-Mem
  worker at http://127.0.0.1:37777 (loopback network access only) and documents
  stdio MCP (npx -y claude-mem@17.18.1 mcp) and OAuth 2.1 PKCE hosted MCP
  (https://cmem.ai/api/mcp).
metadata:
  author: "ajsai47"
  version: "1.0.0"
  source: "https://github.com/Shubhamsaboo/awesome-llm-apps"
---

# Claude-Mem

Retrieve and persist cross-session project memory through
[Claude-Mem](https://github.com/thedotmack/claude-mem) using 3-step progressive
disclosure (`search` -> `timeline` -> `observations`), strict per-project
isolation, and secret redaction before any opt-in save.

## When to use

- Recalling prior architectural decisions, bug fixes, or preferences from earlier sessions
- Searching project-scoped observations without loading full transcripts into context
- Inspecting chronological timeline context around a specific observation ID
- Saving an explicit, user-approved decision or verified fix with secret redaction
- Configuring Claude-Mem MCP (`npx -y claude-mem@17.18.1 mcp` or `https://cmem.ai/api/mcp`)

## When not to use

- Answering questions about git commit history (`commit-archaeologist` handles git history)
- Packaging a one-off task brief for a collaborator (`shift-brief` handles delegation bundles)
- Silently scraping or auto-saving every chat turn without explicit user confirmation

## Quickstart

From this skill directory, probe the local worker and run progressive disclosure recall:

```bash
python3 scripts/claude_mem.py health
python3 scripts/claude_mem.py recall --project my-app --query "auth token rotation" --limit 5
```

If the worker at `http://127.0.0.1:37777` is offline, the CLI exits cleanly with
`{"ok": false, "offline": true}` so the agent can continue without blocking.

## 3-Step Progressive Disclosure Workflow

Follow the verified workflow in `references/api-and-mcp.md` instead of dumping raw transcripts:

1. **Step 1 — Index discovery (`search`):** Call `GET /api/search?format=json` scoped to `--project`. If FTS returns no IDs and `len(query.strip()) >= 3`, fall back to `POST /api/context/semantic` (`format="index"`) and parse `#<id>` handles.
2. **Step 2 — Chronological context (`timeline`):** Call `GET /api/timeline` with `--project` and either `--anchor <id>` or `--query <text>` (never both).
3. **Step 3 — Full observations (`observations`):** Call `POST /api/observations/batch` with `countAccess: false` and defensively filter rows by `project`.

Individual steps can be run directly:

```bash
python3 scripts/claude_mem.py search --project my-app --query "rate limit" --limit 10
python3 scripts/claude_mem.py timeline --project my-app --anchor 42 --depth-before 3 --depth-after 3
python3 scripts/claude_mem.py observations --project my-app --ids 41 42 43
```

## Opt-in Durable Save

Never auto-save every turn. Only persist a durable note when the user asks to
remember it, passing `--confirm` so `<private>...</private>` blocks and secrets
are redacted before `POST /api/memory/save` runs (see `references/safety-and-privacy.md`):

```bash
python3 scripts/claude_mem.py save \
  --project my-app \
  --title "Auth cookie decision" \
  --text "Use HttpOnly SameSite=Lax cookies; rotate signing keys weekly." \
  --confirm
```

Optional loopback auth uses `CLAUDE_MEM_TOKEN` (`X-Claude-Mem-Token` and
`Authorization: Bearer`).

## MCP Integration

When the host supports MCP natively, configure either transport documented in
`references/api-and-mcp.md`:

- **Local stdio MCP (zero API key for local reads):** `npx -y claude-mem@17.18.1 mcp`
- **Hosted Streamable-HTTP MCP (OAuth 2.1 PKCE + RFC 7591 DCR):** `https://cmem.ai/api/mcp`

## Files

- `scripts/claude_mem.py`: stdlib-only CLI implementing `health`, `search`, `timeline`, `observations`, `recall`, and opt-in `save`
- `references/api-and-mcp.md`: exact worker HTTP routes, response shapes, and MCP configs
- `references/safety-and-privacy.md`: project isolation, redaction, header, and offline invariants
