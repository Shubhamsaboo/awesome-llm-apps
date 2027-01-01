# Zero-Key Research MCP Agent

A lightweight, local-first research agent that speaks **Model Context Protocol (MCP) over `stdio`** to query 15 login-free scientific paper, code-registry, and standards sources without needing any search API keys — then synthesizes a concise report with **deterministic citation verification** so hallucinated URLs are caught automatically.

## How It Works

1. **Deterministic Query Planner (`plan_search`):** Classifies the question into `science`, `code`, or mixed sources, extracts relevance keywords, and clamps hard byte/result budgets.
2. **Local `stdio` MCP Client (`StdioMcpClient`):** Calls the local Rust MCP server [`laertes-search`](https://github.com/LaertesAI/laertes-search) (MIT) over JSON-RPC 2.0 `stdio` to search arXiv, OpenAlex, Semantic Scholar, Europe PMC, Crossref, Wikipedia, GitHub, crates.io, PyPI, MDN, IETF RFCs, and Hacker News with zero API keys and built-in HTML/prompt-injection cleanup.
3. **Model-Agnostic Synthesis:** Sends the byte-budgeted Markdown evidence to any OpenAI-compatible endpoint (local Ollama / llama.cpp / vLLM models such as `LaertesAI/Telemach-1.5B`, `Qwen2.5-Coder`, or cloud APIs) — or runs in `--search-only` mode with no LLM at all.
4. **Deterministic Citation Audit (`verify_citations`):** Verifies that every URL cited in the model's answer actually appeared in the retrieved MCP evidence and exits non-zero if any fabricated link slips through.

## Setup

### 1. Install the local MCP search server (MIT, zero API keys)

Download a prebuilt binary from [laertes-search Releases](https://github.com/LaertesAI/laertes-search/releases) or install with Cargo:

```sh
cargo install --git https://github.com/LaertesAI/laertes-search
```

### 2. Install Python dependencies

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
uv run python research_agent.py "GRPO compiler-verified code generation papers" --topic science
```

**Structured JSON output with citation verification report:**

```sh
uv run python research_agent.py "Model Context Protocol stdio framing" --topic code --json
```

## Run Offline Tests

All unit and `stdio` JSON-RPC integration tests run completely offline without network access or API keys:

```sh
uv run pytest
```
