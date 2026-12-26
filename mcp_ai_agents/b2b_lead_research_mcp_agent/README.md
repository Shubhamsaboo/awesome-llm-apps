# 🔍 B2B Lead & Technical Intelligence MCP Agent

A lightweight, framework-free Python AI agent that connects OpenAI function calling to a hosted **Streamable HTTP MCP server** for real-time B2B lead enrichment, Hacker News hiring intelligence, GitHub developer discovery, sitemap/changelog tracking, and open-source package benchmarking.

By default, it connects to the Official MCP Registry server [`io.github.chenzhiwei951/ai-agent-data-tools`](https://github.com/chenzhiwei951/ai-agent-data-tools-mcp) hosted on Apify MCP (`https://mcp.apify.com`), and can point to any compatible Streamable HTTP MCP server via `--server-url`.

## What This Agent Does

1. Connects to a remote Streamable HTTP MCP endpoint (with optional Bearer authentication).
2. Discovers available MCP tools dynamically via paginated `list_tools()`.
3. Converts compatible MCP tool schemas directly into OpenAI function-calling definitions.
4. Runs a bounded agent loop (`--max-tool-calls`) to research companies, hiring threads, GitHub repos, or package adoption.
5. Produces a clean Markdown (or JSON) research brief—optionally saved with `--output`.

## Included Research Presets

| Preset | What It Researches |
| :--- | :--- |
| `enrich-domain` | Enriches target company domains with tech stack, social profiles, and public contact pages |
| `hn-hiring` | Extracts remote / AI / engineering leads from Hacker News "Who is Hiring?" threads |
| `github-devs` | Discovers active GitHub maintainers and builders matching a keyword or language |
| `changelog-diff` | Monitors a competitor's sitemap, RSS feed, or docs changelog for recent launches |
| `oss-benchmark` | Benchmarks downloads, versions, and licenses across PyPI, npm, and Crates.io |

## Setup

Requires Python 3.11+:

```bash
pip install -r requirements.txt
export OPENAI_API_KEY="your-openai-api-key"
# Optional: required when connecting to hosted Apify MCP endpoints
export APIFY_TOKEN="your-apify-token"
```

## Usage

### 1. Discover Live MCP Tools (no `OPENAI_API_KEY` required)

```bash
python b2b_lead_research_mcp_agent.py --list-tools
```

### 2. Run a Preset Research Workflow

```bash
python b2b_lead_research_mcp_agent.py \
  --preset enrich-domain \
  --target "stripe.com, linear.app" \
  --output report.md
```

### 3. Run a Custom Multi-Tool Research Prompt

```bash
python b2b_lead_research_mcp_agent.py \
  --max-tool-calls 5 \
  "Find 5 active Python AI agent maintainers on GitHub and benchmark their latest PyPI packages."
```

### 4. Point to Any Compatible Streamable HTTP MCP Server

```bash
python b2b_lead_research_mcp_agent.py \
  --server-url https://your-mcp-server.example/mcp \
  --token-env MCP_AUTH_TOKEN \
  --model gpt-4o-mini \
  "Summarize the latest updates using the available MCP tools."
```

## Run Unit Tests

```bash
pytest -q
```

All unit tests run offline using mocked MCP sessions and OpenAI responses, verifying schema conversion, URL validation, budget enforcement, and end-to-end tool dispatch.

## Safety & Production Notes

- `--server-url` only permits `https://` URLs (plus `http://localhost` / `http://127.0.0.1` for local development) to prevent accidental plaintext credential leakage.
- Every tool call (including invalid or failed requests) counts toward `--max-tool-calls`, and oversized tool outputs are truncated before re-entering model context.
- Inspect unfamiliar MCP servers with `--list-tools` before granting tool access in automated workflows.
