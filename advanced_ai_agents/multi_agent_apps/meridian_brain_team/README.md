# Meridian — Brain + Six-Seat Coding Team

Ask. Build. Remember. A second brain (chat + notes-to-wiki with contradiction
flags) and a six-seat coding team (Planner, Builder, Speed, Fact-check, Writer,
Reviewer — each seat reads the previous seats' output) in one small app.

Bring your own key: any OpenAI-compatible endpoint works, including free-key
providers and a local Ollama server. Live hosted version:
https://meridian-slm-e395.vercel.app/ · Full project:
https://github.com/meridian-network-33/meridian

Honest note: Meridian's pay-per-answer voucher tab is an off-chain core
(signed receipts, hash-chained ledger) in the main repo; the on-chain
SOL/USDC settlement program is not deployed yet.

## Setup

```bash
cd advanced_ai_agents/multi_agent_apps/meridian_brain_team
uv sync
cp .env.example .env   # add your key; never commit .env
```

## Run

```bash
uv run python -m meridian_brain_team team "Build a CLI that renames photos by date"
uv run python -m meridian_brain_team brain "What did my notes say about vouchers?" --notes notes/
uv run python -m meridian_brain_team wiki notes/   # flag contradictions across notes
```

No key? `--offline` runs deterministic stub seats so you can see the loop:

```bash
uv run python -m meridian_brain_team team "demo task" --offline
```

## Tests

```bash
uv run pytest -q   # offline, mocked model boundary
```

## How it works

- `seats.py` — six seat definitions and the chained run loop (bounded steps).
- `brain.py` — note ingestion, claim extraction, contradiction detection.
- `client.py` — OpenAI-compatible chat client; model IDs from env vars.
