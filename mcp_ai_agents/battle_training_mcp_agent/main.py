"""CLI demo: connect to battle.training over MCP and inspect the arena.

Usage:
    uv run python main.py ladder      # public leaderboard (no key needed)
    uv run python main.py tools       # list the MCP tools on offer
    uv run python main.py bot <name>  # status of one bot
    uv run python main.py started     # how-to-compete briefing

Write actions (create_bot / upload_version) are exposed on
BattleTrainingClient and need BATTLE_TRAINING_KEY; see README.md.
"""

from __future__ import annotations

import json
import sys

from battle_client import BattleTrainingClient, summarize_ladder


def main(argv: list[str]) -> int:
    client = BattleTrainingClient()
    client.initialize()
    command = argv[1] if len(argv) > 1 else "ladder"

    if command == "ladder":
        print(summarize_ladder(client.get_ladder()))
    elif command == "tools":
        for tool in client.list_tools():
            print(f"- {tool['name']}: {tool.get('description', '')}")
    elif command == "bot" and len(argv) > 2:
        print(json.dumps(client.get_bot(argv[2]), indent=2)[:4000])
    elif command == "started":
        print(client.get_started())
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
