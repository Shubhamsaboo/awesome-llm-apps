"""Offline tests: no network, no model key, no wallet.

Run with either:
    python -m pytest test_timotheia_pydantic_ai_agent.py
    python -m unittest test_timotheia_pydantic_ai_agent
"""

import unittest

from timotheia_pydantic_ai_agent import (
    READ_ONLY_TOOLS,
    TIMOTHEIA_MCP_URL,
    SettlementPlan,
    build_agent,
)

# Tool name fragments that would move money or need a signature. None of
# them may ever enter the allow-list.
FORBIDDEN_FRAGMENTS = (
    "deal",
    "consent",
    "settle",
    "approve",
    "fund",
    "sign",
    "pay",
    "escrow",
    "withdraw",
)


class TestReadOnlyGuardrails(unittest.TestCase):
    def test_allow_list_is_discovery_only(self) -> None:
        self.assertEqual(
            READ_ONLY_TOOLS,
            [
                "timotheia_info",
                "timotheia_recipes",
                "timotheia_agreement_templates",
                "timotheia_stats",
            ],
        )
        for tool in READ_ONLY_TOOLS:
            for fragment in FORBIDDEN_FRAGMENTS:
                self.assertNotIn(fragment, tool)

    def test_agent_builds_offline_with_structured_output(self) -> None:
        agent = build_agent("test")
        self.assertIsNotNone(agent)

    def test_plan_shape_round_trips(self) -> None:
        plan = SettlementPlan(
            recipe="arbiter-confirmed delivery",
            agreement_template="milestone escrow",
            chains=["base"],
            parties=["payer", "worker", "arbiter"],
            release_condition="arbiter confirms delivery",
            refund_condition="deadline passes without confirmation",
            steps_requiring_human_approval=[
                "sign the agreement consent",
                "approve and fund the escrow",
            ],
        )
        restored = SettlementPlan.model_validate_json(plan.model_dump_json())
        self.assertEqual(restored, plan)

    def test_server_url_is_https(self) -> None:
        self.assertTrue(TIMOTHEIA_MCP_URL.startswith("https://"))


if __name__ == "__main__":
    unittest.main()
