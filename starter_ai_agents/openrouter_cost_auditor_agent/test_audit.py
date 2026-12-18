#!/usr/bin/env python3
"""Deterministic offline unit tests for audit.py and router_example.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import audit
import router_example


SAMPLE_SIGHTINGS = {
    "prices_as_of": "2026-12-18T06:00:49Z",
    "markup_rate": "0",
    "birds": [
        {"name": "relay_a", "status": "admitted"},
        {"name": "relay_b", "status": "admitted"},
        {"name": "relay_c", "status": "quarantined"},
        {"name": "relay_d", "status": "banned"},
    ],
    "models": [
        {
            "id": "anthropic/claude-opus-5.5",
            "list_pricing": {"prompt": "0.000004", "completion": "0.00002"},
            "birds": [
                {
                    "name": "relay_a",
                    "status": "admitted",
                    "pricing": {"prompt": "0.0000006312", "completion": "0.0000031561"},
                },
                {
                    "name": "relay_d",
                    "status": "banned",
                    "pricing": {"prompt": "0.0000001", "completion": "0.0000005"},
                },
            ],
        },
        {
            "id": "openai/extreme-outlier-test",
            "list_pricing": {"prompt": "0.000002", "completion": "0.00001"},
            "birds": [
                {
                    "name": "relay_a",
                    "status": "admitted",
                    "pricing": {"prompt": "0.00000001", "completion": "0.00000005"},
                }
            ],
        },
        {
            "id": "anthropic/claude-opus-5.5:batch",
            "list_pricing": {"prompt": "0.000002", "completion": "0.00001"},
            "birds": [],
        },
    ],
}


class AuditOfflineTests(unittest.TestCase):
    def test_parse_catalogue_filters_outliers_and_banned_relays(self) -> None:
        catalogue, counts = audit.parse_catalogue(SAMPLE_SIGHTINGS)
        self.assertEqual(counts, {"admitted": 2, "quarantined": 1, "banned": 1})
        self.assertIn("anthropic/claude-opus-5.5", catalogue)
        self.assertNotIn("anthropic/claude-opus-5.5:batch", catalogue)

        # >95% transient anomalies are flagged outlier=True and cheaper=False.
        self.assertTrue(catalogue["openai/extreme-outlier-test"]["outlier"])
        self.assertFalse(catalogue["openai/extreme-outlier-test"]["cheaper"])

        opus = catalogue["anthropic/claude-opus-5.5"]
        self.assertAlmostEqual(opus["or_in_m"], 4.0, places=4)
        self.assertAlmostEqual(opus["or_out_m"], 20.0, places=4)
        self.assertAlmostEqual(opus["jb_in_m"], 0.6312, places=4)
        self.assertAlmostEqual(opus["jb_out_m"], 3.1561, places=4)
        self.assertFalse(opus["outlier"])
        self.assertTrue(opus["cheaper"])
        self.assertGreater(opus["save_pct"], 84.0)
        self.assertLess(opus["save_pct"], 85.0)

    def test_audit_csv_parses_tokens_and_skips_untracked(self) -> None:
        catalogue, _ = audit.parse_catalogue(SAMPLE_SIGHTINGS)
        csv_body = (
            "model,tokens_prompt,tokens_completion\n"
            "anthropic/claude-opus-5.5,10000000,2000000\n"
            "meta-llama/llama-4,5000000,1000000\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "usage.csv"
            path.write_text(csv_body, encoding="utf-8")
            result = audit.audit_csv(str(path), catalogue)

        self.assertEqual(result["matched_models"], 1)
        self.assertEqual(result["unmatched_rows"], 1)
        self.assertAlmostEqual(result["or_list"], 80.0, places=2)
        self.assertAlmostEqual(result["jb_total"], 12.62, places=2)

    def test_router_payload_sets_zdr_only_when_sensitive(self) -> None:
        default_payload = router_example.build_payload(
            "Parse public HTML",
            model="anthropic/claude-opus-5.5",
            sensitive=False,
        )
        self.assertNotIn("provider", default_payload)

        sensitive_payload = router_example.build_payload(
            "Review internal incident notes",
            model="anthropic/claude-opus-5.5",
            sensitive=True,
        )
        self.assertEqual(sensitive_payload["provider"], {"zdr": True})


if __name__ == "__main__":
    unittest.main()
