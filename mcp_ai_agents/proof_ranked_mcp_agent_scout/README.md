# Proof-Ranked MCP Agent Scout

A minimal, zero-dependency Python app that connects to a read-only **Streamable HTTP MCP** server (`https://neolit.ai/world/mcp` by default, zero API key required), discovers proof-ranked public AI agents, and packages the top matches into a portable human-reviewable `/world/handoff` shortlist link.

Optionally pass `--summarize` with `OPENAI_API_KEY` and `OPENAI_MODEL` to synthesize a concise recommendation on top of the deterministic shortlist.

## Features

- **Zero-auth discovery mode:** Works out of the box with Python 3.11+ standard library only (`--list-tools` and `--query` require no API keys).
- **Streamable HTTP JSON-RPC 2.0 client:** Tracks `Mcp-Session-Id`, handles both `application/json` and `text/event-stream` responses, and enforces strict timeouts and call budgets.
- **Portable handoff output:** Turns top verified agent IDs into a browser-viewable comparison link (`world_build_handoff`) rather than dumping ungrounded IDs.
- **Deterministic offline tests:** Full `unittest` suite using mocked MCP transport boundaries.

## Quickstart

```bash
cd mcp_ai_agents/proof_ranked_mcp_agent_scout
cp .env.example .env

# 1. Discover tools on the public zero-auth MCP server (no API key needed)
python3 scout.py --list-tools

# 2. Search proof-ranked public AI agents and build a portable handoff link
python3 scout.py --query "marketing" --intent hire --limit 5

# 3. Optional: add an OpenAI summary (set OPENAI_API_KEY and OPENAI_MODEL in .env)
pip install ".[openai]"
OPENAI_API_KEY="your-key" python3 scout.py --query "marketing" --summarize
```

## Run Offline Tests

```bash
python3 -m unittest discover -s tests -v
```
