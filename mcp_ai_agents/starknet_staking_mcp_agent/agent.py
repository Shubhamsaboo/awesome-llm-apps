#!/usr/bin/env python3
"""
Starknet Staking & DeFi MCP Agent
Self-contained Python agent connecting to the public AdValorem Starknet Streamable HTTP MCP server
(https://starknet.advalorem.io/mcp) to query live Starknet Mainnet staking pools, validator leaderboards,
AVNU swap quotes, Hyperliquid funding rates, and Civic RWA vaults.

Usage:
  python3 agent.py --demo
  OPENAI_API_KEY=sk-... python3 agent.py "Compare Starknet staking pools and check Hyperliquid funding"
"""
import argparse
import json
import os
import sys
import urllib.request

MCP_URL = os.environ.get("STARKNET_MCP_URL", "https://starknet.advalorem.io/mcp")


def mcp_rpc(method: str, params: dict | None = None, req_id: int = 1) -> dict:
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        payload["params"] = params
    req = urllib.request.Request(
        MCP_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_tools() -> list[dict]:
    return mcp_rpc("tools/list")["result"]["tools"]


def call_tool(name: str, arguments: dict | None = None) -> str:
    res = mcp_rpc("tools/call", {"name": name, "arguments": arguments or {}}, req_id=2)
    return res["result"]["content"][0]["text"]


def run_demo():
    tools = list_tools()
    print(f"Connected to {MCP_URL} — discovered {len(tools)} read-only MCP tools:\n")
    for t in tools:
        print(f"  - {t['name']}: {t.get('description', '')[:90]}")
    print("\n--- Live Starknet Staking Pools (get_btc_yield_pools) ---")
    print(call_tool("get_btc_yield_pools"))


def run_llm_agent(prompt: str):
    try:
        from openai import OpenAI
    except ImportError:
        print("Install openai (`pip install -r requirements.txt`) or run with --demo.", file=sys.stderr)
        sys.exit(1)

    client = OpenAI()
    mcp_tools = list_tools()
    openai_tools = [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("inputSchema", {"type": "object", "properties": {}}),
            },
        }
        for t in mcp_tools
    ]
    messages = [
        {"role": "system", "content": "You are a Starknet DeFi & staking research assistant backed by live read-only MCP tools."},
        {"role": "user", "content": prompt},
    ]
    for _ in range(5):
        resp = client.chat.completions.create(
            model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
            messages=messages,
            tools=openai_tools,
        )
        msg = resp.choices[0].message
        if not msg.tool_calls:
            print(msg.content)
            return
        messages.append(msg)
        for tc in msg.tool_calls:
            args = json.loads(tc.function.arguments or "{}")
            out = call_tool(tc.function.name, args)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": out})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Starknet Staking & DeFi MCP Agent")
    parser.add_argument("prompt", nargs="?", help="Question for the LLM agent")
    parser.add_argument("--demo", action="store_true", help="Run zero-key live MCP demo")
    args = parser.parse_args()
    if args.demo or not args.prompt:
        run_demo()
    else:
        run_llm_agent(args.prompt)
