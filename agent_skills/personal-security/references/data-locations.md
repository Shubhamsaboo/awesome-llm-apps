# Data locations — canonical store vs host-managed stores

> Which directories hold audit data, who creates them, and what policy applies. The audit data directory (`PERSONAL_SECURITY_HOME` or `~/.personal-security`) is the **only authoritative store** — see [data-layout.md](data-layout.md#agent-working-files-and-authority).

## Canonical store (authoritative)

| Path | Contents | Policy |
|---|---|---|
| `~/.personal-security/` | README index, register, needs-user, ledger at root; `assets/` notes, `notes/` worksheets+PII map, `reviews/`, `reports/`, `evidence/`, `work/` scripts, `tmp/` scratch | All audit-authored data |

## Host-managed stores (non-authoritative byproducts)

Created by agent harnesses/browsers, outside our control. Read as context; never the system of record; promote only generic status/lessons into the canonical store; sweep for PII patterns — report counts, never delete.

| Store | Example paths | Contains | PII risk |
|---|---|---|---|
| Devin CLI | `~/.local/share/devin/cli/summaries/`, `logs/`, `session_locks/`, `mcp/oauth/` | Session summaries, logs, MCP OAuth tokens | HIGH — summaries contain audit context |
| OpenCode | `~/.local/share/opencode/` (`storage/`, `tool-output/`, `snapshot/`, `log/`) | Sessions, tool outputs, snapshots | HIGH — tool outputs may echo page data |
| Codex | `~/.codex/` (`sessions/`, `memories/`, `turn-diff-snapshots/`) | Session rollouts, memories | HIGH |
| Claude Code | `~/.claude/` (`projects/`, `sessions/`, `file-history/`, `shell-snapshots/`) | Transcripts, file history | MEDIUM-HIGH |
| Windsurf/Codeium | `~/.codeium/` (`windsurf/brain`, `cascade`, `memories`, `database`) | Cascade chats, memories, indexes | MEDIUM-HIGH |
| Audit browser profile | `~/.cache/ps-audit-profile/` | Live session cookies = credentials | CRITICAL — treat as a password store; never copy/sync |
| Audit venv | `~/.cache/ps-audit-venv/` | Python deps for CDP scripts | LOW |

## Rules

- **Write**: audit data only under the canonical store. Helper scripts in `work/`, scratch in `tmp/`.
- **Read**: host-managed stores may inform context but never override canonical records.
- **Sweep**: periodically count identifier patterns (emails, phone-like strings) per store; report counts only. A nonzero count is expected — transcripts legitimately contain PII; the control is minimization at source (labels-only rule), not deletion.
- **Delete**: never delete host-managed stores; they are the user's history. If a store must be purged, that is a user decision, done manually.
- **New harness**: when a new agent tool is used for audits, add its store paths to this table.

## Sources

- [data-layout.md](data-layout.md) — canonical layout and authority rule.
- [evidence-collection.md](evidence-collection.md) — PII handling and chat-output rules.
