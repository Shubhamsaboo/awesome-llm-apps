"""The policy-period check must accept the dates already accepted by intake."""

from pathlib import Path
import importlib
import importlib.util
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from policies import apply_coverage_and_evidence_rules, validate_required_claim_fields
from policy_directory import policy_review
from schemas import ClaimNarrative


def claim(loss_date):
    return ClaimNarrative(
        policyholder_name="Maya Singh", policy_number="H0-44721",
        contact_method="maya@example.com", date_of_loss=loss_date,
        reported_date="2026-01-13", loss_location="Test room",
        loss_description="A pipe burst.", raw_narrative_summary="A pipe burst.",
    )


class PolicyDateFormatTests(unittest.TestCase):
    def test_package_import_uses_the_shared_parser(self):
        # Isolate the ADK graph constructor; execute the real package initializer
        # and relative imports used by the deterministic policy modules.
        name = "claim_date_package_test"
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(name, root / "__init__.py")
        package = importlib.util.module_from_spec(spec)
        agent = ModuleType(f"{name}.agent")
        agent.root_agent = object()
        with patch.dict(sys.modules, {name: package, f"{name}.agent": agent}):
            spec.loader.exec_module(package)
            policy = importlib.import_module(f"{name}.policies")
            directory = importlib.import_module(f"{name}.policy_directory")
            self.assertIs(policy._parse_date, directory.parse_claim_date)
            self.assertEqual(directory.policy_review(claim("January 12th, 2026")), [])

    def test_all_accepted_intake_formats_reach_the_same_policy_decision(self):
        classification = {
            "claim_type": "home_water_damage", "severity": "low",
            "severity_rationale": "Fixture", "likely_policy_line": "Homeowners",
        }
        for loss_date in [
            "2026-01-12", "01/12/2026", "01-12-2026",
            "January 12, 2026", "Jan 12, 2026", "January 12 2026",
            "Jan 12 2026", "January 12th, 2026",
        ]:
            with self.subTest(loss_date=loss_date):
                value = claim(loss_date)
                validation = validate_required_claim_fields(value)
                self.assertEqual(validation["intake_status"], "valid")
                decision = apply_coverage_and_evidence_rules(value, validation, classification)
                self.assertEqual(decision["routing_decision"], "needs_docs")
                self.assertFalse(any(f["rule_id"] == "POLICY-001" for f in decision["findings"]))

    def test_out_of_period_and_invalid_dates_still_require_review(self):
        for loss_date in ["2025-12-31", "December 31st, 2025", "01/01/2027"]:
            with self.subTest(loss_date=loss_date):
                self.assertIn("Loss date falls outside the recorded policy period", policy_review(claim(loss_date)))
        for loss_date in ["not specified", "February 30, 2026", "January 12, 2026 until later"]:
            with self.subTest(loss_date=loss_date):
                self.assertIn("Confirm an exact loss date for policy review", policy_review(claim(loss_date)))


if __name__ == "__main__":
    unittest.main()
