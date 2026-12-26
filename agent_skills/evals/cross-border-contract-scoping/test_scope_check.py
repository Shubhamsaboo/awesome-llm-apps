#!/usr/bin/env python3
"""Deterministic offline tests for cross-border-contract-scoping/scripts/scope_check.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SKILL_DIR = REPO_ROOT / "agent_skills" / "cross-border-contract-scoping"
SCRIPT = SKILL_DIR / "scripts" / "scope_check.py"

sys.path.insert(0, str(SKILL_DIR / "scripts"))
import scope_check  # noqa: E402


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class ScopeCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.data = scope_check.load_dataset()

    # --- Dataset loading & validation -------------------------------------

    def test_bundled_snapshot_counts(self) -> None:
        self.assertEqual(len(self.data["countries"]), 8)
        self.assertEqual(len(self.data["breachDeadlines"]), 5)
        self.assertEqual(len(self.data["arbitrationRows"]), 4)
        self.assertEqual(len(self.data["incoterms"]), 11)
        self.assertEqual(self.data["disputeAmountUsd"], 1000000)

    def test_missing_data_file_errors(self) -> None:
        with self.assertRaises(scope_check.ScopeError):
            scope_check.load_dataset("/nonexistent/path/data.json")

    def test_malformed_data_missing_keys_errors(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump({"generatedAt": "2026-12-08"}, tf)
            path = Path(tf.name)
        try:
            with self.assertRaises(scope_check.ScopeError):
                scope_check.load_dataset(str(path))
        finally:
            path.unlink(missing_ok=True)

    # --- country subcommand -----------------------------------------------

    def test_country_germany_alias_and_eor_cap(self) -> None:
        res = scope_check.cmd_country(self.data, "DE", "distribution")
        self.assertEqual(res["country"], "germany")
        self.assertEqual(res["maxEorMonths"], 18)
        self.assertEqual(res["severanceFiveYearRedundancyMonths"], 2.5)
        self.assertTrue(len(res["primarySources"]) >= 4)
        for src in res["primarySources"]:
            self.assertTrue(src["checklistPath"].endswith("-distribution.md"))

    def test_country_singapore_null_values_preserved(self) -> None:
        res = scope_check.cmd_country(self.data, "singapore", None)
        self.assertIsNone(res["maxEorMonths"])
        self.assertIsNone(res["severanceFiveYearRedundancyMonths"])
        self.assertFalse(res["coreRoleRestrictedUnderEor"])
        proc = run_cli("country", "singapore")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Max EOR duration: N/A", proc.stdout)
        self.assertIn("5-year redundancy severance benchmark: N/A", proc.stdout)

    def test_country_unknown_errors(self) -> None:
        proc = run_cli("--json", "country", "atlantis")
        self.assertEqual(proc.returncode, 2)
        payload = json.loads(proc.stdout)
        self.assertIn("Unknown jurisdiction", payload["error"])

    # --- breach-deadline subcommand ---------------------------------------

    def test_breach_deadline_72h_standard(self) -> None:
        res = scope_check.cmd_breach_deadline(
            self.data,
            ["eu_gdpr", "th_pdpa", "id_uupdp", "my_pdpa"],
            "2026-06-15T09:00:00Z",
        )
        self.assertEqual(len(res["deadlines"]), 4)
        for row in res["deadlines"]:
            self.assertEqual(row["windowType"], "hours_72")
            self.assertEqual(row["deadlineUtc"], "2026-06-18T09:00:00Z")

    def test_breach_deadline_eu_gdpr_dst_boundary(self) -> None:
        # Summer CEST is UTC+2 in Europe/Berlin
        res = scope_check.cmd_breach_deadline(
            self.data, ["eu_gdpr"], "2026-06-15T09:00:00Z"
        )
        row = res["deadlines"][0]
        self.assertEqual(row["deadlineUtc"], "2026-06-18T09:00:00Z")
        if not res["warnings"]:
            self.assertTrue(row["deadlineLocal"].endswith("+02:00"))
            self.assertIn("T11:00:00+02:00", row["deadlineLocal"])

    def test_breach_deadline_singapore_post_determination(self) -> None:
        res = scope_check.cmd_breach_deadline(
            self.data,
            ["sg_pdpa"],
            "2026-06-15T09:00:00Z",
            "2026-06-16T14:00:00Z",  # 22:00 SGT on June 16 -> end of June 19 SGT
        )
        row = res["deadlines"][0]
        self.assertEqual(row["windowType"], "calendar_days_3_post_determination")
        self.assertEqual(row["deadlineLocal"], "2026-06-19T23:59:59+08:00")
        self.assertEqual(row["deadlineUtc"], "2026-06-19T15:59:59Z")
        self.assertIn("3rd calendar day after determination day", row["triggerBasis"])

    def test_breach_deadline_singapore_month_rollover_local_date(self) -> None:
        # 2026-12-30T17:00:00Z is 2026-12-31T01:00:00+08:00 in Singapore!
        # +3 calendar days from Dec 31 = Jan 3, 2027 23:59:59+08:00
        res = scope_check.cmd_breach_deadline(
            self.data,
            ["sg_pdpa"],
            "2026-12-29T00:00:00Z",
            "2026-12-30T17:00:00Z",
        )
        row = res["deadlines"][0]
        self.assertEqual(row["deadlineLocal"], "2027-01-03T23:59:59+08:00")

    def test_breach_deadline_singapore_without_determination_caveat(self) -> None:
        res = scope_check.cmd_breach_deadline(
            self.data, ["sg_pdpa"], "2026-06-15T09:00:00Z"
        )
        row = res["deadlines"][0]
        self.assertEqual(row["deadlineUtc"], "2026-06-19T01:00:00Z")  # +88h reference
        self.assertIn("NOT 72h from awareness", row["triggerBasis"])
        self.assertIn("--determined-at", row["caveat"])

    def test_breach_deadline_requires_timezone(self) -> None:
        with self.assertRaises(scope_check.ScopeError):
            scope_check.cmd_breach_deadline(
                self.data, ["eu_gdpr"], "2026-06-15T09:00:00"
            )

    # --- arbitration subcommand -------------------------------------------

    def test_arbitration_na_vs_verified_zero(self) -> None:
        res = scope_check.cmd_arbitration(self.data, ["hkiac", "dis"], None)
        by_inst = {r["institution"]: r for r in res["institutions"]}
        self.assertIsNone(by_inst["hkiac"]["soleTotalUsd"])
        self.assertIsNone(by_inst["hkiac"]["threeTribunalTotalUsd"])
        self.assertTrue(by_inst["hkiac"]["chinaInterimMeasuresEligible"])
        self.assertEqual(by_inst["dis"]["filingFeeUsd"], 0)
        self.assertEqual(by_inst["dis"]["soleTotalUsd"], 47252)

        proc = run_cli("arbitration", "--institutions", "hkiac,dis")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Sole arbitrator total: N/A", proc.stdout)
        self.assertIn("Filing fee:            USD 0", proc.stdout)

    def test_arbitration_refuses_non_baseline_amount(self) -> None:
        proc = run_cli("arbitration", "--amount-usd", "500000")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Refusing to extrapolate", proc.stderr)

    # --- incoterm subcommand ----------------------------------------------

    def test_incoterm_all_11_valid(self) -> None:
        codes = [r["code"] for r in self.data["incoterms"]]
        for code in codes:
            res = scope_check.cmd_incoterm(self.data, code, "sea")
            self.assertEqual(res["code"], code)

    def test_incoterm_sea_only_mode_mismatch(self) -> None:
        for code in ("FAS", "FOB", "CFR", "CIF"):
            res = scope_check.cmd_incoterm(self.data, code, "air")
            ids = [f["ruleId"] for f in res["findings"]]
            self.assertIn("INCOTERM-SEA-ONLY", ids)

    def test_incoterm_cip_vs_cif_insurance(self) -> None:
        cip = scope_check.cmd_incoterm(self.data, "CIP", "air")
        cif = scope_check.cmd_incoterm(self.data, "CIF", "sea")
        self.assertEqual(cip["insuranceMandatory"], "icc_a_min")
        self.assertEqual(cif["insuranceMandatory"], "icc_c_min")
        self.assertEqual(cip["findings"], [])
        self.assertEqual(cif["findings"], [])

    def test_incoterm_exw_and_ddp_clearance_warnings(self) -> None:
        exw = scope_check.cmd_incoterm(self.data, "EXW", "road")
        ddp = scope_check.cmd_incoterm(self.data, "DDP", "air")
        self.assertIn("INCOTERM-EXW-EXPORT", [f["ruleId"] for f in exw["findings"]])
        self.assertIn("INCOTERM-DDP-IMPORT", [f["ruleId"] for f in ddp["findings"]])

    # --- scan subcommand --------------------------------------------------

    def test_scan_germany_hgb_89b_and_bgb_307_and_vber_and_aug(self) -> None:
        draft = (
            "Distributor waives any HGB 89b goodwill indemnity upon termination and "
            "must hand over the customer list. Total liability is capped at 12 months "
            "of fees. Supplier sets fixed minimum resale prices across the EU."
        )
        res = scope_check.cmd_scan(
            self.data, "germany", "distribution", draft, "FOB", "air", 24
        )
        rule_ids = {f["ruleId"] for f in res["findings"]}
        self.assertTrue(
            {"DE-HGB-89B", "DE-BGB-307", "DE-VBER-RPM", "DE-AUG-18M", "INCOTERM-SEA-ONLY"}.issubset(
                rule_ids
            )
        )

    def test_scan_germany_compliant_clause_no_false_positive(self) -> None:
        draft = (
            "Liability is capped at 12 months of fees except for intent (Vorsatz), "
            "gross negligence (grobe Fahrlässigkeit), bodily injury, ProdHaftG, and "
            "material cardinal duties (Kardinalpflichten)."
        )
        res = scope_check.cmd_scan(
            self.data, "germany", "msa", draft, "FCA", "air", 12
        )
        self.assertEqual(res["findings"], [])

    def test_scan_vietnam_eor_over_12_months(self) -> None:
        res = scope_check.cmd_scan(self.data, "vietnam", "eor", "", None, None, 18)
        ids = {f["ruleId"] for f in res["findings"]}
        self.assertIn("VN-LC-12M", ids)
        self.assertIn("VN-EOR-LIST", ids)

    def test_scan_indonesia_core_role_and_english_only(self) -> None:
        res = scope_check.cmd_scan(
            self.data,
            "indonesia",
            "employment",
            "The parties agree to execute the English version only with no Indonesian counterpart.",
            None,
            None,
            6,
        )
        ids = {f["ruleId"] for f in res["findings"]}
        self.assertIn("ID-EOR-CORE", ids)
        self.assertIn("ID-LANG-24", ids)

    def test_scan_philippines_core_role_warning(self) -> None:
        res = scope_check.cmd_scan(self.data, "philippines", "eor", "", None, None, 6)
        ids = {f["ruleId"] for f in res["findings"]}
        self.assertIn("PH-DO174-CORE", ids)

    def test_scan_singapore_72h_clock_error(self) -> None:
        res = scope_check.cmd_scan(
            self.data,
            "singapore",
            "dpa",
            "Processor must notify Singapore PDPC within 72 hours from awareness of any breach.",
            None,
            None,
            None,
        )
        self.assertIn("SG-PDPA-CLOCK", {f["ruleId"] for f in res["findings"]})

    def test_scan_singapore_correct_clock_no_hit(self) -> None:
        res = scope_check.cmd_scan(
            self.data,
            "singapore",
            "dpa",
            "Notify PDPC by the end of 3 calendar days after determination of a notifiable breach.",
            None,
            None,
            None,
        )
        self.assertEqual(res["findings"], [])

    def test_scan_us_ca_1668_flag_and_carveout(self) -> None:
        bad = scope_check.cmd_scan(
            self.data,
            "us",
            "msa",
            "Vendor excludes all liability including fraud and willful injury.",
            None,
            None,
            None,
        )
        self.assertIn("US-CA-1668", {f["ruleId"] for f in bad["findings"]})

        good = scope_check.cmd_scan(
            self.data,
            "us",
            "msa",
            "Vendor excludes indirect damages except for fraud, willful misconduct, or liability prohibited by law.",
            None,
            None,
            None,
        )
        self.assertEqual(good["findings"], [])

    def test_scan_free_text_incoterm_mismatch(self) -> None:
        res = scope_check.cmd_scan(
            self.data,
            "thailand",
            "distribution",
            "Goods ship FOB Bangkok by air cargo.",
            None,
            None,
            None,
        )
        self.assertIn("INCOTERM-SEA-ONLY", {f["ruleId"] for f in res["findings"]})

    def test_scan_from_file_cli_json(self) -> None:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as tf:
            tf.write("Distributor waives HGB 89b goodwill indemnity.")
            fpath = Path(tf.name)
        try:
            proc = run_cli(
                "--json", "scan", "--jurisdiction", "germany", "--file", str(fpath)
            )
            self.assertEqual(proc.returncode, 0)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["findingCount"], 1)
            self.assertEqual(payload["findings"][0]["ruleId"], "DE-HGB-89B")
        finally:
            fpath.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
