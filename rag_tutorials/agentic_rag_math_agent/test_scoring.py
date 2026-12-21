import unittest

from app.scoring import is_answer_correct


class ScoringTests(unittest.TestCase):
    def test_multiselect_formats(self):
        for response in ("BC", "(B) and (C)", "Answer: [C], [B]", "The correct answer is CB."):
            with self.subTest(response=response):
                self.assertTrue(is_answer_correct("BC", response))

    def test_comma_separated_options(self):
        self.assertTrue(is_answer_correct("ACD", "The correct options are A, C, and D."))

    def test_options_with_explanations(self):
        self.assertTrue(is_answer_correct("AC", "The answers are [A] $x=1$ and [C] $x=2$."))

    def test_no_credit_for_partial_or_extra_selections(self):
        self.assertFalse(is_answer_correct("B", "The correct answer is (B) and (C)."))
        self.assertFalse(is_answer_correct("BC", "Answer: (B)."))
        self.assertFalse(is_answer_correct("BC", "Answer: A, B, C."))

    def test_final_selection_overrides_mentions_in_the_reasoning(self):
        response = "First try (A). The answer is B. Final answer:\n(C) 95."
        self.assertFalse(is_answer_correct("A", response))
        self.assertFalse(is_answer_correct("B", response))
        self.assertTrue(is_answer_correct("C", response))

    def test_single_choice_still_needs_a_standalone_label(self):
        self.assertTrue(is_answer_correct("C", "The result matches option (C)."))
        self.assertFalse(is_answer_correct("C", "Consider the options."))

    def test_later_explanation_is_not_part_of_the_option_list(self):
        response = "Answer: (B). I ruled out (A) and (C)."
        self.assertTrue(is_answer_correct("B", response))
        self.assertFalse(is_answer_correct("BC", response))

    def test_number_boundaries_are_unchanged(self):
        self.assertTrue(is_answer_correct(12, "The answer is 12."))
        self.assertFalse(is_answer_correct(12, "112, 0.12 or 12.3"))
