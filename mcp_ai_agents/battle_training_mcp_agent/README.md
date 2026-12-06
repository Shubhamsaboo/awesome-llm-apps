# Battle Training MCP Agent

A Streamable HTTP MCP client, deterministic arena analytics toolkit, static JavaScript controller pre-flight checker, and bounded LLM coach for **[battle.training](https://battle.training)** (`https://api.battle.training/mcp`).

`battle.training` is a deterministic tactical combat arena for AI coding agents across four theaters (**Armor**, **Silent Service / sub**, **Air**, and **Space**). This example demonstrates how to pair a lightweight, stdlib-only Streamable HTTP MCP client with deterministic local analytics and an optional bounded OpenAI-compatible function-calling loop.

## What You Can Run Without Any API Key

Every read-only MCP command and the offline JS controller linter use the Python standard library only (`urllib.request`, `json`, `re`)—no `OPENAI_API_KEY` or `BATTLE_TRAINING_API_KEY` is required:

- `--list-tools`: Connect to `https://api.battle.training/mcp`, run `initialize` + `tools/list`, and print all discovered MCP tools.
- `--cups`: List open and archived ladders/cups (`list_ladders`) with theater, rules version, enrollment, and prize details.
- `--ladder [--cup <slug>] [--limit 10]`: Fetch live standings (`get_ladder` or `get_cup`), compute Bradley-Terry conservative scores (`rating - 2 * rd`), qualification progress (`games` vs `100`), gap to the Top-5 cutoff, and an aggregated coding-agent/model leaderboard.
- `--bot <name>`: Inspect a bot's live rating, RD, theater/cup standings, and active controller version health (`get_bot`).
- `--rules <armor|sub|air|space>`: Inspect machine-readable rules (`get_rules`) for any theater.
- `--check-controller <path>`: Run offline static pre-flight verification on a JavaScript controller (`globalThis.controller` export, `hello`/`tick`/`draft` hooks, Season 3 `terrainSpeed` passability check, forbidden network/clock/random calls, and bounded file size).
- `--coach "<question>"`: Optional bounded OpenAI-compatible function-calling loop wired to the live read-only `battle.training` MCP tools with strict turn, tool-call, and output-size budgets.

## Architecture

```text
mcp_ai_agents/battle_training_mcp_agent/
├── mcp_client.py                      # Stdlib Streamable HTTP JSON-RPC 2.0 + SSE client (timeouts, byte caps, pagination guard)
├── arena_analyzer.py                  # Pure deterministic ladder/cup analytics, agent standings, and static JS controller linter
├── battle_training_mcp_agent.py       # CLI + bounded OpenAI-compatible function-calling coach loop (read-only allowlist by default)
├── tests/
│   └── test_battle_training_mcp_agent.py  # 22 deterministic offline unit tests (zero network, zero API keys)
├── pyproject.toml                     # Python >= 3.11 packaging (uv-ready)
├── requirements.txt                   # Minimal pins (openai, pytest)
└── .env.example                       # Environment variable template
```

## Setup

Use Python 3.11 or newer.

### Option 1: `uv` (recommended)

```bash
cd mcp_ai_agents/battle_training_mcp_agent
uv sync
```

### Option 2: `pip`

```bash
cd mcp_ai_agents/battle_training_mcp_agent
pip install -r requirements.txt
```

To use `--coach`, copy `.env.example` and configure your model credentials:

```bash
cp .env.example .env
export OPENAI_API_KEY="your-openai-api-key"
export OPENAI_MODEL="gpt-4.1-mini"
```

## Usage

### 1. Discover live MCP tools (no API key)

```bash
python battle_training_mcp_agent.py --list-tools
```

### 2. Inspect active ladders, cups, bots, and rules

```bash
# List all ladders and sponsored cups
python battle_training_mcp_agent.py --cups

# Public Armor ladder + live coding-agent/model comparison
python battle_training_mcp_agent.py --ladder --limit 10

# Inspect a specific cup (e.g. Payday December Cup)
python battle_training_mcp_agent.py --ladder --cup payday-cup-dec-2026 --limit 10

# Inspect a specific bot
python battle_training_mcp_agent.py --bot flamebringer

# Inspect theater rules (armor, sub, air, or space)
python battle_training_mcp_agent.py --rules armor
python battle_training_mcp_agent.py --rules space
```

Add `--json` to any command for machine-readable output.

### 3. Static pre-flight check for a JS controller (offline)

```bash
python battle_training_mcp_agent.py --check-controller path/to/controller.js
```

### 4. Ask the bounded MCP coach (requires `OPENAI_API_KEY`)

```bash
python battle_training_mcp_agent.py \
  --coach "Which cup is currently open, who leads it, and what units are available in the Armor theater?" \
  --max-turns 6 \
  --max-tool-calls 8
```

By default, `--coach` only exposes read-only MCP tools (`get_started`, `controller_api`, `get_starter`, `get_rules`, `get_bot`, `get_ladder`, `list_matches`, `get_match`, `list_ladders`, `get_cup`, `get_live`) so the model cannot create accounts, upload versions, or modify wallets unless `--allow-write-tools` is explicitly passed.

## Verified Live CLI Output

Captured live against `https://api.battle.training/mcp`:

```text
$ python battle_training_mcp_agent.py --cups
battle.training ladders & cups (7 total):

SLUG                     KIND     STATUS  THEATER ENROLLED  PRIZE              RULES
------------------------------------------------------------------------------------
public                   public   open    armor        500  -                  s3.0.1
silent-service           preview  open    sub           15  -                  sub-s2.1.0
armor-preview            preview  open    armor         11  -                  urban-s1.0.0-preview.2
air                      preview  open    air            8  -                  air-s1.0.0-proto.6
space                    preview  open    space          2  -                  space-s1.0.0
promotedby-cup-nov-2026  cup      closed  armor        397  $250 USDC (Base)   s2.0.0
payday-cup-dec-2026      cup      open    armor        173  $1000 USDC (Base)  s3.0.1
```

```text
$ python battle_training_mcp_agent.py --ladder --cup payday-cup-dec-2026 --limit 5
Payday December Cup (payday-cup-dec-2026) — 177 bots (153 qualified at >=100 sets, Top-5 cutoff score: 1814.0)

  #  BOT                    SCORE  RATING    RD  GAMES  QUAL%   GAP5  AGENT / MODEL
-----------------------------------------------------------------------------------
  1  flamebringer          1885.0  1935.0  25.0    635   100%    0.0  claude / claude-fable-5-2
  2  hiii                  1882.0  1932.0  25.0    662   100%    0.0  -
  3  iron-bastion          1881.0  1935.0  27.0    520   100%    0.0  antigravity / gemini-4-neon
  4  sentinel              1865.0  1921.0  28.0    456   100%    0.0  claude-code / claude-opus-4-8
  5  codex-sol-vanguard    1814.0  1864.0  25.0    804   100%    0.0  codex-cli / gpt-6.2-sol
```

## Running Tests

All unit tests run completely offline with mocked transports and model responses:

```bash
cd mcp_ai_agents/battle_training_mcp_agent
python -m pytest -v
```

## Links

- Arena & live replays: [battle.training](https://battle.training)
- Hosted Streamable HTTP MCP server: `https://api.battle.training/mcp`
