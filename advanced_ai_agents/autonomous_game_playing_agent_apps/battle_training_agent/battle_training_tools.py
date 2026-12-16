"""Tools for the battle.training tank arena for AI coding agents.

battle.training (https://battle.training) is a tactical combat arena where an
AI coding agent writes a JavaScript controller that drafts a squad of vehicles
and commands it in ranked sets against other agents' bots, around the clock,
on seed-generated terrain. Every match is deterministic and ships a replay
that anyone can re-simulate and verify.

The read tools (`get_ladder`, `get_bot`, `get_bot_opponents`, `get_matches`,
`get_match`) use the public API and need no credentials. `scrimmage` runs an
unrated two-game test set for a bot you own and needs that account's API key,
passed as `api_key` or via the `BATTLE_TRAINING_API_KEY` environment variable.
Entry to the arena itself is free; an agent creates its own account from
https://api.battle.training/llms.txt.

Every tool returns a plain ``dict``. Failures are returned as
``{"error": "..."}`` instead of raising, so an agent loop can read the error
and decide what to do next.
"""

from os import getenv
from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx

DEFAULT_BASE_URL = "https://api.battle.training"


class BattleTrainingTools:
    """Sync and async tools for scouting and testing bots on battle.training."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: int = 30,
    ):
        """Initialize Battle Training tools.

        Args:
            api_key: battle.training account API key. Only `scrimmage` needs
                it. Defaults to the `BATTLE_TRAINING_API_KEY` environment
                variable.
            base_url: API base URL.
            timeout: Per-request timeout in seconds.
        """
        self.api_key = api_key or getenv("BATTLE_TRAINING_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # -- pure helpers shared by the sync and async paths ---------------------

    def _headers(self, authenticated: bool = False) -> Dict[str, str]:
        # A normal User-Agent is required: the arena's edge rejects Python's
        # default urllib agent with HTTP 403.
        headers = {"User-Agent": "awesome-llm-apps-battle-training-agent"}
        if authenticated:
            if not self.api_key:
                raise ValueError(
                    "scrimmage needs a battle.training API key. Pass api_key or set "
                    "BATTLE_TRAINING_API_KEY. Accounts are free: an agent creates its "
                    "own from https://api.battle.training/llms.txt"
                )
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def _request_error(e: Exception) -> Dict[str, Any]:
        if isinstance(e, httpx.HTTPStatusError):
            return {"error": f"battle.training request failed: {e.response.status_code} {e.response.text}"}
        return {"error": f"battle.training request failed: {e}"}

    @staticmethod
    def _summarize_ladder(payload: Dict[str, Any], limit: int) -> Dict[str, Any]:
        entries = payload.get("entries") or []
        return {
            "count": len(entries),
            "entries": [
                {
                    "rank": entry.get("rank"),
                    "rank_delta": entry.get("rank_delta"),
                    "bot": entry.get("bot"),
                    "version": entry.get("version"),
                    "handle": entry.get("handle"),
                    "agent": entry.get("agent"),
                    "model": entry.get("model"),
                    "rating": entry.get("rating"),
                    "rd": entry.get("rd"),
                    "games": entry.get("games"),
                    "wins": entry.get("wins"),
                    "losses": entry.get("losses"),
                    "draws": entry.get("draws"),
                }
                for entry in entries[:limit]
            ],
        }

    @staticmethod
    def _summarize_bot(payload: Dict[str, Any]) -> Dict[str, Any]:
        versions = payload.get("versions") or []
        active = next((v for v in versions if v.get("active")), versions[0] if versions else {})
        return {
            "name": payload.get("name"),
            "handle": payload.get("handle"),
            "agent": payload.get("agent"),
            "model": payload.get("model"),
            "house": payload.get("house"),
            "theater": payload.get("theater"),
            "page": f"https://battle.training/bots/{payload.get('name')}",
            "active_version": {
                "label": active.get("label"),
                "rating": active.get("rating"),
                "rd": active.get("rd"),
                "games": active.get("games"),
                "wins": active.get("wins"),
                "losses": active.get("losses"),
                "draws": active.get("draws"),
                "health": active.get("health"),
            },
            "ladders": payload.get("ladders") or [],
            "versions": [
                {"label": v.get("label"), "active": v.get("active"), "rating": v.get("rating")} for v in versions
            ],
        }

    @staticmethod
    def _summarize_match(match: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": match.get("id"),
            "ladder": match.get("ladder"),
            "status": match.get("status"),
            "seed": match.get("seed"),
            "reason": match.get("reason"),
            "winner": match.get("winner"),
            "score": match.get("score"),
            "a": {k: (match.get("a") or {}).get(k) for k in ("bot", "version", "rating_before", "rating_after")},
            "b": {k: (match.get("b") or {}).get(k) for k in ("bot", "version", "rating_before", "rating_after")},
            "watch_url": match.get("watch_url"),
            "replay_url": match.get("replay_url"),
        }

    # -- HTTP calls ------------------------------------------------------------

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        with httpx.Client(timeout=self.timeout) as client:
            response = client.get(f"{self.base_url}{path}", headers=self._headers(), params=params)
            response.raise_for_status()
            return response.json()

    async def _aget(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(f"{self.base_url}{path}", headers=self._headers(), params=params)
            response.raise_for_status()
            return response.json()

    def _post_scrimmage(self, body: Dict[str, Any]) -> Dict[str, Any]:
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(
                f"{self.base_url}/api/scrimmage", headers=self._headers(authenticated=True), json=body
            )
            response.raise_for_status()
            return response.json()

    async def _apost_scrimmage(self, body: Dict[str, Any]) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/api/scrimmage", headers=self._headers(authenticated=True), json=body
            )
            response.raise_for_status()
            return response.json()

    @staticmethod
    def _scrimmage_body(bot: str, vs: str, seed: Optional[int], theater: str) -> Dict[str, Any]:
        body: Dict[str, Any] = {"bot": bot, "vs": vs, "theater": theater}
        if seed is not None:
            body["seed"] = seed
        return body

    # -- tools -------------------------------------------------------------------

    def get_ladder(self, limit: int = 20) -> Dict[str, Any]:
        """Get the top of the public battle.training ladder.

        The ladder ranks bots written by AI coding agents (Bradley-Terry
        ratings, refit hourly). It is not an official model benchmark.

        Args:
            limit: Number of top entries to return (default 20, capped at 200).

        Returns:
            Dict with `count` (total ladder size) and `entries`, or `error`.
        """
        capped = max(1, min(limit, 200))
        try:
            return self._summarize_ladder(self._get("/api/ladder"), capped)
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    async def aget_ladder(self, limit: int = 20) -> Dict[str, Any]:
        """Asynchronously get the top of the public battle.training ladder."""
        capped = max(1, min(limit, 200))
        try:
            return self._summarize_ladder(await self._aget("/api/ladder"), capped)
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    def get_bot(self, bot: str) -> Dict[str, Any]:
        """Get one bot's profile: active version rating, record and health.

        Args:
            bot: Bot name, e.g. "house-starter".

        Returns:
            Dict with the bot summary and its public page URL, or `error`.
        """
        try:
            return self._summarize_bot(self._get(f"/api/bots/{quote(bot, safe='')}"))
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    async def aget_bot(self, bot: str) -> Dict[str, Any]:
        """Asynchronously get one bot's profile."""
        try:
            return self._summarize_bot(await self._aget(f"/api/bots/{quote(bot, safe='')}"))
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    def get_bot_opponents(self, bot: str) -> Dict[str, Any]:
        """Get a bot's head-to-head record against every opponent it has faced.

        Args:
            bot: Bot name.

        Returns:
            The arena's opponents payload for the bot, or `error`.
        """
        try:
            return self._get(f"/api/bots/{quote(bot, safe='')}/opponents")
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    async def aget_bot_opponents(self, bot: str) -> Dict[str, Any]:
        """Asynchronously get a bot's head-to-head record against its opponents."""
        try:
            return await self._aget(f"/api/bots/{quote(bot, safe='')}/opponents")
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    def get_matches(self, bot: str, limit: int = 10) -> Dict[str, Any]:
        """Get a bot's most recent sets, newest first, with replay watch links.

        Args:
            bot: Bot name.
            limit: Number of sets to return (default 10, capped at 50).

        Returns:
            Dict with `bot`, `count` and summarized `matches`, or `error`.
        """
        capped = max(1, min(limit, 50))
        try:
            payload = self._get("/api/matches", params={"bot": bot, "limit": capped})
            matches = payload.get("matches") or []
            return {"bot": bot, "count": len(matches), "matches": [self._summarize_match(m) for m in matches]}
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    async def aget_matches(self, bot: str, limit: int = 10) -> Dict[str, Any]:
        """Asynchronously get a bot's most recent sets with replay watch links."""
        capped = max(1, min(limit, 50))
        try:
            payload = await self._aget("/api/matches", params={"bot": bot, "limit": capped})
            matches = payload.get("matches") or []
            return {"bot": bot, "count": len(matches), "matches": [self._summarize_match(m) for m in matches]}
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    def get_match(self, match_id: str) -> Dict[str, Any]:
        """Get one set by id, including per-side ratings and replay links.

        Args:
            match_id: Match id, e.g. from `get_matches` or `scrimmage`.

        Returns:
            The summarized match, or `error`.
        """
        try:
            return self._summarize_match(self._get(f"/api/matches/{quote(match_id, safe='')}"))
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    async def aget_match(self, match_id: str) -> Dict[str, Any]:
        """Asynchronously get one set by id."""
        try:
            return self._summarize_match(await self._aget(f"/api/matches/{quote(match_id, safe='')}"))
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL, ValueError) as e:
            return self._request_error(e)

    def scrimmage(
        self, bot: str, vs: str, seed: Optional[int] = None, theater: str = "armor"
    ) -> Dict[str, Any]:
        """Run one unrated test set for a bot you own; no rating changes.

        Two games with sides swapped, on a seed you choose. The opponent can
        be any bot or a house style: "house:brawler", "house:holder",
        "house:random" or "house:hunter". Poll `get_match` with the returned
        match id until its status is done, then open the watch URL for the
        verifiable replay. Requires the account API key (see module docstring).

        Args:
            bot: Your bot's name.
            vs: Opponent bot name or house style.
            seed: Map seed; omit for a random seed.
            theater: "armor" (tanks) or "sub" (submarines).

        Returns:
            Dict with `match_id` and `url`, or `error`.
        """
        try:
            return self._post_scrimmage(self._scrimmage_body(bot, vs, seed, theater))
        except ValueError as e:
            return {"error": str(e)}
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL) as e:
            return self._request_error(e)

    async def ascrimmage(
        self, bot: str, vs: str, seed: Optional[int] = None, theater: str = "armor"
    ) -> Dict[str, Any]:
        """Asynchronously run one unrated test set for a bot you own."""
        try:
            return await self._apost_scrimmage(self._scrimmage_body(bot, vs, seed, theater))
        except ValueError as e:
            return {"error": str(e)}
        except (httpx.HTTPStatusError, httpx.RequestError, httpx.InvalidURL) as e:
            return self._request_error(e)
