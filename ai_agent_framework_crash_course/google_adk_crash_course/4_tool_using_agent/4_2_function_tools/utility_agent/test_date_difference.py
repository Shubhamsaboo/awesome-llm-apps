"""Calendar regressions for the date-difference tool registered by the agent."""

import unittest

from tools import calculate_date_difference


class DateDifferenceTests(unittest.TestCase):
    def difference(self, start, end, date_format="%Y-%m-%d"):
        result = calculate_date_difference(start, end, date_format)
        self.assertEqual(result["status"], "success")
        return result["difference"]

    def test_anniversaries_do_not_accumulate_leap_days(self):
        result = self.difference("2020-03-01", "2024-03-01")
        self.assertEqual(result["breakdown"], {"years": 4, "months": 0, "days": 0})
        self.assertEqual(result["total_days"], 1461)

    def test_partial_year_uses_real_calendar_months(self):
        result = self.difference("2023-01-01", "2023-12-31")
        self.assertEqual(result["breakdown"], {"years": 0, "months": 11, "days": 30})

    def test_month_end_anniversaries_use_the_last_available_day(self):
        for start, end, years, months in [
            ("2023-01-31", "2023-02-28", 0, 1),
            ("2024-01-31", "2024-02-29", 0, 1),
            ("2020-02-29", "2021-02-28", 1, 0),
        ]:
            with self.subTest(start=start, end=end):
                result = self.difference(start, end)
                self.assertEqual(result["breakdown"], {"years": years, "months": months, "days": 0})

    def test_reverse_dates_negate_the_same_calendar_duration(self):
        result = self.difference("2024-05-17", "2023-03-15")
        self.assertEqual(result["breakdown"], {"years": -1, "months": -2, "days": -2})
        self.assertLess(result["total_seconds"], 0)

    def test_incomplete_month_keeps_elapsed_time_totals(self):
        result = self.difference("2023-03-01 12:00", "2023-04-01 11:00", "%Y-%m-%d %H:%M")
        self.assertEqual(result["breakdown"], {"years": 0, "months": 0, "days": 30})
        self.assertEqual(result["total_seconds"], 31 * 86400 - 3600)
        self.assertEqual(result["total_hours"], 31 * 24 - 1)

    def test_equal_instants_with_different_offsets_have_no_calendar_gap(self):
        result = self.difference("2024-01-01 00:00 +0100", "2023-12-31 23:00 +0000", "%Y-%m-%d %H:%M %z")
        self.assertEqual(result["breakdown"], {"years": 0, "months": 0, "days": 0})
        self.assertEqual(result["total_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
