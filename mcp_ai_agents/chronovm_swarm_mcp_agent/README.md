# MicroVM Swarm Sandbox MCP Agent

Connect a bounded, stdlib-only OpenAI function-calling loop (or zero-signup CLI) to a hosted Streamable HTTP MCP server ([ChronoVM](https://chronovm.com/docs/mcp), `https://chronovm.com/mcp`) for fuel-metered Tier 0 Wasm execution and bare-metal Linux 6.12 KVM microVM agent swarms.

## What This Demonstrates

- **Zero-dependency Streamable HTTP MCP client** (`urllib.request`, supports both JSON and SSE responses, enforces HTTPS except on `localhost`).
- **Zero-signup discovery & execution**: `--list-tools` and `--demo` call live read-only MCP tools (`playground_wasm_erp`, `playground_swarm_merge`, `agent_swarm_cost_calculator`) with no account or API key.
- **Bounded OpenAI function-calling loop**: converts discovered MCP tool schemas to OpenAI tools, caps tool calls (`--max-tool-calls`, default `6`), and truncates oversized tool outputs.
- **Deterministic offline unit tests**: mocked MCP + OpenAI transports pass with zero network calls.

## Setup

Requires Python 3.11+ (uses only the standard library; works with `uv` or plain `python3`):

```bash
cp .env.example .env
```

## Run Without Any API Keys (Zero Signup)

Discover live MCP tools:

```bash
python3 chronovm_swarm_agent.py --list-tools
```

Execute a live read-only Tier 0 Wasm isolate call (`price_cents=2500`, `qty=4`):

```bash
python3 chronovm_swarm_agent.py --demo
```

## Run the OpenAI Tool-Calling Loop

```bash
export OPENAI_API_KEY="your-openai-api-key"
# Optional: set CHRONOVM_API_KEY for authenticated Linux 6.12 KVM microVM sandboxes
python3 chronovm_swarm_agent.py --task "Run the Wasm ERP sandbox for qty=4 at price_cents=2500 and estimate cost for a 16-worker coding-agent swarm."
```

## Run Offline Tests

```bash
python3 -m unittest -v test_chronovm_swarm_agent.py
```

## Disclosure & Boundaries

- The default remote MCP endpoint (`https://chronovm.com/mcp`, Official MCP Registry `io.github.apenugon/chronovm`) exposes 4 read-only tools without authentication; authenticated Linux 6.12 KVM microVM sandboxes require a `CHRONOVM_API_KEY` (Free Starter includes `$5` credit via GitHub OAuth; Builder/Pro plans are commercial).
- SDKs, MCP packaging, and Open Proof verification scripts are Apache-2.0 at [github.com/apenugon/chronovm](https://github.com/apenugon/chronovm).
