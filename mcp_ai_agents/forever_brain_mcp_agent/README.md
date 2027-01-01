# Forever Brain MCP Agent

A local-first MCP stdio client example that connects to a [`forever-brain-mcp`](https://pypi.org/project/forever-brain-mcp/) server over the Model Context Protocol (`mcp.ClientSession` + `stdio_client`) for structured, bi-temporal agent memory.

## What It Demonstrates

Every memory operation runs over MCP JSON-RPC against a `forever-brain-mcp` stdio server subprocess:

1. **Bi-Temporal Supersession (`brain_remember` -> `brain_correct` -> `brain_trace`):** Updating a fact hides the superseded version from default recall while keeping the full revision lineage.
2. **Point-in-Time Recall (`brain_recall` with `as_of`):** Queries the vault at an earlier server-recorded timestamp without returning later revisions.
3. **Shared-Ring Airlock (`scope="crew"`):** Rejects writes containing synthetic API key patterns into the shared crew vault and confirms nothing leaked into shared recall.
4. **Reversible Compaction (`steward_preview` -> `steward_apply` -> `steward_undo`):** Previews eligible records, compacts with a plan hash lock, and verifies that undo restores the exact archived record IDs and zeroes cold storage.

## Architecture

```text
  forever_brain_mcp_agent.py (MCP ClientSession)
        │
        ├── MCP JSON-RPC over stdio (StdioServerParameters)
        │       └── forever-brain-mcp server (private + shared crew rings)
        │             • brain_remember / brain_correct / brain_recall
        │             • brain_trace / brain_health
        │             • steward_preview / steward_apply / steward_undo
        │
        └── Optional LLM Q&A (OpenAI-compatible endpoint via .env)
              Disabled automatically when --offline-demo is set
```

## Setup

Requires Python `>=3.11` and [`uv`](https://docs.astral.sh/uv/).

```bash
cd mcp_ai_agents/forever_brain_mcp_agent
uv sync
```

## Run

### 1. Offline MCP Demo (Zero API Keys, Zero Network Calls)

```bash
uv run python forever_brain_mcp_agent.py --offline-demo
```

You can also combine `--offline-demo` with `--ask` to query recalled MCP records locally without making any HTTP request:

```bash
uv run python forever_brain_mcp_agent.py --offline-demo --ask "What is the current gateway port?"
```

### 2. Optional Live LLM Q&A (Local or Cloud OpenAI-Compatible Endpoint)

```bash
cp .env.example .env
# Edit LLM_BASE_URL, LLM_MODEL, and LLM_API_KEY in .env
uv run python forever_brain_mcp_agent.py --ask "What is the current gateway port?"
uv run python forever_brain_mcp_agent.py --ask "What was the gateway port earlier?" --as-of "2026-06-21T12:00:00Z"
```

## Tests

```bash
uv run --extra dev pytest -v
# or stdlib unittest:
uv run python -m unittest discover -s . -p "test_*.py" -v
```
