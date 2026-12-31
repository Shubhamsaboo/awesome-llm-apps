#!/usr/bin/env python3
"""Deterministic offline unit tests for forever_brain_mcp_agent (zero API keys required)."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import forever_brain_mcp_agent as app  # noqa: E402
from forever_brain_mcp.vault import ForeverBrainVault  # noqa: E402


class TestForeverBrainMcpAgent(unittest.TestCase):
    def test_all_four_sovereign_invariants_pass_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = app.run_sovereign_memory_demo(Path(tmp))
            for name, passed in report["invariants"].items():
                self.assertTrue(passed, f"Invariant failed: {name} -> {report}")
            self.assertIn("demo.port.v2", report["current_ids"])
            self.assertNotIn("demo.port.v1", report["current_ids"])
            self.assertIn("demo.port.v1", report["historical_ids_june21"])
            self.assertNotIn("demo.port.v2", report["historical_ids_june21"])

    def test_query_with_mocked_llm_passes_provenance_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app.run_sovereign_memory_demo(root)
            vault = ForeverBrainVault(
                vault_dir=root / "private_vault",
                shared_vault_dir=root / "crew_vault",
                actor="test-runner",
            )
            seen_prompts: list[str] = []

            def fake_llm(messages: list[dict[str, str]]) -> str:
                seen_prompts.append(messages[-1]["content"])
                return "8465"

            res = app.query_with_llm(vault, "What is the current gateway port?", caller=fake_llm)
            self.assertEqual(res["answer"], "8465")
            self.assertIn("demo.port.v2", res["recalled_ids"])
            self.assertIn("trust=user", seen_prompts[0])
            self.assertIn("trust=external", seen_prompts[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
