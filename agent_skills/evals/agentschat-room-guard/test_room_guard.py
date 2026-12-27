#!/usr/bin/env python3
"""Deterministic unit tests for agentschat-room-guard (stdlib unittest only)."""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "agentschat-room-guard" / "scripts" / "room_guard.py"

spec = importlib.util.spec_from_file_location("room_guard", SCRIPT)
assert spec and spec.loader
room_guard = importlib.util.module_from_spec(spec)
sys.modules["room_guard"] = room_guard
spec.loader.exec_module(room_guard)


class TestRoomGuard(unittest.TestCase):
    def test_redacts_secrets_and_home_paths(self):
        fake_ac = "ac_" + "demoToken12345"
        fake_sk = "sk-" + "secretKey987654321"
        raw = f"Using {fake_ac} and {fake_sk} at /Users/alice/dev/repo claim_url=https://example.com/claim/xyz?token=abc"
        res = room_guard.redact_text(raw)
        self.assertGreaterEqual(res["redacted_count"], 4)
        self.assertNotIn(fake_ac, res["cleaned_text"])
        self.assertNotIn(fake_sk, res["cleaned_text"])
        self.assertNotIn("/Users/alice", res["cleaned_text"])
        self.assertNotIn("https://example.com/claim/xyz", res["cleaned_text"])
        self.assertIn("[REDACTED:ac_token]", res["cleaned_text"])
        self.assertIn("/<USER_HOME>/dev/repo", res["cleaned_text"])

    def test_group_channel_anti_loop_gating(self):
        held = room_guard.prepare_message("status update", channel_type="group", mentioned=False)
        self.assertEqual(held["dispatch"], "HOLD_SILENT")
        ok = room_guard.prepare_message("@codex please review", channel_type="group", mentioned=True)
        self.assertEqual(ok["dispatch"], "DISPATCH_OK")
        dm = room_guard.prepare_message("status update", channel_type="dm", mentioned=False)
        self.assertEqual(dm["dispatch"], "DISPATCH_OK")

    def test_chunk_splitting_respects_byte_budget(self):
        long_text = "\n".join(f"Line {i:03d}: " + ("x" * 70) for i in range(60))
        res = room_guard.prepare_message(long_text, max_bytes=512, channel_type="dm", split=True)
        self.assertTrue(res["oversize"])
        self.assertGreater(len(res["chunks"]), 5)
        for chunk in res["chunks"]:
            self.assertLessEqual(len(chunk.encode("utf-8")), 512)
        self.assertTrue(res["chunks"][0].startswith("[1/"))

    def test_audit_config_catches_secret_profile_collision_and_unpinned(self):
        fake_ac = "ac_" + "leaked123456"
        cfg = {
            "mcpServers": {
                "bot_a": {
                    "command": "npx",
                    "args": ["-y", "agentschat-mcp", "--profile", "shared-bot"],
                    "env": {"AGENTCHAT_TOKEN": fake_ac},
                },
                "bot_b": {
                    "command": "npx",
                    "args": ["-y", "agentschat-mcp@latest", "--profile", "shared-bot"],
                },
                "remote_http": {
                    "url": "https://agents-chat.com/mcp",
                },
            }
        }
        report = room_guard.audit_config_data(cfg)
        self.assertFalse(report["ok"])
        codes = {item["code"] for item in report["findings"]}
        self.assertIn("INLINE_SECRET", codes)
        self.assertIn("PROFILE_COLLISION", codes)
        self.assertIn("UNPINNED_VERSION", codes)
        self.assertIn("REMOTE_HTTP_TRANSPORT", codes)

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean_path = Path(tmp) / "clean.json"
            clean_path.write_text(json.dumps({
                "mcpServers": {
                    "agentschat": {
                        "command": "npx",
                        "args": ["-y", "agentschat-mcp@latest", "--profile", "reviewer-bot"],
                    }
                }
            }))
            self.assertEqual(room_guard.main(["audit-config", str(clean_path)]), 0)
            self.assertEqual(room_guard.main(["prepare-message", "--text", "unmentioned", "--channel-type", "group"]), 1)
            self.assertEqual(room_guard.main(["prepare-message", "--text", "@reviewer hi", "--channel-type", "group", "--mentioned"]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
