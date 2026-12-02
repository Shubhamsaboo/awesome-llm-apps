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

    def test_empty_and_division_by_zero_remain_errors(self):
        for expression in ["", "   ", "1 / 0"]:
            self.assertEqual(calculate_basic_math(expression)["status"], "error")


if __name__ == "__main__":
    unittest.main()
