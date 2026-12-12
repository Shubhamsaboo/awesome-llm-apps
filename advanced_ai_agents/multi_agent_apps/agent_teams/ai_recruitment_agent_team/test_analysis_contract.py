"""Validate completed analysis outputs without downstream actions."""

import json
import unittest
from types import SimpleNamespace
from analysis_result import parse_analysis_result


class AnalysisContractTests(unittest.TestCase):
    def analyze(self, content, messages=()):
        return parse_analysis_result(SimpleNamespace(content=content, messages=messages))

    def test_final_run_content_takes_precedence_over_earlier_messages(self):
        old = SimpleNamespace(role='assistant', content='{"selected":true,"feedback":"old"}')
        self.assertEqual(self.analyze('{"selected":false,"feedback":"current result"}', [old]),
                         (False, 'current result'))

    def test_valid_boolean_decisions_are_preserved(self):
        for selected in (True, False):
            self.assertEqual(self.analyze(json.dumps({'selected': selected, 'feedback':'details'})),
                             (selected, 'details'))

    def test_truthy_nonboolean_values_cannot_select_a_candidate(self):
        for selected in ('false', 'true', 1, 0, None, [], {}):
            with self.subTest(selected=selected):
                with self.assertRaises(ValueError):
                    self.analyze(json.dumps({'selected':selected, 'feedback':'details'}))

    def test_missing_or_unusable_feedback_and_responses_are_rejected(self):
        responses = [None, '', '[]', '{}', 'not JSON']
        responses += [json.dumps({'selected': True, 'feedback': value}) for value in (None, [], 42, '', '  ')]
        for content in responses:
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    self.analyze(content)


if __name__ == '__main__':
    unittest.main()
