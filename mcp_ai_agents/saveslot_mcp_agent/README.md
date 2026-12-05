# 🗄️ SaveSlot Shared Memory MCP Agent

Give any OpenAI-compatible AI agent a shared, local-first SQL database with version history, provenance, and explicit conflict handling via [SaveSlot](https://github.com/fluxvita/saveslot) over the Model Context Protocol (MCP).

Instead of keeping agent state trapped in one chat's vector store or flat markdown file, this example connects your Python agent to `saveslot mcp` over stdio so it can share structured tables (expenses, runs, tasks, notes) with Claude Code, Codex, Cursor, or any other MCP client on the same machine.

## Features

- **Real SQL + append-only history over MCP**: Exposes SaveSlot's `saveslot_*` tools (`saveslot_catalog`, `saveslot_query`, `saveslot_sql`, `saveslot_history`, `saveslot_sources`, `saveslot_write`, etc.) to any OpenAI-compatible model.
- **Model-agnostic**: Configure `OPENAI_MODEL` and optional `OPENAI_BASE_URL` (works with OpenAI, OpenRouter, or local Ollama endpoints).
- **Read-only safety mode**: Pass `--read-only` to hide and block all mutating SaveSlot tools (`saveslot_write`, `saveslot_resolve`, `saveslot_schema_draft`, `saveslot_delete`) before they reach the server.
- **Bounded execution**: Enforces per-tool timeouts, max tool-calling rounds, and output truncation.
- **Offline test suite**: Includes deterministic `pytest` unit tests with mocked MCP and LLM boundaries.

## Prerequisites

1. **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/)
2. **SaveSlot local service** (macOS or Linux with glibc, Node `>=24.22.1 <25` or `>=26.12.1`):

```bash
npm install -g @fluxvita/saveslot
saveslot setup
```

`saveslot setup` initializes the local database, starts the local service, and creates your first slot (for example, `health.runs` or `ledger.expenses`).

## Installation

```bash
cd mcp_ai_agents/saveslot_mcp_agent
cp .env.example .env
# Edit .env and set OPENAI_API_KEY (and optionally OPENAI_MODEL / OPENAI_BASE_URL)
uv sync
```

## Usage

### 1. Inspect available SaveSlot MCP tools

```bash
uv run saveslot-mcp-agent --list-tools
```

### 2. Run a single prompt

```bash
uv run saveslot-mcp-agent \
  --show-traces \
  -p "Show my available slots and summarize recent records."
```

### 3. Start an interactive session

```bash
uv run saveslot-mcp-agent --show-traces
```

Example prompts once connected:
- *"I ran 5 km this morning in 28 minutes, felt easy — log that run."*
- *"Query my total distance this month using SQL."*
- *"Show the history and original evidence for my latest record."*

### 4. Run in read-only mode (safe for analytics / auditing)

```bash
uv run saveslot-mcp-agent --read-only -p "List all tables and row counts."
```

## Running Tests (Offline)

The unit test suite mocks both the MCP session and the LLM client and requires no API keys or running SaveSlot daemon:

```bash
uv run pytest -v
```
