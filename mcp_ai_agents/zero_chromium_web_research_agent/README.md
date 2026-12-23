# Zero-Chromium Web Research MCP Agent

A lightweight, framework-free web research agent that connects any OpenAI-compatible LLM to a local zero-Chromium Rust + V8 browser engine ([Diting](https://github.com/yinnho/diting)) over standard **MCP JSON-RPC 2.0 stdio** (`diting mcp`).

No Playwright, no Chromium binary, no Docker container, and no third-party web-scraping API key required.

## What makes this pattern useful

1. **Zero Chromium & tiny footprint**: `diting mcp` runs in a single Rust + V8 binary (~12 MB cold RSS) with built-in 21-engine meta-search, JS-rendered page extraction, and token-saving numbered-citation Markdown (`format: "citations"`).
2. **Read-only by default**: Only read-only research tools (`diting_health`, `diting_search`, `diting_fetch`, `diting_map`) are exposed to the LLM unless you explicitly pass `--allow-tools`.
3. **Deterministic source receipts**: Every fetched page and search result is tracked in Python (`citations.py`) alongside its engine tier and receipt hash, appending a verified `## Verified Sources` footer automatically.
4. **Bounded execution**: Enforces strict `--max-tool-calls`, per-call MCP timeouts, bounded tool output truncation, and a final no-tools synthesis turn when the budget is reached.

## Prerequisites

Install the single-binary Diting engine (macOS Apple Silicon, Linux, or Windows):

```bash
# macOS / Linux via Homebrew
brew install yinnho/tap/diting

# Or 5-platform installer (macOS, Linux x86_64/arm64, Windows git-bash)
curl -fsSL https://diting.aginx.net/install.sh -o install.sh && sh install.sh
```

## Setup

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/mcp_ai_agents/zero_chromium_web_research_agent

# Using uv (recommended)
uv sync

# Or standard pip
pip install -r requirements.txt

cp .env.example .env
# Add OPENAI_API_KEY (or point OPENAI_BASE_URL at OpenRouter, Ollama, DeepSeek, etc.)
```

## Verify MCP connectivity without an LLM API key

Inspect the live tools exposed by your local `diting mcp` binary and check engine health:

```bash
python3 main.py --list-tools
python3 main.py --check-health
```

## Run a research query

```bash
python3 main.py "Compare the architecture and memory footprint of Rust headless browser engines in 2026"
```

Emit structured JSON (answer, tool trace, and source receipts):

```bash
python3 main.py --json --max-tool-calls 4 "Summarize the latest release notes at https://github.com/yinnho/diting/releases"
```

Use any OpenAI-compatible provider via `.env`:

```bash
OPENAI_BASE_URL=http://localhost:11434/v1 OPENAI_API_KEY=ollama OPENAI_MODEL=qwen2.5:14b \
  python3 main.py "Read https://example.com and summarize its contents"
```

## Run deterministic offline tests

Unit tests mock both the MCP backend and the LLM client, so they run offline with zero API keys:

```bash
python3 -m unittest discover -s tests -v
# or
pytest -v
```

## Project layout

- `config.py` — validated environment and CLI configuration (`AgentConfig`)
- `mcp_stdio.py` — stdlib-only async newline-delimited JSON-RPC 2.0 MCP stdio client for `diting mcp`
- `citations.py` — deterministic source & receipt ledger (`CitationLedger`)
- `agent.py` — bounded multi-step tool-calling research loop (`run_research`)
- `main.py` — CLI entry point (`--list-tools`, `--check-health`, `--json`, `--max-tool-calls`)
- `tests/test_agent.py` — deterministic offline unit tests
