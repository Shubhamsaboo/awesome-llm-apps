# Inference.net Coding and Security Review Agent

A self-contained, zero-dependency Python CLI starter agent that reviews source files using hosted open-weight models on [Inference.net](https://inference.net).

## Features

- Works with both Inference.net's OpenAI-compatible Chat Completions endpoint (`https://api.inference.net/v1`) and native Anthropic Messages endpoint (`https://api.inference.net/v1/messages`).
- Uses a stable system prompt prefix to take advantage of automatic prompt caching (up to 90% savings on cached input tokens) and reports cached token counts per run.
- Zero Data Retention (ZDR) enabled by default on Inference.net.
- Env-configurable model IDs with verified live defaults from [https://inference.net/models.json](https://inference.net/models.json).

## Verified Live Models

| Model ID | Context Window | Typical Role |
| --- | --- | --- |
| `moonshotai/kimi-k3.1-pro` | 1,048,576 | General coding, architecture, and long-context review |
| `kimi-k3.1-pro-cyber` | 1,048,576 | Security audits and vulnerability triage |
| `deepseek-v4.1-flash` | 1,040,000 | High-speed, low-cost code review and triage |
| `deepseek-v4.1-flash-1017-cyber` | 1,040,000 | Fast cybersecurity and threat analysis |
| `glm-5.3` | 1,048,576 | Balanced reasoning and tool workflows |

## Setup

1. Copy `.env.example` to `.env` and set your `INFERENCE_API_KEY`:

```bash
cp .env.example .env
```

2. Export the variables and run a code review:

```bash
export INFERENCE_API_KEY=your-inference-api-key
export INFERENCE_MODEL=moonshotai/kimi-k3.1-pro
uv run python agent.py path/to/file.py --task "Audit for auth bugs and edge cases"
```

To use the native Anthropic Messages endpoint instead:

```bash
export INFERENCE_API_MODE=anthropic
export INFERENCE_BASE_URL=https://api.inference.net
export INFERENCE_MODEL=kimi-k3.1-pro-cyber
uv run python agent.py path/to/file.py
```

## Offline Unit Tests

```bash
python3 -m unittest discover -s tests -v
# or with pytest:
pytest -v
```
