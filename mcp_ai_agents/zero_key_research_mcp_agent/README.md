# Zero-Key Research MCP Agent

A lightweight, stdlib-only Python research agent that connects to any **Model Context Protocol (MCP) server over `stdio`** exposing a search tool, collects byte-budgeted Markdown evidence, optionally synthesizes an answer via any OpenAI-compatible model endpoint, and runs **deterministic citation verification** to flag fabricated or missing source links.

## How It Works

1. **Deterministic Query Planner (`plan_search`):** Classifies the question into `science`, `code`, or mixed sources, extracts relevance keywords, and clamps hard byte/result budgets.
2. **Bounded `stdio` MCP Client (`StdioMcpClient`):** Speaks JSON-RPC 2.0 over `stdio` with enforced per-request deadlines (`timeout_seconds`), asynchronous bounded `stderr` draining (preventing pipe deadlocks on verbose servers), and guaranteed child-process cleanup even when `initialize()` fails.
3. **Model-Agnostic Synthesis:** Sends the byte-budgeted Markdown evidence to any OpenAI-compatible endpoint (Ollama, vLLM, llama.cpp, or cloud APIs such as `qwen2.5-coder:7b` or `gpt-4o-mini`) — or runs in `--search-only` mode without an LLM.
4. **Deterministic Citation Audit (`verify_citations`):** Extracts HTTP(S) URLs (preserving balanced parentheses such as Wikipedia links) as well as scheme-less URLs (`www.example.com`, `example.com/path`, Markdown link targets), requires at least one verified evidence URL, and exits with code `2` in both text and `--json` modes if any citation is unverified or if the answer omits citations altogether.

## Setup

### 1. Configure a local `stdio` MCP search server

The agent works with **any** local `stdio` MCP server implementing a `search` tool (configure via `MCP_SEARCH_CMD` in `.env`).

For a login-free academic/code/standards search server, you can install [`laertes-search`](https://github.com/LaertesAI/laertes-search) (MIT, Rust) from source via Cargo *(disclosure: `laertes-search` is maintained by the contributor of this example)*:

```sh
cargo install --git https://github.com/LaertesAI/laertes-search
```

Or point `MCP_SEARCH_CMD` to any other compatible `stdio` MCP search server command.

### 2. Install Python environment

```sh
cd mcp_ai_agents/zero_key_research_mcp_agent
cp .env.example .env
uv sync
```

## Usage

**Search-only mode (no LLM or API keys required):**

```sh
uv run python research_agent.py "Rust async runtime HTTP/2 RFC 9113" --search-only
```

**Full synthesis with a local or cloud OpenAI-compatible model:**

```sh
export OPENAI_BASE_URL=http://127.0.0.1:11434/v1
export OPENAI_MODEL=qwen2.5-coder:7b
uv run python research_agent.py "compiler-verified code generation papers" --topic science
```

**Structured JSON output with citation verification report:**

```sh
uv run python research_agent.py "Model Context Protocol stdio framing" --topic code --json
```

Exit codes:
- `0`: Completed successfully (and citation audit passed when synthesis is enabled).
- `2`: Citation audit failed (unverified URL detected or zero citations in synthesized answer), in both plain text and `--json` modes.

## Run Offline Tests

All unit, subprocess lifecycle, timeout, stderr-drain, and citation-audit tests run completely offline without network access, external binaries, or API keys:

```sh
uv run pytest
```
