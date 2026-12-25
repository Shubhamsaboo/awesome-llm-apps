# Claude-Mem HTTP API and MCP Transports

This skill connects to [Claude-Mem](https://github.com/thedotmack/claude-mem) (Apache-2.0) using only verified local worker HTTP routes and official MCP transports.

## 1. Local Worker HTTP API (`http://127.0.0.1:37777`)

All HTTP calls run against the loopback worker (`127.0.0.1:37777`) with optional `X-Claude-Mem-Token` and `Authorization: Bearer <token>` headers from `CLAUDE_MEM_TOKEN`:

| Step | Method & Path | Required / Key Parameters | Response Shape |
|---|---|---|---|
| Probe | `GET /api/health` | None (exempt from auth token) | `{ "status": "ok", ... }` |
| Step 1 | `GET /api/search?format=json` | `query`, `project`, `limit`, `type` | `{ "observations": [...], "sessions": [...], "totalResults": N }` |
| Step 1b | `POST /api/context/semantic` | `{ "q": ..., "project": ..., "limit": ..., "format": "index" }` (only when `len(query.strip()) >= 3`) | `{ "context": "## Relevant Past Work...\n- #123 ...", "count": N }` |
| Step 2 | `GET /api/timeline` | `project`, `depth_before`, `depth_after`, plus `anchor` OR `query` (**mutually exclusive**) | `{ "content": [{ "type": "text", "text": "..." }] }` |
| Step 3 | `POST /api/observations/batch` | `{ "ids": [...], "project": ..., "countAccess": false, "limit": ... }` | `[...]` or `{ "observations": [...] }` |
| Save | `POST /api/memory/save` | `{ "text": ..., "project": ..., "title": ..., "metadata": ... }` (opt-in only) | `{ "status": "saved", ... }` |

## 2. Local Stdio MCP (`claude-mem@17.18.1`)

Local SQLite/FTS5 MCP reads require zero LLM API keys:

```json
{
  "mcpServers": {
    "claude-mem": {
      "command": "npx",
      "args": ["-y", "claude-mem@17.18.1", "mcp"]
    }
  }
}
```

Requirements: Node `^20.19.0 || >=22.12.0` and Bun `>=1.2.16`. Run `npx claude-mem@17.18.1 install` once to initialize local hooks and the background worker.

## 3. Hosted Streamable-HTTP MCP (`https://cmem.ai/api/mcp`)

For remote MCP clients supporting OAuth 2.1 PKCE + RFC 7591 Dynamic Client Registration (`https://cmem.ai/oauth/register`):

```json
{
  "mcpServers": {
    "claude-mem-cloud": {
      "type": "http",
      "url": "https://cmem.ai/api/mcp"
    }
  }
}
```

No static API keys are issued for `cmem.ai`; clients authenticate via OAuth 2.1 PKCE.
