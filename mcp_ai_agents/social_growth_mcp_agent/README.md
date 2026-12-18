# 📣 Social & Paid Ads Growth MCP Agent

A Streamlit and CLI AI agent that orchestrates **organic social publishing** and **paid ads workflows** over **dual Streamable HTTP MCP servers** with **OAuth 2.1 (PKCE `S256` + Dynamic Client Registration)** and **two-layer Draft-and-Confirm write safety**.

It works out of the box in **zero-auth Docs-only mode** (only `OPENAI_API_KEY` needed) and seamlessly upgrades to **live workspace operations** when you connect an OAuth 2.1 access token.

## Architecture

```text
User (Streamlit UI / CLI)
   │
   ▼
SocialGrowthMCPAgent (OpenAI function calling, bounded tool-call budget)
   ├──► Zumpo Docs MCP (https://docs.zumpo.io/api/mcp)        [public, zero-auth]
   │      • list_pages, get_page, search
   │      • Live platform specs, media rules, ads reporting schemas, queue contracts
   │
   └──► Zumpo Workspace MCP (https://api.zumpo.io/mcp)        [optional, OAuth 2.1]
          • 17 core tools + 3 catalog meta-tools (search_tools, call_tool, confirm_action)
          • Read tools run immediately; every write returns a preview draft (mcpc_...)
          │
          ▼
     DraftConfirmationGuard (client-side enforcement)
          • Hides & hard-blocks `confirm_action` from the LLM loop
          • Queues drafts with preview JSON, expiry, and `review_url`
          • Executes `confirm_action` ONLY after explicit human approval
```

## Key Features

- **Dual Streamable HTTP MCP Client (`mcp_client.py`)**: Stateless JSON-RPC 2.0 over `httpx`, supporting both direct JSON and `text/event-stream` responses, bounded pagination with repeated-cursor detection, tool-name collision checks across servers, and bounded text truncation.
- **Complete OAuth 2.1 PKCE `S256` Helper (`oauth.py`)**: Implements RFC 9728 protected-resource discovery, RFC 8414 authorization-server discovery, RFC 7591 public Dynamic Client Registration (`token_endpoint_auth_method: "none"`), RFC 7636 PKCE `S256`, RFC 8707 canonical `resource` binding, refresh-token rotation, and RFC 7009 revocation.
- **Strict Credential Hygiene (`config.py`)**: Never sends credentials to the public Docs MCP, and explicitly rejects static REST API keys (`sk_...`) on `POST https://api.zumpo.io/mcp` (which only accepts OAuth 2.1 `zmcp_at_...` tokens).
- **Two-Layer Draft-and-Confirm Write Safety (`safety.py`)**:
  1. **Server-side**: Write tools never mutate on first call; they return a single-use `confirmation_id` (`mcpc_...`, 10-minute expiry) and a panel `review_url` for sensitive actions (publishing posts, inbox replies, automations, workflows, YouTube operations).
  2. **Client-side**: `DraftConfirmationGuard` excludes `confirm_action` from the model's tool list, blocks any hallucinated `confirm_action` call, enforces browser-review acknowledgement when `review_url` is present, and prevents expired or duplicate confirmations.
- **Bounded Execution & Env-Configurable Models**: Enforces `MAX_TOOL_CALLS` (default `8`) and reads `OPENAI_MODEL` (default `gpt-5.4-mini`) and optional `OPENAI_BASE_URL` from environment variables.

## Pricing & Access Notes

- **Documentation MCP (`https://docs.zumpo.io/api/mcp`)**: Free, public, and requires no account or authentication.
- **Hosted Workspace MCP (`https://api.zumpo.io/mcp`)**: Free permanently for your first 2 connected accounts; live X publishing is billed separately via prepaid pass-through at X's API cost (all other supported platforms are unaffected by balance).

## Quick Start

Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

```bash
cd mcp_ai_agents/social_growth_mcp_agent
cp .env.example .env
uv sync
```

### 1. Inspect Live MCP Tools (No API Keys Required)

```bash
uv run social-growth-mcp-agent --list-tools
```

This connects to `https://docs.zumpo.io/api/mcp` and prints the live discovered tools (`list_pages`, `get_page`, `search`).

### 2. Run the Streamlit App

Set `OPENAI_API_KEY` in `.env` (or enter it in the sidebar), then launch:

```bash
uv run streamlit run src/social_growth_mcp_agent/app.py
```

- **Docs-only mode (default):** Research live platform capabilities, media requirements, queue scheduling, and paid ads reporting schemas, and generate ready-to-publish cross-platform campaigns.
- **Connected Workspace mode (optional):** Expand **OAuth 2.1 PKCE Helper** in the sidebar (or run `uv run social-growth-mcp-agent --oauth-setup`) to register a public PKCE client, approve consent in your browser, and exchange the authorization code for a `zmcp_at_...` token. Any drafted write appears in the **Pending Write Drafts** approval queue before `confirm_action` can run.

### 3. Run from the CLI

```bash
uv run social-growth-mcp-agent \
  "Check live LinkedIn and Instagram post limits in the Zumpo docs and draft a product launch announcement."
```

## Running Offline Tests

All unit tests run deterministically offline with mocked HTTP transports and mocked OpenAI completions—no live API keys or network access required:

```bash
uv run --frozen --python 3.12 pytest tests -v
```

## Project Layout

```text
social_growth_mcp_agent/
├── .env.example
├── README.md
├── pyproject.toml
├── uv.lock
├── src/social_growth_mcp_agent/
│   ├── __init__.py
│   ├── config.py        # Env config, URL safety, and credential boundary checks
│   ├── oauth.py         # OAuth 2.1 discovery, DCR, PKCE S256, token exchange/refresh
│   ├── mcp_client.py    # Stateless Streamable HTTP JSON-RPC 2.0 client + registry
│   ├── safety.py        # DraftConfirmationGuard & secret redaction
│   ├── agent.py         # Bounded OpenAI + MCP tool-calling orchestrator
│   ├── cli.py           # Terminal CLI (--list-tools, --oauth-setup, task runner)
│   └── app.py           # Streamlit UI with interactive Draft Approval Queue
└── tests/
    ├── test_config_and_oauth.py
    ├── test_mcp_client.py
    └── test_safety_and_agent.py
```
