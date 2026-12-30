"""AI x402 Paying Agent — an agent that pays for its own data with USDC micropayments.

Ask a question → Claude picks a paid API → the agent hits it, gets an HTTP 402
Payment Required challenge, pays the quoted price in USDC from its own wallet,
and answers with the data. No API keys, no subscriptions, no signup.

The demo pays a seller YOU run locally (see seller.py), settled in testnet USDC
on Base Sepolia through the public x402.org facilitator, so following along is
configured for testnet payments only.

Usage:
    uvicorn seller:app --port 4021          # terminal 1: your own paid API
    python x402_paying_agent.py "Roll me a d20 and read me my fortune"
    python x402_paying_agent.py --direct "http://localhost:4021/api/fortune"

SPDX-License-Identifier: Apache-2.0
"""
from __future__ import annotations

import argparse
import asyncio
import re
import json
import os
import sys
from decimal import Decimal

import httpx
from eth_account import Account
from x402 import x402Client
from x402.http.clients.httpx import x402HttpxClient
from x402.mechanisms.evm import EthAccountSigner
from x402.mechanisms.evm.exact import ExactEvmScheme

USDC_DECIMALS = 6  # 1 USDC = 10**6 atomic units; x402 amounts are atomic strings

# Demo catalog: the paid API you run yourself with seller.py (testnet USDC on Base
# Sepolia, fractions of a cent). Only exact offers on this network are supported.
SELLER = os.environ.get("SELLER_URL", "http://localhost:4021")

DEMO_ENDPOINTS = f"""
Available paid data endpoints (x402, USDC on Base Sepolia testnet):

1. Fortune of the day — $0.001/call
   GET {SELLER}/api/fortune
   A paid fortune with an issue timestamp.

2. Certified dice roll — $0.002/call
   GET {SELLER}/api/dice?sides=<n>
   A random roll of an n-sided die (default 20).
"""

SYSTEM_PROMPT = f"""You are a data agent with a crypto wallet. You can call paid APIs — when one
responds with HTTP 402 Payment Required, your fetch tool automatically pays the quoted price
in USDC and retrieves the data.

{DEMO_ENDPOINTS}

When the user's question maps to one of these endpoints, call fetch_paid_api with the full URL
(including query parameters). Answer from the returned data only — quote the key numbers.
If the question doesn't match any endpoint, say so instead of guessing."""

TOOLS = [
    {
        "name": "fetch_paid_api",
        "description": (
            "Fetch a URL, automatically paying an x402 HTTP 402 challenge in USDC if the API "
            "requires payment. Call this when the user's question requires paid data. "
            "Returns the response body as JSON text."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Full URL to fetch, including any query parameters.",
                }
            },
            "required": ["url"],
        },
    }
]


def atomic_limit(value: Decimal) -> int:
    if not value.is_finite() or not Decimal("0.000001") <= value <= Decimal("1000000"):
        raise ValueError("Invalid USDC limit")
    return int(value * 1_000_000)


class RunBudget:
    """Reserve the quoted maximum before signing. Failed requests still count."""

    def __init__(self, per_call: Decimal):
        self.limit = atomic_limit(per_call)
        self.remaining = atomic_limit(Decimal(os.getenv("MAX_TOTAL_USDC", "0.25")))

    def select(self, version, accepts):
        for offer in accepts:
            if (offer.network != "eip155:84532" or offer.scheme != "exact"
                    or offer.asset.lower() != "0x036cbd53842c5426634e7929541ec2318f3dcf7e"):
                continue
            price = offer.get_amount() if hasattr(offer, "get_amount") else getattr(offer, "amount", None)
            if price is None:
                price = getattr(offer, "max_amount_required", None)
            if not isinstance(price, str) or not re.fullmatch(r"[0-9]{1,20}", price):
                continue
            cost = int(price)
            if 0 < cost <= min(self.limit, self.remaining):
                self.remaining -= cost
                return [offer]
        raise ValueError("No eligible Base Sepolia USDC quote within budget")


def build_paying_client(private_key: str, budget: RunBudget) -> httpx.AsyncClient:
    signer = EthAccountSigner(Account.from_key(private_key))
    client = x402Client()
    client.register_policy(budget.select)
    client.register("eip155:84532", ExactEvmScheme(signer))
    return x402HttpxClient(client, follow_redirects=False, timeout=60.0)


async def paid_fetch(url: str, private_key: str, budget: RunBudget) -> str:
    async with build_paying_client(private_key, budget) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            return f"Request failed: HTTP {resp.status_code}: {resp.text[:300]}"
        return resp.text


def run_agent(question: str, private_key: str, max_price_usdc: Decimal) -> None:
    import anthropic

    client = anthropic.Anthropic()
    model = os.environ.get("CLAUDE_MODEL", "claude-opus-4-8")
    messages = [{"role": "user", "content": question}]

    budget = RunBudget(max_price_usdc)
    calls_left = 12
    for _ in range(12):
        response = client.messages.create(
            model=model,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )
        if response.stop_reason != "tool_use":
            for block in response.content:
                if block.type == "text":
                    print(block.text)
            return

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                if not calls_left:
                    raise RuntimeError("Fetch limit reached")
                calls_left -= 1
                url = block.input["url"]
                print(f"→ fetching (paying if challenged): {url}", file=sys.stderr)
                try:
                    result = asyncio.run(paid_fetch(url, private_key, budget))
                except Exception as exc:  # payment refused, network error, etc.
                    result = f"Error: {exc}"
                tool_results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": result}
                )
        messages.append({"role": "user", "content": tool_results})

    raise RuntimeError("Agent round limit reached")

def main() -> None:
    parser = argparse.ArgumentParser(description="AI agent that pays for its own data via x402")
    parser.add_argument("question", nargs="?", help="Question for the agent")
    parser.add_argument(
        "--direct",
        metavar="URL",
        help="Skip the LLM: pay-and-fetch this URL directly and print the JSON (wallet only, no Anthropic key needed)",
    )
    args = parser.parse_args()

    private_key = os.environ.get("X402_PRIVATE_KEY")
    if not private_key:
        sys.exit("Set X402_PRIVATE_KEY to a wallet private key holding testnet USDC on Base Sepolia (free from https://faucet.circle.com).")
    max_price = Decimal(os.environ.get("MAX_PRICE_USDC", "0.05"))

    if args.direct:
        body = asyncio.run(paid_fetch(args.direct, private_key, RunBudget(max_price)))
        try:
            print(json.dumps(json.loads(body), indent=2))
        except json.JSONDecodeError:
            print(body)
        return

    if not args.question:
        parser.error("Provide a question, or use --direct <URL>")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY (or use --direct <URL> for the no-LLM payment demo).")
    run_agent(args.question, private_key, max_price)


if __name__ == "__main__":
    main()
