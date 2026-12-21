---
name: bebee-jobs-salaries
description: Benchmarks global salaries (p10, p25, p50, p75, p90), compares city purchasing power and cost of living, checks skill salary premiums, and builds job search links across 99 countries using the read-only public beBee MCP endpoint (no API key required). Use when the user asks about salary benchmarks, compensation bands, take-home pay, relocation purchasing power, cost-of-living salary comparisons, skill pay premiums, or international job market pay data. Do not use for writing code, auditing git diffs, reviewing documents, or inventing compensation figures for uncovered markets.
license: Apache-2.0
compatibility: Python 3.9+ stdlib only. Makes read-only HTTPS POST calls to https://bebee.com/mcp when invoked live (supports --fixture for offline runs). No API key, credentials, or filesystem writes required.
metadata:
  author: jcamara-oink
  version: "1.0.0"
  source: https://github.com/jcamara-oink/bebee-mcp-docs
---

# beBee Jobs & Salaries

Query aggregate global salary benchmarks, city cost-of-living comparisons, skill premiums, and job search deep-links across 99 portal markets via beBee's public read-only Streamable HTTP MCP server (`https://bebee.com/mcp`).

## Quick Workflow

1. **Validate inputs first**: confirm the 2-letter ISO country code (`us`, `es`, `pt`, `de`, `fr`, `gb`, `mx`, `br`, etc.), target occupation title, and optional city name.
2. **Run the bundled helper script** (`scripts/bebee_mcp.py`) — stdlib-only Python 3, bounded timeout, read-only `POST` to `https://bebee.com/mcp` only:
   - Salary benchmark: `python3 scripts/bebee_mcp.py salary --country es --occupation "Software Engineer" --city Madrid`
   - Skill salary premium: `python3 scripts/bebee_mcp.py skill --skill "Cloud Security"`
   - Job search link: `python3 scripts/bebee_mcp.py jobs --country us --query "Data Engineer"`
   - Inspect live MCP tool catalog: `python3 scripts/bebee_mcp.py list-tools`
3. **Report honestly**:
   - Always label results with currency, pay period (annual), basis (gross vs. illustrative net), and modeled-benchmark disclosure.
   - If the response indicates a missing occupation, city, or country, report `N/A` — never interpolate or fabricate a salary figure.
   - Include canonical source links and `CC BY 4.0` attribution when quoting open aggregate benchmarks.

## Network & Privacy Disclosure

- Live mode sends a read-only HTTPS `POST` solely to `https://bebee.com/mcp` with no API keys, cookies, or personal identifiers.
- Offline testing mode (`--fixture <json-file>`) performs zero network calls.
- Full endpoint list and tool catalog live in [references/endpoints.md](references/endpoints.md).

## Safety Rules

- Never send resumes, emails, phone numbers, or other personally identifiable information in MCP query arguments.
- Never present illustrative take-home pay estimates as statutory tax or legal advice.
- Do not override the remote endpoint URL; `scripts/bebee_mcp.py` pins `https://bebee.com/mcp`.
