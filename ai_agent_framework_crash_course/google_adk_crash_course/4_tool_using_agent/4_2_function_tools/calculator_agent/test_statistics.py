"""Numerical regressions for the agent's registered statistics tool."""

import json
import math
import sys
import unittest

from tools import calculate_statistics


class StatisticsTests(unittest.TestCase):
    def test_small_spread_on_a_large_offset_keeps_its_population_deviation(self):
        result = calculate_statistics([1e16, 1e16, 1e16 + 2])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["standard_deviation"], 0.94)

    @unittest.skipIf(sys.version_info < (3, 11), "pstdev overflows before 3.11")
    def test_large_finite_deviations_do_not_overflow_when_squared(self):
        result = calculate_statistics([1e200, -1e200])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["mean"], 0.0)
        self.assertEqual(result["standard_deviation"], 1e200)
        self.assertTrue(math.isfinite(result["standard_deviation"]))

    def test_sum_and_mean_keep_the_residual_after_cancellation(self):
        result = calculate_statistics([1e40, 1e18, 1, -1e18, -1e40])
        self.assertEqual(result["sum"], 1.0)
        self.assertEqual(result["mean"], 0.2)

    @unittest.skipIf(sys.version_info < (3, 11), "pstdev overflows before 3.11")
    def test_intermediate_overflow_does_not_change_a_finite_total(self):
        for numbers in ([1e308, 1e308, -5e307], [1e308, -5e307, 1e308]):
            with self.subTest(numbers=numbers):
                result = calculate_statistics(numbers)
                self.assertEqual(result["status"], "success")
                self.assertEqual(result["sum"], 1.5e308)
                self.assertEqual(result["mean"], 5e307)
                json.dumps(result, allow_nan=False)

    def test_unrepresentable_sum_or_range_is_an_error(self):
        for numbers in ([1e308, 1e308], [1e308, -1e308]):
            with self.subTest(numbers=numbers):
                result = calculate_statistics(numbers)
                self.assertEqual(result["status"], "error")
                json.dumps(result, allow_nan=False)

    def test_nonfinite_observations_are_errors_instead_of_nan_statistics(self):
        for value in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(value=value):
                result = calculate_statistics([1.0, value])
                self.assertEqual(result["status"], "error")
                self.assertIn("finite", result["error"].lower())

    def test_ordinary_statistics_keep_the_existing_output_contract(self):
        self.assertEqual(calculate_statistics([1, 2, 2, 3]), {
            "count": 4, "mean": 2.0, "median": 2.0, "mode": 2.0,
            "min": 1.0, "max": 3.0, "range": 2.0,
            "standard_deviation": 0.71, "sum": 8.0, "status": "success",
        })


if __name__ == "__main__":
    unittest.main()
