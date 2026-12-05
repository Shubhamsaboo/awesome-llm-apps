"""Deterministic offline unit tests for Grounded Semantic API Router."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from catalog import DEFAULT_API_CATALOG
from cli import route_request
from extractor import extract_parameters, extract_with_rules, is_grounded_in_request
from router import LocalHashingEmbedding, SemanticApiRouter


class SemanticRouterTests(unittest.TestCase):
    """Verify Stage 1 max-pool routing and abstention without network calls."""

    def setUp(self) -> None:
        self.router = SemanticApiRouter(DEFAULT_API_CATALOG, embedder=LocalHashingEmbedding())

    def test_routes_core_endpoints(self) -> None:
        cases = [
            ("Refund 25 dollars on order 8820 because it arrived broken", "refund_order"),
            ("Send password reset link to alice@example.com", "reset_password"),
            ("Fetch paid invoices from 2026-10-01 to 2026-10-31", "get_invoice"),
            ("Open a high priority support ticket for checkout timeout", "create_support_ticket"),
            ("Cancel subscription 7741 immediately", "cancel_subscription"),
            ("Invite sara@acme.dev to the workspace as an editor", "invite_team_member"),
        ]
        for query, expected_name in cases:
            with self.subTest(query=query):
                tpl, candidates, abstained = self.router.route(query)
                self.assertFalse(abstained)
                self.assertIsNotNone(tpl)
                self.assertEqual(expected_name, tpl.name)
                self.assertGreaterEqual(candidates[0].score, 0.22)

    def test_abstains_on_out_of_domain_query(self) -> None:
        tpl, _, abstained = self.router.route("What is the weather in Tokyo tomorrow?")
        self.assertTrue(abstained)
        self.assertIsNone(tpl)


class ExtractionAndGroundingTests(unittest.TestCase):
    """Verify deterministic rule extraction and strict literal grounding."""

    def setUp(self) -> None:
        self.by_name = {tpl.name: tpl for tpl in DEFAULT_API_CATALOG}

    def test_rules_extract_refund_fields(self) -> None:
        query = "Refund $25 on order 8820 because it arrived broken"
        vals = extract_with_rules(query, self.by_name["refund_order"])
        self.assertEqual(8820, vals["order_id"])
        self.assertEqual(25.0, vals["amount"])
        self.assertEqual("it arrived broken", vals["reason"])

    def test_rules_extract_invoice_dates_and_enum(self) -> None:
        query = "Fetch paid invoices from 2026-10-01 to 2026-10-31"
        vals = extract_with_rules(query, self.by_name["get_invoice"])
        self.assertEqual("2026-10-01", vals["start_date"])
        self.assertEqual("2026-10-31", vals["end_date"])
        self.assertEqual("paid", vals["status"])

    def test_grounding_gate_rejects_hallucinated_values(self) -> None:
        query = "Please issue a refund right away"

        def hallucinating_llm(_text, _tpl, _missing):
            return {"order_id": 9999, "amount": 500, "reason": "damaged in transit"}

        result = extract_parameters(
            query,
            self.by_name["refund_order"],
            llm_extractor=hallucinating_llm,
        )
        self.assertTrue(result.llm_used)
        self.assertFalse(result.ready_to_execute)
        self.assertEqual(["order_id"], result.missing_fields)
        self.assertEqual(
            {"order_id": 9999, "amount": 500, "reason": "damaged in transit"},
            result.rejected_ungrounded,
        )
        self.assertEqual({}, result.parameters)

    def test_grounding_gate_accepts_present_llm_values(self) -> None:
        query = "Hey team, broken hinge on shipment, please refund 8820"

        def grounded_llm(_text, _tpl, _missing):
            return {"order_id": 8820, "reason": "broken hinge"}

        result = extract_parameters(
            query,
            self.by_name["refund_order"],
            llm_extractor=grounded_llm,
        )
        self.assertTrue(result.ready_to_execute)
        self.assertEqual(8820, result.parameters["order_id"].value)
        self.assertEqual("llm-grounded", result.parameters["order_id"].source)
        self.assertEqual("broken hinge", result.parameters["reason"].value)
        self.assertEqual({}, result.rejected_ungrounded)

    def test_missing_required_field_blocks_execution_offline(self) -> None:
        decision = route_request("Reset password for the user who called earlier", mode="offline")
        self.assertFalse(decision.abstained)
        self.assertIsNotNone(decision.extraction)
        self.assertFalse(decision.extraction.ready_to_execute)
        self.assertEqual(["email"], decision.extraction.missing_fields)

    def test_is_grounded_in_request_edge_cases(self) -> None:
        tpl = self.by_name["invite_team_member"]
        email_spec, role_spec = tpl.parameters
        self.assertTrue(is_grounded_in_request("sara@acme.dev", email_spec, "Invite sara@acme.dev"))
        self.assertFalse(is_grounded_in_request("evil@fake.com", email_spec, "Invite sara@acme.dev"))
        self.assertFalse(is_grounded_in_request("admin", role_spec, "Invite sara@acme.dev as editor"))
        self.assertTrue(is_grounded_in_request("editor", role_spec, "Invite sara@acme.dev as editor"))

    def test_openai_mode_requires_key_when_missing(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                route_request("Refund order 8820", mode="openai")


if __name__ == "__main__":
    unittest.main(verbosity=2)
