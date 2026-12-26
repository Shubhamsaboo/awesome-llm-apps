# SparkRay Multimodal Studio Agent

A budget-guarded Python agent that plans a multimodal launch kit (hero image + narration voiceover), checks free pre-flight USD quotes across every planned asset via [SparkRay](https://sparkray.ai), enforces an exact `Decimal` USD spend cap before spending anything, and executes idempotent async media tasks using the official `sparkray` Python SDK.

## Features

- **Free pre-flight USD quotes (`--dry-run` default)**: calls `POST /api/v1/jobs/quote` for every planned asset and reports exact `Decimal` USD expected and worst-case totals before creating any paid task.
- **Aggregate USD budget guard**: fails closed (`SparkRayBudgetExceededError`) before submitting a single task if total worst-case spend exceeds `--max-cost-usd`.
- **Safe task execution (`--execute`)**: pins `expectedCost` to each quoted amount, attaches a unique `Idempotency-Key` per task, handles `review_pending` polling cleanly, and outputs a reproducible JSON manifest.
- **Env-configurable models**: override `SPARKRAY_IMAGE_MODEL`, `SPARKRAY_AUDIO_MODEL`, and `SPARKRAY_MAX_COST_USD` via environment variables.

## Setup

```bash
cd starter_ai_agents/sparkray_multimodal_studio_agent
cp .env.example .env
# Edit .env and set SPARKRAY_API_KEY
uv sync --extra dev
```

## Usage

### 1. Free USD Quote Dry-Run (default — $0 spend)

```bash
export SPARKRAY_API_KEY="sk-sr-..."
uv run python agent.py "Matte graphite mechanical keyboard launch" --max-cost-usd 0.25
```

### 2. Execute Guarded Multimodal Pipeline (paid, capped at `--max-cost-usd`)

```bash
uv run python agent.py "Matte graphite mechanical keyboard launch" \
  --max-cost-usd 0.25 \
  --execute \
  --manifest-out output/manifest.json
```

Add `--image-only` to generate only the hero visual.

## Run Offline Tests

Deterministic unit tests run against a local mock HTTP server — no API key required:

```bash
uv run pytest -v
```

## Links

- SparkRay Documentation: [https://sparkray.ai/docs](https://sparkray.ai/docs)
- Python SDK: [sparkray-ai/sparkray-python](https://github.com/sparkray-ai/sparkray-python)
