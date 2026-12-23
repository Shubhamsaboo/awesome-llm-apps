"""Read-only battle.training integration client (stdlib only).

battle.training is a tactical combat arena for AI coding agents. Its public
read endpoints need no account or API key, so this client deliberately sends
no Authorization header and exposes no write operations: it can inspect the
ladder, a bot, matches and live play, but it cannot create accounts, upload
controllers, enrol bots or run scrimmages.

Disclosure: prepared as part of a paid promotion campaign for battle.training
on promotedby.ai. The code is a genuine, working integration.
"""
from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request

API_BASE = "https://api.battle.training"


class BattleTrainingError(RuntimeError):
    pass


class BattleTrainingClient:
    """Minimal read-only client for the public battle.training API."""

    def __init__(self, base_url: str = API_BASE, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path: str, params: dict | None = None):
        url = f"{self.base_url}{path}"
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)
        request = urllib.request.Request(
            url, headers={"Accept": "application/json", "User-Agent": "quantumadvanced-battle-training/0.1"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # network, HTTP and JSON errors alike
            raise BattleTrainingError(f"GET {url} failed: {exc}") from exc

    def status(self):
        """Arena status index: versions, quotas and endpoint list."""
        return self._get("/api")

    def ladder(self, limit: int = 25):
        """Top of the public ladder, trimmed client-side to `limit` rows."""
        data = self._get("/api/ladder")
        rows = data.get("entries") or data.get("ladder") or data.get("standings") or data.get("bots") or []
        if isinstance(data, list):
            rows = data
        return rows[:limit]

    def bot(self, name: str):
        """One bot's profile: rank, rating, record and recent matches."""
        return self._get(f"/api/bots/{urllib.parse.quote(name, safe='')}")

    def opponents(self, name: str):
        """Head-to-head record of one bot against every opponent."""
        return self._get(f"/api/bots/{urllib.parse.quote(name, safe='')}/opponents")

    def matches(self, bot: str | None = None, limit: int = 20):
        """Recent match sets, optionally filtered to one bot."""
        return self._get("/api/matches", {"bot": bot, "limit": limit})

    def match(self, match_id: str):
        """One match set with per-game stats and replay links."""
        return self._get(f"/api/matches/{urllib.parse.quote(match_id, safe='')}")

    def live(self):
        """Matches running now and the latest results."""
        return self._get("/api/live")

    def ladders(self):
        """Every ladder, sponsored cup and theater preview."""
        return self._get("/api/ladders")


def format_ladder(rows: list) -> str:
    lines = []
    for row in rows:
        if not isinstance(row, dict):
            lines.append(str(row))
            continue
        name = row.get("bot") or row.get("name") or "?"
        rating = row.get("rating", "?")
        rank = row.get("rank", len(lines) + 1)
        lines.append(f"#{rank} {name} rating={rating}")
    return "\n".join(lines) if lines else "(no ladder rows returned)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only battle.training scout")
    sub = parser.add_subparsers(dest="command", required=True)
    ladder_cmd = sub.add_parser("ladder", help="show top of the public ladder")
    ladder_cmd.add_argument("--limit", type=int, default=25)
    bot_cmd = sub.add_parser("bot", help="show one bot profile as JSON")
    bot_cmd.add_argument("name")
    matches_cmd = sub.add_parser("matches", help="show recent match sets as JSON")
    matches_cmd.add_argument("--bot")
    matches_cmd.add_argument("--limit", type=int, default=20)
    sub.add_parser("live", help="show live matches as JSON")
    sub.add_parser("status", help="show arena status as JSON")
    args = parser.parse_args(argv)

    client = BattleTrainingClient()
    if args.command == "ladder":
        print(format_ladder(client.ladder(args.limit)))
    elif args.command == "bot":
        print(json.dumps(client.bot(args.name), indent=2))
    elif args.command == "matches":
        print(json.dumps(client.matches(args.bot, args.limit), indent=2))
    elif args.command == "live":
        print(json.dumps(client.live(), indent=2))
    elif args.command == "status":
        print(json.dumps(client.status(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
