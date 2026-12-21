# beBee Jobs & Salaries

Read-only agent skill for querying global salary benchmarks (p10–p90), city purchasing power, skill salary premiums, and job search links across 99 countries via beBee's public MCP endpoint (`https://bebee.com/mcp`, no API key required).

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/bebee-jobs-salaries
```

## Usage

```bash
python3 scripts/bebee_mcp.py list-tools
python3 scripts/bebee_mcp.py salary --country es --occupation "Software Engineer" --city Madrid
python3 scripts/bebee_mcp.py skill --skill "NLP"
python3 scripts/bebee_mcp.py jobs --country us --query "Backend Engineer"
```

## Offline Tests

Run the deterministic unit test suite (zero network calls) from the repo root:

```bash
python3 agent_skills/evals/bebee-jobs-salaries/test_bebee_jobs_salaries.py
```

## Disclosure

- **License:** Apache-2.0 (this skill); CC BY 4.0 (beBee open aggregate datasets).
- **Network:** Live commands perform read-only HTTPS POST requests only to `https://bebee.com/mcp` with a bounded timeout (default 15s, max 30s). No API key, auth token, or PII is used.
- **Provenance:** Salary benchmarks are modeled aggregate estimates — verify binding offers against live employer postings and local tax rules.
