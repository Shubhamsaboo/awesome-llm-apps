import os
import subprocess
import sys
import unittest

from tools import calculate_basic_math


class ExpressionIntegrityTests(unittest.TestCase):
    def test_unsupported_syntax_is_not_silently_reinterpreted(self):
        for expression in ["2^3", "10%3", "1e3", "2x4", "1,000 + 2", "one + 2"]:
            with self.subTest(expression=expression):
                result = calculate_basic_math(expression)
                self.assertEqual(result["status"], "error")
                self.assertNotIn("result", result)
                self.assertEqual(result["expression"], expression)

    def test_whitespace_cannot_join_separate_numbers(self):
        for expression in ["1\t2", "1\n2", "1\u00a02"]:
            with self.subTest(expression=expression):
                self.assertEqual(calculate_basic_math(expression)["status"], "error")

    def test_supported_arithmetic_retains_its_value(self):
        for expression, expected in [("2 + 3 * 4", 14), ("(2 + 3) / 2", 2.5),
                                     (" -4 + 2 ", -2), ("2 ** 3", 8), ("8 // 3", 2),
                                     ("1\t+\t2", 3)]:
            with self.subTest(expression=expression):
                result = calculate_basic_math(expression)
                self.assertEqual(result["status"], "success")
                self.assertEqual(result["result"], expected)

    def test_huge_powers_are_refused_instead_of_hanging_the_process(self):
        code = ("from tools import calculate_basic_math\n"
                "for e in ['9**9**9**9', '2 ** (9999 * 9999 * 9999)', '(9 ** 999) ** 999999']:\n"
                "    assert calculate_basic_math(e)['status'] == 'error', e\n")
        done = subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.abspath(__file__)),
                              timeout=20, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_powers_of_zero_and_one_keep_their_value(self):
        for expression, expected in [("1**5000", 1), ("(-1)**5001", -1), ("0**5000", 0)]:
            with self.subTest(expression=expression):
                self.assertEqual(calculate_basic_math(expression).get("result"), expected)

    def test_products_have_the_same_size_limit_as_powers(self):
        result = calculate_basic_math("*".join(["9**1000"] * 900))
        self.assertIn("Number is too large", result.get("error", ""))

    def test_size_and_length_limits_are_reported_in_plain_words(self):
        for expression, message in [("2**5000 / 2**4990", "Number is too large"),
                                    ("2**2000", "too long or its result is too large"),
                                    ("+".join(["1"] * 3000), "too long or its result is too large")]:
            with self.subTest(expression=expression[:30]):
                self.assertIn(message, calculate_basic_math(expression).get("error", ""))

    def test_empty_and_division_by_zero_remain_errors(self):
        for expression in ["", "   ", "1 / 0"]:
            self.assertEqual(calculate_basic_math(expression)["status"], "error")


if __name__ == "__main__":
    unittest.main()
