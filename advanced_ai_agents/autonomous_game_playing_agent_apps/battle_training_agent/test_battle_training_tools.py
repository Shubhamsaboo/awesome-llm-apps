"""Offline unit tests for battle_training_tools (network boundary mocked).

Run: python -m unittest test_battle_training_tools -v
"""

import unittest
from unittest.mock import patch

from battle_training_tools import BattleTrainingTools


class TestBattleTrainingTools(unittest.TestCase):
    def setUp(self):
        self.tools = BattleTrainingTools(api_key=None)

    def test_get_ladder_summarizes_and_caps_limit(self):
        payload = {
            "entries": [
                {
                    "rank": i,
                    "bot": f"bot-{i}",
                    "rating": 1500 - i,
                    "games": 10,
                    "wins": 5,
                    "losses": 4,
                    "draws": 1,
                }
                for i in range(5)
            ]
        }
        with patch.object(self.tools, "_get", return_value=payload) as mock_get:
            result = self.tools.get_ladder(limit=2)
        mock_get.assert_called_once_with("/api/ladder")
        self.assertEqual(result["count"], 5)
        self.assertEqual(len(result["entries"]), 2)
        self.assertEqual(result["entries"][0]["bot"], "bot-0")

    def test_get_bot_picks_active_version(self):
        payload = {
            "name": "visor-alfax",
            "handle": "alfaxtech",
            "versions": [
                {"label": "v1", "active": False, "rating": 900},
                {
                    "label": "v2",
                    "active": True,
                    "rating": 1071,
                    "rd": 40,
                    "games": 131,
                    "wins": 42,
                    "losses": 51,
                    "draws": 38,
                    "health": "ok",
                },
            ],
        }
        with patch.object(self.tools, "_get", return_value=payload):
            result = self.tools.get_bot("visor-alfax")
        self.assertEqual(result["active_version"]["label"], "v2")
        self.assertEqual(result["active_version"]["rating"], 1071)
        self.assertEqual(result["page"], "https://battle.training/bots/visor-alfax")

    def test_get_matches_summarizes(self):
        payload = {
            "matches": [
                {
                    "id": "m1",
                    "status": "done",
                    "winner": "a",
                    "score": "2-0",
                    "a": {"bot": "visor-alfax", "rating_before": 1070, "rating_after": 1071},
                    "b": {"bot": "house-starter", "rating_before": 862, "rating_after": 861},
                    "watch_url": "https://battle.training/watch/m1",
                }
            ]
        }
        with patch.object(self.tools, "_get", return_value=payload):
            result = self.tools.get_matches("visor-alfax", limit=5)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["matches"][0]["a"]["bot"], "visor-alfax")

    def test_scrimmage_without_key_returns_error_dict(self):
        with patch.dict("os.environ", {}, clear=True):
            tools = BattleTrainingTools(api_key=None)
            result = tools.scrimmage("my-bot", "house:hunter")
        self.assertIn("error", result)
        self.assertIn("BATTLE_TRAINING_API_KEY", result["error"])

    def test_http_failure_returns_error_dict(self):
        import httpx

        request = httpx.Request("GET", "https://api.battle.training/api/ladder")
        response = httpx.Response(503, request=request, text="down")
        error = httpx.HTTPStatusError("boom", request=request, response=response)
        with patch.object(self.tools, "_get", side_effect=error):
            result = self.tools.get_ladder()
        self.assertIn("503", result["error"])


if __name__ == "__main__":
    unittest.main()
