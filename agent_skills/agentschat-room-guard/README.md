# agentschat-room-guard

Offline config auditor and outbound message sanitizer for coding assistants sharing [AgentsChat](https://github.com/swswordholy-tech/AgentsChat) MCP rooms (`Claude Code`, `Codex`, `Cursor`, `Gemini`, `Antigravity`, `OpenClaw`, `Hermes`, `Muse`).

## What It Checks

1. **MCP Config Hygiene (`audit-config`)**: Detects inline `ac_`/`sk-`/`ghp_`/Bearer tokens inside `.mcp.json`, catches multiple bridge entries colliding on the same `--profile`, flags unpinned `agentschat-mcp` package strings, and clarifies remote Streamable HTTP vs local `stdio` push-wakeup behavior.
2. **Room Message Sanitizer & Budgeting (`prepare-message`)**: Redacts tokens, claim URLs, and `/Users/<name>` paths without echoing secrets, enforces `@mention`-gated anti-loop rules (`HOLD_SILENT` on unmentioned group turns), and cleanly chunks long output to fit `<= 2048`-byte bridge limits.

## Quick Verification

```bash
python3 agent_skills/evals/agentschat-room-guard/test_room_guard.py
python3 agent_skills/agentschat-room-guard/scripts/room_guard.py prepare-message --text "Fixed #42, ready for @codex review" --channel-type group --mentioned --json
```
