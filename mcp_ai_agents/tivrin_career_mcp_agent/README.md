# Tivrin Career & Global Job Market Intelligence Agent (MCP)

Query live open roles, visa sponsorship opportunities, employer-stated salary benchmarks, and role demand across **465,000+ open jobs**, **34,000+ employers**, and **21 global markets** using Tivrin's hosted zero-auth Streamable HTTP MCP server (`https://tivrin.com/mcp/public`) and OpenAI function calling.

## What this app demonstrates

1. **Zero-key MCP tool execution** (`--list-tools`, `--search`, `--job-id`, `--salary`, `--fields`, `--salary-guide`, `--candidate-demand`) using the official Python `mcp` Streamable HTTP client with **no OpenAI API key required**.
2. **Bounded AI career agent loop** that discovers all 7 live MCP tools at runtime, converts their JSON Schemas to OpenAI function definitions, validates tool arguments before network calls, caps `max_tool_calls`, and grounds answers strictly in returned job/salary records.
3. **Deterministic offline unit tests** (`pytest -v`) mocking both MCP and OpenAI boundaries so contributors can test locally with zero API keys.

## Live MCP Tools Exposed by `https://tivrin.com/mcp/public`

| Tool | Purpose | Auth Needed |
| :--- | :--- | :--- |
| `search_jobs` | Filter open roles by query, country (`IN`, `US`, `GB`, `DE`, `AE`, `SG`, `REMOTE`, etc.), city, remote, experience, and `visa_sponsored` | None |
| `get_job` | Full job description, requirements, pay, employer info, and direct apply destination by `job_id` | None |
| `list_fields` | Browse job fields/categories with current open counts | None |
| `salary_for_role` | Employer-stated median and IQR compensation for a role and country/city | None |
| `get_market_salary_guide` | Weekly market pay percentiles by field, experience, and city | None |
| `preview_candidate_demand` | Aggregate talent supply counts for recruiters by role, skills, and market | None |
| `draft_job_post_link` | Generate a structured job brief and pre-filled posting link | None |

## Setup

Use Python 3.11 or newer:

```bash
cd mcp_ai_agents/tivrin_career_mcp_agent

# Using uv (recommended)
uv sync

# Or using pip
pip install -r requirements.txt
cp .env.example .env
```

## Quick Start (No OpenAI Key Needed)

Discover all 7 live tools and query real jobs/salaries directly over MCP:

```bash
python tivrin_career_mcp_agent.py --list-tools

python tivrin_career_mcp_agent.py \
  --search "python backend engineer" \
  --country DE \
  --visa-sponsored \
  --limit 5

python tivrin_career_mcp_agent.py \
  --salary "Data Engineer" \
  --country SG \
  --currency SGD
```

## Run Full OpenAI Agent Mode

Export `OPENAI_API_KEY` (and optionally override `OPENAI_MODEL` from `.env.example`, default `gpt-4o-mini`):

```bash
export OPENAI_API_KEY="your-openai-api-key"

python tivrin_career_mcp_agent.py \
  "Find 5 remote or visa-sponsored ML Engineer roles in Germany or UK and summarize the employer-stated salary benchmark for ML Engineer in London."
```

## Run Offline Tests

```bash
pytest -v
```
