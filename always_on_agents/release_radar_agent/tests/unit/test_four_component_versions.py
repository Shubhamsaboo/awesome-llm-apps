"""Regression checks for four-component numeric Python releases."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from always_on_agents.release_radar_agent.radar import run_release_radar, version_delta


class FourComponentVersionsTests(unittest.TestCase):
    def test_fourth_component_affects_delta_and_zero_padding_preserves_equality(self):
        for current, released, expected in (
            ("1.2.3.4", "v1.2.3.5", "patch"),
            ("1.2.3.5", "v1.2.3.4", "older"),
            ("1.2.3", "v1.2.3.1", "patch"),
            ("1.2.3", "v1.2.3.0", "same"),
            ("1.2", "v1.2.0.0", "same"),
            ("1.2.3.99", "v1.2.4", "patch"),
            ("1.2.3.99", "v1.3.0", "minor"),
            ("1.2.3.99", "v2.0.0", "major"),
        ):
            with self.subTest(current=current, released=released):
                self.assertEqual(version_delta(current, released), expected)

    def test_npm_ignores_four_component_tags_even_when_not_flagged_prerelease(self):
        release_data = {
            "facebook/react": [
                {"name": "Security fix", "tag_name": "v1.2.3.4"},
                {"name": "Security fix", "tag_name": "v1.2.3.4-rc.1", "prerelease": False},
                {"name": "Security fix", "tag_name": "v1.2.4"},
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "package.json"
            manifest.write_text('{"dependencies": {"react": "1.2.3"}}', encoding="utf-8")
            with patch(
                "always_on_agents.release_radar_agent.radar._live_release_data",
                return_value=(release_data, []),
            ):
                brief = run_release_radar(manifest_path=manifest, live=True)

        self.assertEqual(
            [(r["current_version"], r["release_version"]) for r in brief["releases"]],
            [("1.2.3", "1.2.4")],
        )

    def test_security_patch_survives_the_full_offline_briefing(self):
        release_data = {
            "example/sdk": [
                {"tag_name": "v1.2.3.6", "name": "Security fix",
                 "body": "Security vulnerability corrected."},
                {"tag_name": "v1.2.3.4", "name": "Security fix for an older release"},
                {"tag_name": "v1.2.3.5", "name": "Current release"},
            ]
        }
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "requirements.txt"
            manifest.write_text(
                "vendor-sdk @ git+https://github.com/example/sdk.git@v1.2.3.5\n",
                encoding="utf-8",
            )
            with patch(
                "always_on_agents.release_radar_agent.radar._live_release_data",
                return_value=(release_data, []),
            ):
                brief = run_release_radar(manifest_path=manifest, live=True)

        self.assertEqual(
            [(r["current_version"], r["release_version"], r["version_delta"]) for r in brief["releases"]],
            [("1.2.3.5", "1.2.3.6", "patch")],
        )
        self.assertIn("security fix", brief["releases"][0]["reasons"])


if __name__ == "__main__":
    unittest.main()
