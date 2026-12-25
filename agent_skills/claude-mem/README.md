# Claude-Mem Skill

Persistent cross-session agent memory powered by [Claude-Mem](https://github.com/thedotmack/claude-mem) (Apache-2.0) with 3-step progressive disclosure (`search` -> `timeline` -> `get_observations`), strict per-project isolation, `<private>` and secret redaction, and graceful offline fallback.

## What It Ships

- `SKILL.md`: Trigger definition and progressive-disclosure instructions.
- `scripts/claude_mem.py`: Pure Python 3 stdlib CLI (`health`, `search`, `timeline`, `observations`, `recall`, `save`) against the local worker HTTP API (`http://127.0.0.1:37777`).
- `references/api-and-mcp.md`: Verified HTTP route contracts and MCP server configurations (`npx -y claude-mem@17.18.1 mcp` and `https://cmem.ai/api/mcp`).
- `references/safety-and-privacy.md`: Workspace isolation, `countAccess: false`, redaction, and offline rules.

## Quick Usage

```bash
# Check local worker health
python3 scripts/claude_mem.py health

# Recall cross-session memories for a project (3-step progressive disclosure)
python3 scripts/claude_mem.py recall --project my-app --query "database migration" --limit 5

# Opt-in save (redacts <private> blocks and API keys before sending)
python3 scripts/claude_mem.py save --project my-app --title "Cache TTL" --text "Set Redis TTL to 300s" --confirm
```

## Run Offline Tests

```bash
python3 ../../agent_skills/evals/claude-mem/test_claude_mem.py -v
```
