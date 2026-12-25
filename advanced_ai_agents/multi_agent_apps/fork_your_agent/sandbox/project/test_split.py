import unittest
from split import split_bill

CASES = [(1000, 3), (100, 7), (999, 4), (1, 3), (1200, 4)]

class SplitBill(unittest.TestCase):
    def test_whole_cents(self):
        for total, people in CASES:
            self.assertTrue(all(type(s) is int for s in split_bill(total, people)))
    def test_adds_up(self):
        for total, people in CASES:
            self.assertEqual(sum(split_bill(total, people)), total)
    def test_fair(self):
        for total, people in CASES:
            shares = split_bill(total, people)
            self.assertLessEqual(max(shares) - min(shares), 1)
