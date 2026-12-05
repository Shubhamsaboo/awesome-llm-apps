# 🛡️ NullClear Web3 Pre-Sign Firewall MCP Agent

A lightweight, fail-closed pre-sign security firewall agent that connects to [NullClear's hosted Streamable HTTP MCP server](https://github.com/Nullclear-Protocol/nullclear) (`https://api.nullclear.dev/mcp`) to screen tokens, contracts, and raw transaction calldata across **7 chains** (`base`, `eth`, `arbitrum`, `optimism`, `polygon`, `bsc`, `solana`) before an autonomous agent signs or broadcasts.

## Why this architecture matters

Natural-language prompt rules ("don't sign drainer approvals") are not a security boundary. This example keeps input validation, fail-closed verdict enforcement, and bounded tool-output truncation in deterministic Python (`firewall_policy.py`), while using remote MCP for live on-chain simulation and forensics:

1. **Discover live tools** from `https://api.nullclear.dev/mcp` over Streamable HTTP (no local MCP server process required).
2. **Run deterministic zero-key checks** (`--scan-token` or `--guard`) that exit with code `0` (`ALLOW`/`WARN`) or `2` (`BLOCK`).
3. **Or run an OpenAI tool-calling loop** with an env-configurable `OPENAI_MODEL` and strict `--max-tool-calls` budget.

## Setup

Requires Python 3.11+:

```bash
cd mcp_ai_agents/nullclear_web3_firewall_mcp_agent
uv sync
# or: pip install -e .
cp .env.example .env
```

## Quickstart (Zero API Keys Required)

NullClear's hosted MCP endpoint includes a zero-key free tier (10 forensic requests/day/IP). You can discover tools and run deterministic checks without setting `OPENAI_API_KEY`:

### 1. Discover live NullClear MCP tools

```bash
python agent.py --list-tools
```

### 2. Scan a token on Base (USDC)

```bash
python agent.py --scan-token base 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913
```

### 3. Pre-sign guard on raw EVM calldata

```bash
python agent.py --guard base \
  --to 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913 \
  --data 0x095ea7b3000000000000000000000000dead00000000000000000000000000000000deadffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff
```

The deterministic policy evaluator exits with code `2` whenever NullClear returns `ABORT_DRAINER_APPROVAL`, `ABORT_CRITICAL_TRAP`, `ABORT_WILL_REVERT`, `CAUTION_HIGH_RISK` (unless `--allow-caution` is explicitly passed), or a malformed/missing verdict (fail-closed).

## Natural-Language Agent Mode

Set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`, default `gpt-4o-mini`) in `.env`:

```bash
python agent.py --max-tool-calls 4 \
  "Audit Base token 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913 and tell me whether an agent can interact with it safely."
```

## Offline Verification

All policy checks, address/calldata validators, SSE/JSON MCP parsing, and the bounded OpenAI tool loop are covered by deterministic offline tests (no network or API keys needed):

```bash
python -m unittest discover -s tests -v
```

## Scope & Safety

- **Fail-closed defaults:** Missing, unknown, or `CAUTION_HIGH_RISK` verdicts default to `BLOCK`.
- **No key handling:** This agent never holds wallet private keys or signs transactions—it acts strictly as a pre-sign verification gate.
- **Rate limits:** Hosted `https://api.nullclear.dev/mcp` provides 10 free requests/day/IP; set `NULLCLEAR_API_KEY` with a NullClear Prepaid Pass for higher volume.
