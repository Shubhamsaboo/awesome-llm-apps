# Starknet Staking & DeFi MCP Agent

A self-contained Python AI agent that connects to a live, read-only Streamable HTTP MCP server (`https://starknet.advalorem.io/mcp`) to query Starknet Mainnet staking pools, validator leaderboards, AVNU swap quotes, Hyperliquid perpetual funding rates, and Civic RWA vaults.

## Features
- **Zero-key `--demo` mode:** Discovers all 13 live MCP tools and fetches real-time Starknet Mainnet staking pool data using Python stdlib only.
- **LLM tool-calling mode:** Uses OpenAI function calling to answer natural-language Starknet staking, yield, and DeFi questions with live on-chain data.

## Quick Start

```bash
# 1. Run the zero-dependency live MCP demo (no API key needed)
python3 agent.py --demo

# 2. Run with OpenAI tool calling
pip install -r requirements.txt
export OPENAI_API_KEY="sk-..."
python3 agent.py "What are the current Starknet STRK and BTC staking pools and commission?"
```
