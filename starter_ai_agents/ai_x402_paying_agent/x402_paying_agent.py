"""AI x402 Paying Agent — an agent that pays for its own data with USDC micropayments.

Ask a question → Claude picks a paid API → the agent hits it, gets an HTTP 402
Payment Required challenge, pays the quoted price in USDC from its own wallet,
and answers with the data. No API keys, no subscriptions, no signup.

The demo pays a seller YOU run locally (see seller.py), settled in testnet USDC
on Base Sepolia through the public x402.org facilitator, so following along is
completely free. The payment code is identical on mainnet against any x402 API:
set X402_NETWORK to the network the wallet may pay on (default Base Sepolia).

Usage:
    uvicorn seller:app --port 4021          # terminal 1: your own paid API
    python x402_paying_agent.py "Roll me a d20 and read me my fortune"
    python x402_paying_agent.py --direct "http://localhost:4021/api/fortune"

SPDX-License-Identifier: Apache-2.0
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from decimal import Decimal

from eth_account import Account
from x402 import x402Client
from x402.http.clients.httpx import x402HttpxClient
from x402.mechanisms.evm import EthAccountSigner
from x402.mechanisms.evm.exact import ExactEvmScheme

USDC_DECIMALS = 6  # 1 USDC = 10**6 atomic units; x402 amounts are atomic strings
MAX_TOOL_ROUNDS = 10  # most model turns one question may take

# Demo catalog: the paid API you run yourself with seller.py (testnet USDC on Base
# Sepolia, fractions of a cent). The payment code is generic — swap in any x402 API.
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


def build_paying_client(
    private_key: str, network: str, max_price_usdc: Decimal, max_total_usdc: Decimal
) -> x402Client:
    """x402 client that signs payments on one network only, refusing anything above
    max_price_usdc per call or above max_total_usdc for everything it signs in this run."""
    signer = EthAccountSigner(Account.from_key(private_key))
    client = x402Client()
    cap_atomic = int(max_price_usdc * (10**USDC_DECIMALS))
    remaining_atomic = int(max_total_usdc * (10**USDC_DECIMALS))

    def _budget_cap(version, accepts):
        # An amount is a string of digits in atomic units; anything else is refused, not read as 0.
        priced = [a for a in accepts if a.get_amount().isascii() and a.get_amount().isdigit()]
        if not priced:
            raise ValueError("Refusing to pay: the payment offer has no valid amount.")
        allowed = [a for a in priced if int(a.get_amount()) <= cap_atomic]
        if not allowed:
            raise ValueError(
                f"Refusing to pay: cheapest payment option exceeds the ${max_price_usdc} per-call cap. "
                "Raise MAX_PRICE_USDC if this is intentional."
            )
        affordable = [a for a in allowed if int(a.get_amount()) <= remaining_atomic]
        if not affordable:
            raise ValueError(
                f"Refusing to pay: the ${max_total_usdc} total budget of this run is used up. "
                "Raise MAX_TOTAL_USDC if this is intentional."
            )
        return affordable

    def _count_authorised(context):
        # A signed payment can be settled by the seller, so it counts whether or not data came back.
        nonlocal remaining_atomic
        remaining_atomic -= int(context.selected_requirements.get_amount())

    client.register_policy(_budget_cap)
    client.on_after_payment_creation(_count_authorised)
    client.register(network, ExactEvmScheme(signer))
    return client


async def paid_fetch(url: str, payer: x402Client) -> str:
    async with x402HttpxClient(payer, follow_redirects=True, timeout=60.0) as client:
        resp = await client.get(url)
        if resp.status_code != 200:
            return f"Request failed: HTTP {resp.status_code}: {resp.text[:300]}"
        return resp.text


def run_agent(question: str, payer: x402Client) -> None:
    import anthropic

    client = anthropic.Anthropic()
    model = os.environ.get("CLAUDE_MODEL", "claude-opus-4-8")
    messages = [{"role": "user", "content": question}]

    for _ in range(MAX_TOOL_ROUNDS):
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
                url = block.input["url"]
                print(f"→ fetching (paying if challenged): {url}", file=sys.stderr)
                try:
                    result = asyncio.run(paid_fetch(url, payer))
                except Exception as exc:  # payment refused, network error, etc.
                    result = f"Error: {exc}"
                tool_results.append(
                    {"type": "tool_result", "tool_use_id": block.id, "content": result}
                )
        messages.append({"role": "user", "content": tool_results})

    print(f"Stopped after {MAX_TOOL_ROUNDS} tool rounds without a final answer.")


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
    max_total = Decimal(os.environ.get("MAX_TOTAL_USDC", "0.25"))
    network = os.environ.get("X402_NETWORK", "eip155:84532")  # Base Sepolia, where seller.py charges
    payer = build_paying_client(private_key, network, max_price, max_total)

    if args.direct:
        body = asyncio.run(paid_fetch(args.direct, payer))
        try:
            print(json.dumps(json.loads(body), indent=2))
        except json.JSONDecodeError:
            print(body)
        return

    if not args.question:
        parser.error("Provide a question, or use --direct <URL>")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY (or use --direct <URL> for the no-LLM payment demo).")
    run_agent(args.question, payer)


if __name__ == "__main__":
    main()
