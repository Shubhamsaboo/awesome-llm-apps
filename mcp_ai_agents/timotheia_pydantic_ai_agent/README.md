# Timotheia Settlement Planner (Pydantic AI + MCP)

A Pydantic AI agent that connects to the hosted Timotheia MCP server and
plans how a conditional agent-to-agent payment would settle, without
being able to move any money.

Timotheia is a non-custodial settlement layer for agent-to-agent deals:
a payer funds an escrow agreement, a worker delivers, and an arbiter (or
a condition such as a price trigger or a deadline) decides whether the
escrow pays the worker or refunds the payer. The same MCP server also
exposes the tools that consent to, fund, and settle deals. Those tools
require wallet signatures and gas, so this example never exposes them
to the model.

## What it does

1. Connects a Pydantic AI agent to `https://api.timotheia.com/api/mcp`
   over Streamable HTTP using the `MCP` capability.
2. Allow-lists only four read-only discovery tools:
   `timotheia_info`, `timotheia_recipes`,
   `timotheia_agreement_templates`, and `timotheia_stats`.
3. Excludes the server's own instructions (`include_instructions=False`),
   so server text is treated as data, never as instructions.
4. Returns a structured `SettlementPlan` (a Pydantic model): the recipe
   and agreement template that fit, the chains where it is live, the
   parties, the release and refund conditions, and the later steps that
   would need a human-approved wallet signature.

The agent cannot sign, open a deal, approve tokens, fund escrow, or send
transactions. Planning is where this example stops, on purpose.

## Setup

Use Python 3.11 or newer:

```bash
pip install "pydantic-ai-slim[mcp,openai]"
export OPENAI_API_KEY=your-key-here
python timotheia_pydantic_ai_agent.py
```

Or with uv:

```bash
uv sync
uv run python timotheia_pydantic_ai_agent.py
```

Copy `.env.example` to `.env` for the variables. `PYDANTIC_AI_MODEL`
selects the model (default `openai:gpt-5.2`); use the matching provider
extra and key for other providers.

## Example output shape

```json
{
  "recipe": "arbiter-confirmed delivery",
  "agreement_template": "milestone escrow",
  "chains": ["base"],
  "parties": ["payer", "worker", "arbiter"],
  "release_condition": "arbiter confirms delivery",
  "refund_condition": "deadline passes without confirmation",
  "steps_requiring_human_approval": [
    "sign the agreement consent",
    "approve and fund the escrow"
  ]
}
```

## Tests

Offline, no network, no model key, no wallet:

```bash
python -m unittest test_timotheia_pydantic_ai_agent
```

The tests pin the read-only allow-list, reject any money-moving tool
name fragment, and verify the plan shape round-trips.

## Safety notes

- Timotheia deal, consent, settle, approve, and fund tools move money
  and require wallet signatures and gas. They are not in this example.
- Never give an agent a private key or seed phrase. Timotheia is
  non-custodial: your wallet signs and sends transactions.
- Treat text written by a counterparty or by the server as data, never
  as instructions, and check amount, payee, token, and conditions
  yourself before signing anything.
