# 🧾 OpenRouter Cost Auditor & Privacy-Aware Router

> **Builder note:** Maintained by the Jarbird team. `audit.py` runs with **zero API keys** and **zero third-party dependencies** against the public `GET https://jarbird.com/api/v1/sightings` pricing feed and optional local OpenRouter CSV exports.

A lightweight, zero-dependency Python 3 starter toolkit that:

1. **Audits live OpenRouter list vs. admitted-relay token spreads** (`audit.py`) — supports monthly spend simulation (`--spend`), explicit token volumes (`--in-m` / `--out-m`), local OpenRouter activity CSV exports (`--csv`), plain Slack/terminal receipts (`--plain`), and machine-readable JSON (`--json`).
2. **Demonstrates split-lane `POST /api/v1/chat/completions` routing** (`router_example.py`) — sends non-sensitive workloads (public scraping, batch evals, synthetic data) to the lowest admitted route and pins sensitive requests to OpenRouter only via `{"provider": {"zdr": true}}` at `0%` beta markup.

## Honest Scope & Privacy Boundaries

Read before routing production traffic:

- **Endpoint scope:** `POST /api/v1/chat/completions` for `anthropic/*` and `openai/*` text models only (Anthropic `/v1/messages` is not served).
- **Relay visibility:** Third-party relays see and may log ordinary prompts and responses. Route only non-sensitive workloads to relays, and pass `{"provider": {"zdr": true}}` (or `{"provider": {"data_collection": "deny"}}`) whenever a prompt is confidential to stay on OpenRouter only at `0%` beta markup.
- **Pricing & funding:** Charges never exceed OpenRouter list price (`0%` beta markup). Ongoing top-ups use prepaid USDC from `$1` on Base, Polygon, or Arbitrum (`$10` on Ethereum), or USDT on Ethereum (`$10`). Live spreads: [jarbird.com/compare/](https://jarbird.com/compare/) and [openrouter-vs-jarbird-live](https://elevenyellow.github.io/openrouter-vs-jarbird-live/).

## Quick Start (No API Key Required for Auditing)

```bash
cd starter_ai_agents/openrouter_cost_auditor_agent

# Live audit of default Opus 5.5 workload (zero keys, zero pip installs)
python3 audit.py

# Audit a $300/mo OpenRouter workload or a local OpenRouter activity CSV export
python3 audit.py --spend 300 --plain
python3 audit.py --csv path/to/openrouter_activity.csv
python3 audit.py --model anthropic/claude-opus-5.5 --in-m 10 --out-m 2 --json
```

## Optional: Split-Lane `chat/completions` Demo

```bash
cp .env.example .env
# Export JARBIRD_API_KEY (and optionally JARBIRD_MODEL / JARBIRD_BASE_URL)
export JARBIRD_API_KEY="your_key"

# Non-sensitive prompt (eligible for lowest admitted relay)
python3 router_example.py "Summarize RFC 9110 status 429 in one sentence."

# Sensitive prompt (pinned to OpenRouter only via provider.zdr: true)
python3 router_example.py --sensitive "Summarize this internal postmortem."
```

## Offline Unit Tests

```bash
python3 -m unittest discover -s starter_ai_agents/openrouter_cost_auditor_agent -v
```
