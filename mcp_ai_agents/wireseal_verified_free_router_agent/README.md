# Wireseal Verified Free AI Router & MCP Inspector

Route prompts through zero-card `$0.00` AI provider pools with automatic `402`/`429` failover (`:never-stop`), RAM-only secret scrubbing (`:redact`), fail-closed Zero-Data-Retention (`:zdr`), Streamable HTTP MCP tool discovery, and offline Ed25519 receipt verification using [Wireseal](https://github.com/arshiaxbt/wireseal).

## Quickstart

### 1. Discover Live MCP Tools (No API Key Required)

```bash
cd mcp_ai_agents/wireseal_verified_free_router_agent
python3 wireseal_agent.py --discover
```

### 2. Run a Verified Zero-Cost Prompt

1. Copy `.env.example` to `.env` and set `WIRESEAL_API_KEY` (mint a free key at [wireseal.dev/keys](https://wireseal.dev/keys)).
2. Optionally install `cryptography` for offline Ed25519 signature verification:

```bash
uv sync --extra verify
# or: pip install cryptography
export WIRESEAL_API_KEY="wsl_live_your_key_here"
python3 wireseal_agent.py --prompt "Explain RFC 6962 Merkle transparency logs in two sentences." --zdr
```

## Run Offline Unit Tests

```bash
python3 -m unittest discover -s mcp_ai_agents/wireseal_verified_free_router_agent -v
```
