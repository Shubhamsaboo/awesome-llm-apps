"""Offline adversarial checks. Exercise PDF extraction on the same path as the CLI."""

import json
import unittest
from unittest.mock import patch

from app import decode, examples, propose, ref, sample_files, sample_pdf
from verifier import MONEY, TASKS, Rejected, Task, check, extract


def table(*rows, year="FY2025"):
    return extract("current", sample_pdf([f"Metric | Unit | {year}", *rows]))


class ClaimTests(unittest.TestCase):
    def setUp(self):
        self.cells = [c for name, pdf in sample_files().items() for c in extract(name, pdf)]
        self.wrong, self.invented, self.good, self.change, self.rebate = [
            d for _, _, d in examples()
        ]
        self.margin = TASKS["margin"]

    def test_positive_control(self):
        result = check(self.margin, self.cells, self.good)
        self.assertEqual(
            [(c.page, c.line, c.printed) for c in result], [(2, 3, "480"), (2, 4, "360")]
        )

    def test_missing_column_cannot_shift_a_value_to_another_year(self):
        pdf = sample_pdf(
            [
                ("Metric", "Unit", "FY2025", "FY2024"),
                ("Revenue", "USD million", "", "480"),
            ]
        )
        with self.assertRaisesRegex(ValueError, "ambiguous table"):
            extract("current", pdf)

    def test_column_order_comes_from_header(self):
        pdf = sample_pdf(
            [
                ("Metric", "Unit", "FY2024", "FY2025"),
                ("Revenue", "USD million", "500", "480"),
                ("Cost of goods sold", "USD million", "350", "360"),
            ]
        )
        draft = dict(self.good, inputs={"revenue": ref("480", 1), "cogs": ref("360", 1)})
        check(self.margin, extract("current", pdf), draft)

    def test_correct_arithmetic_wrong_year(self):
        with self.assertRaisesRegex(Rejected, "CELL_MISMATCH revenue"):
            check(self.margin, self.cells, self.wrong)

    def test_formula_cannot_supply_its_own_evidence(self):
        for expr in ("(550 - cogs) / 550 * 100", "999", "revenue / revenue", "__import__('os')"):
            with self.subTest(expr=expr), self.assertRaisesRegex(Rejected, "UNAPPROVED_FORMULA"):
                check(self.margin, self.cells, dict(self.invented, formula=expr))

    def test_missing_or_extra_variables(self):
        for proposed in ({"cogs": ref("360")}, {**self.good["inputs"], "invented": ref("550")}):
            with self.assertRaisesRegex(Rejected, "WRONG_INPUTS"):
                check(self.margin, self.cells, dict(self.good, inputs=proposed))

    def test_reference_has_to_be_the_right_page_and_type(self):
        for page in (1, 2.0, True, "2", 0):
            self.good["inputs"]["revenue"]["page"] = page
            with self.subTest(page=page), self.assertRaises(Rejected):
                check(self.margin, self.cells, self.good)

    def test_cross_file_and_missing_prior_filing(self):
        result = check(TASKS["change"], self.cells, self.change)
        self.assertEqual([c.document for c in result], ["current"] * 2 + ["prior"] * 2)
        # FY2024 also occurs in current. It cannot replace the designated prior filing.
        with self.assertRaisesRegex(Rejected, "MISSING_EVIDENCE prior_revenue"):
            check(TASKS["change"], [c for c in self.cells if c.document == "current"], self.change)

    def test_duplicate_is_ambiguous_even_if_one_number_agrees(self):
        other = table("Revenue | USD million | 9")
        with self.assertRaisesRegex(Rejected, "AMBIGUOUS_EVIDENCE"):
            check(self.margin, self.cells + other, self.good)

    def test_no_relative_tolerance(self):
        cells = table("Revenue | USD million | 1,420", "Cost of goods sold | USD million | 710")
        draft = dict(
            self.good, inputs={"revenue": ref("1,421", 1), "cogs": ref("710", 1)}, result="50"
        )
        with self.assertRaisesRegex(Rejected, "CELL_MISMATCH"):
            check(self.margin, cells, draft)
        draft["inputs"]["revenue"] = ref("1,420", 1)
        check(self.margin, cells, draft)

    def test_years_and_section_numbers_are_not_amounts(self):
        pdf = sample_pdf(
            ["3. Amounts in millions", "Metric | Unit | FY2025", "Volume | units | 480"]
        )
        self.assertEqual([c.printed for c in extract("current", pdf)], ["480"])
        with self.assertRaisesRegex(Rejected, "MISSING_EVIDENCE"):
            check(self.margin, table("Revenue | units | 480"), self.good)

    def test_page_text_and_headings_cannot_supply_inputs(self):
        for printed in ("2026", "2,025,000,000", "3,000,000"):
            self.good["inputs"]["revenue"] = ref(printed)
            with self.subTest(printed=printed), self.assertRaisesRegex(Rejected, "CELL_MISMATCH"):
                check(self.margin, self.cells, self.good)

    def test_rates_and_percentage_points(self):
        check(TASKS["rebate"], self.cells, self.rebate)
        for wrong in ("9600", "0.96", "96.00001"):
            with self.assertRaisesRegex(Rejected, "RESULT_MISMATCH"):
                check(TASKS["rebate"], self.cells, dict(self.rebate, result=wrong))
        self.rebate["inputs"]["rate"] = ref("0.2")
        with self.assertRaisesRegex(Rejected, "CELL_MISMATCH"):
            check(TASKS["rebate"], self.cells, self.rebate)
        with self.assertRaisesRegex(Rejected, "WRONG_RESULT_UNIT"):
            check(TASKS["change"], self.cells, dict(self.change, unit="%"))
        with self.assertRaisesRegex(Rejected, "RESULT_MISMATCH"):
            check(self.margin, self.cells, dict(self.good, result="0.25"))

    def test_unicode_minus_through_pdf(self):
        task = Task(
            "What was the loss?",
            "loss",
            {"loss": ("current", "Loss", "FY2025", MONEY)},
            MONEY,
            lambda x: x["loss"],
        )
        cells = table("Loss | USD million | −6.0")
        draft = {
            "formula": "loss",
            "inputs": {"loss": ref("−6.0", 1)},
            "unit": MONEY,
            "result": "-6",
        }
        check(task, cells, draft)
        with self.assertRaisesRegex(Rejected, "RESULT_MISMATCH"):
            check(task, cells, dict(draft, result="6"))

    def test_bad_number_or_zero_denominator(self):
        for value in ("—", "10,00", "1e5", "20%", "0"):
            cells = table(
                f"Revenue | USD million | {value}", "Cost of goods sold | USD million | 360"
            )
            draft = dict(self.good, inputs={"revenue": ref(value, 1), "cogs": ref("360", 1)})
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(Rejected, "UNREADABLE_CELL|UNDEFINED_RESULT"),
            ):
                check(self.margin, cells, draft)

    def test_malformed_and_duplicate_headers(self):
        for year in ("2025", "FY2025 | FY2025", "FY2025 | FY2024"):
            with self.assertRaises(ValueError):
                table("Revenue | USD million | 480", year=year)

    def test_unverified_prose_cannot_ride_along(self):
        with self.assertRaisesRegex(Rejected, "INVALID_DRAFT"):
            check(self.margin, self.cells, dict(self.good, comment="Therefore buy the stock"))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            decode('{"result":"0","result":"25"}')

    @patch("app.HTTPConnection")
    def test_local_model_output_goes_through_the_same_check(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({"response": json.dumps(self.wrong)}).encode()
        draft = propose("local-model", self.margin, self.cells)
        with self.assertRaisesRegex(Rejected, "CELL_MISMATCH"):
            check(self.margin, self.cells, draft)
        connection.return_value.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
