#!/usr/bin/env python3
"""Offline unit and MCP stdio integration tests for forever_brain_mcp_agent."""
from __future__ import annotations

import asyncio
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import forever_brain_mcp_agent as app  # noqa: E402


class TestForeverBrainMcpAgent(unittest.TestCase):
    def test_mcp_stdio_demo_verifies_exact_ids_and_invariants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = asyncio.run(app.run_mcp_memory_demo(Path(tmp), actor="test-runner"))
            self.assertEqual(report["mcp_transport"], "stdio")
            self.assertGreaterEqual(report["mcp_tools_count"], len(app.REQUIRED_MCP_TOOLS))
            for name, passed in report["invariants"].items():
                self.assertTrue(passed, f"Invariant failed: {name} -> {report}")
            self.assertIn("demo.port.v2", report["current_ids"])
            self.assertNotIn("demo.port.v1", report["current_ids"])
            self.assertIn("demo.port.v1", report["historical_ids"])
            self.assertNotIn("demo.port.v2", report["historical_ids"])
            self.assertEqual(report["steward_moved_ids"], ["demo.sprint.archived"])
            self.assertEqual(report["steward_restored_ids"], ["demo.sprint.archived"])

    def test_offline_demo_flag_with_ask_never_calls_network(self) -> None:
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network call forbidden in --offline-demo")):
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = app.main(["--offline-demo", "--ask", "What is the current gateway port?"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["mode"], "offline")
            self.assertIn("demo.port.v2", payload["recalled_ids"])
            self.assertIn("8465", payload["answer"])

    def test_query_over_mcp_passes_provenance_tags_to_mocked_llm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            asyncio.run(app.run_mcp_memory_demo(root, actor="test-runner"))
            seen_prompts: list[str] = []

            def fake_llm(messages: list[dict[str, str]]) -> str:
                seen_prompts.append(messages[-1]["content"])
                return "8465"

            res = asyncio.run(
                app.query_over_mcp(
                    root,
                    "What is the current gateway port?",
                    offline=False,
                    actor="test-runner",
                    caller=fake_llm,
                )
            )
            self.assertEqual(res["mode"], "llm")
            self.assertEqual(res["answer"], "8465")
            self.assertIn("demo.port.v2", res["recalled_ids"])
            self.assertIn("trust=user", seen_prompts[0])
            self.assertIn("trust=external", seen_prompts[0])

    def test_load_env_file_populates_missing_vars_without_overriding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "LLM_MODEL=custom-dotenv-model\nLLM_BASE_URL=http://127.0.0.1:9999/v1\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"LLM_MODEL": "already-set-model"}, clear=True):
                loaded = app.load_env_file(env_file)
                self.assertTrue(loaded)
                self.assertEqual(os.environ.get("LLM_MODEL"), "already-set-model")
                self.assertEqual(os.environ.get("LLM_BASE_URL"), "http://127.0.0.1:9999/v1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
