"""Offline behavior and scalability regressions for the utility text tool."""

import cProfile
import importlib.util
from pathlib import Path
import pstats
import unittest


source = Path(__file__).with_name("tools.py")
spec = importlib.util.spec_from_file_location("utility_text_tools", source)
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)


class WordFrequencyTests(unittest.TestCase):
    def test_large_vocabulary_is_not_retokenized_for_each_distinct_word(self):
        text = " ".join([f"word{i}" for i in range(2000)] + ["word0"] * 500)
        profiler = cProfile.Profile()
        result = profiler.runcall(tools.process_text, text, "word_frequency")

        frequencies = result["word_frequency"]
        self.assertEqual(result["status"], "success")
        self.assertEqual(len(frequencies), 2000)
        self.assertEqual(sum(frequencies.values()), 2500)
        self.assertEqual(frequencies["word0"], 501)
        self.assertEqual(next(iter(frequencies)), "word0")

        # Count real full-text tokenizations instead of asserting wall-clock time.
        split_calls = sum(
            stats[1] for function, stats in pstats.Stats(profiler).stats.items()
            if function[2] == "<method 'split' of 'str' objects>"
        )
        self.assertLessEqual(split_calls, 2)

    def test_case_whitespace_and_unicode_keep_the_existing_contract(self):
        text = "Éclair\tBANANA éclair\nbanana banana 茶"
        self.assertEqual(tools.process_text(text, "word_frequency"), {
            "word_frequency": {"banana": 3, "éclair": 2, "茶": 1},
            "original": text,
            "operation": "word_frequency",
            "status": "success",
        })

    def test_equal_frequencies_follow_first_appearance(self):
        result = tools.process_text("pear Apple BANANA pear apple banana", "word_frequency")
        self.assertEqual(list(result["word_frequency"].items()), [
            ("pear", 2), ("apple", 2), ("banana", 2),
        ])

    def test_empty_and_whitespace_inputs_keep_the_existing_contract(self):
        self.assertEqual(tools.process_text("", "word_frequency"), {
            "error": "Empty text provided", "status": "error",
        })
        self.assertEqual(tools.process_text(" \n\t", "word_frequency"), {
            "word_frequency": {}, "original": " \n\t",
            "operation": "word_frequency", "status": "success",
        })


if __name__ == "__main__":
    unittest.main()
