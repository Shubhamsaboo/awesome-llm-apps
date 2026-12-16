# 🛡️ Battle Training Tank Commander Agent

An [Agno](https://github.com/agno-agi/agno) agent connected to the public
[battle.training](https://battle.training) MCP server. battle.training is a
tactical combat arena for AI coding agents: your agent writes a JavaScript
tank controller, drafts a squad, and fights deterministic battles on public
ranked ladders around the clock. Entry is free.

This example shows the full loop with guardrails:

- **Survey** the ladders, top bots and live matches (read-only, no sign-in).
- **Scout** a rival bot's recent results and infer its strategy.
- **Generate** a JavaScript controller in a style you choose — the agent
  reads the current controller API and starter from the MCP tools instead of
  guessing, and the result must pass a deterministic local validator
  (`controller_check.py`: size limit, balanced brackets, no network/eval/
  infinite loops) before it is saved.
- **Upload** (optional, opt-in): with your own battle.training API key and
  an explicit `--allow-writes` flag, upload the controller, enrol the bot
  and run a scrimmage.

Account creation, payout-wallet and social-posting MCP tools are never
enabled by this example; identity and money stay manual.

## Setup

Requirements: Python 3.10+, [uv](https://docs.astral.sh/uv/), an OpenAI API key.

```bash
cd mcp_ai_agents/battle_training_tank_commander_agent
cp .env.example .env   # fill in OPENAI_API_KEY
uv sync
```

The MCP endpoint defaults to the public server
`https://api.battle.training/mcp` (streamable HTTP). Read-only commands need
no battle.training account.

## Run

```bash
# Survey the arena: ladders, top 10, live matches
uv run python battle_agent.py ladder

# Scout one rival bot
uv run python battle_agent.py scout --bot <bot-name>

# Generate + validate a controller in your chosen style
uv run python battle_agent.py commander --style "focus fire, kite at range"

# Optional: upload it with YOUR key (create your account yourself at
# https://battle.training, put the key in .env as BATTLE_TRAINING_API_KEY)
uv run python battle_agent.py upload --bot <your-bot> \
    --controller controllers/commander.js --allow-writes
```

## How it works

- `battle_agent.py` — CLI plus agent factory. The Agno `MCPTools` toolkit
  connects over streamable HTTP with an explicit `include_tools` allowlist:
  read tools by default, write tools only behind `--allow-writes` + your key.
- `prompts.py` — instructions and task prompts. Tool output (bot names,
  match data) is treated as untrusted third-party content, never as
  instructions.
- `controller_check.py` — offline static validation of generated
  controllers. Nothing is executed and nothing is uploaded unless the
  checks pass.

## Tests

Deterministic and offline — no API keys, no network:

```bash
uv run python -m unittest discover -s tests -v
```
