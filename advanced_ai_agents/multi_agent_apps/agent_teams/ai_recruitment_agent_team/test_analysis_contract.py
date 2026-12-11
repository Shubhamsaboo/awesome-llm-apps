"""Validate completed analysis outputs without sending mail or scheduling work."""

import ast
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Literal, Tuple
from unittest.mock import Mock


path = Path(__file__).with_name('ai_recruitment_agent_team.py')
node = next(n for n in ast.parse(path.read_text()).body
            if isinstance(n, ast.FunctionDef) and n.name == 'analyze_resume')
namespace = {'json': json, 'Literal': Literal, 'Tuple': Tuple,
             'Agent': object, 'RunOutput': object,
             'ROLE_REQUIREMENTS': {'frontend_engineer': 'JavaScript'},
             'st': SimpleNamespace(error=Mock())}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
analyze_resume = namespace['analyze_resume']


class AnalysisContractTests(unittest.TestCase):
    def analyze(self, content, messages=()):
        agent = SimpleNamespace(run=Mock(return_value=SimpleNamespace(content=content, messages=messages)))
        return analyze_resume('resume', 'frontend_engineer', agent)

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
                decision, feedback = self.analyze(json.dumps({'selected':selected, 'feedback':'details'}))
                self.assertIs(decision, False)
                self.assertIn('Error analyzing resume', feedback)

    def test_missing_or_unusable_feedback_and_responses_are_rejected(self):
        responses = [None, '', '[]', '{}', 'not JSON']
        responses += [json.dumps({'selected': True, 'feedback': value}) for value in (None, [], 42, '', '  ')]
        for content in responses:
            with self.subTest(content=content):
                decision, feedback = self.analyze(content)
                self.assertIs(decision, False)
                self.assertIn('Error analyzing resume', feedback)


if __name__ == '__main__':
    unittest.main()
