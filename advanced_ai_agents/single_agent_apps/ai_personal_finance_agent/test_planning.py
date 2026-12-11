import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from planning import generate_financial_plan


class PlanningTests(unittest.TestCase):
    def test_planner_receives_completed_research_and_user_context(self):
        calls = Mock()
        calls.researcher.run.return_value = SimpleNamespace(
            content="Savings account comparison: https://example.com/rates"
        )
        expected = SimpleNamespace(content="A plan grounded in the research")
        calls.planner.run.return_value = expected

        result = generate_financial_plan(
            calls.researcher, calls.planner, "Save for a home", "Monthly surplus: 500"
        )

        self.assertIs(result, expected)
        self.assertEqual([call[0] for call in calls.mock_calls], ["researcher.run", "planner.run"])
        research_prompt = calls.researcher.run.call_args.args[0]
        planning_prompt = calls.planner.run.call_args.args[0]
        self.assertIn("Save for a home", research_prompt)
        self.assertIn("Monthly surplus: 500", research_prompt)
        self.assertIn(research_prompt, planning_prompt)
        self.assertIn(calls.researcher.run.return_value.content, planning_prompt)
        self.assertEqual(calls.planner.run.call_args.kwargs, {"stream": False})

    def test_blank_inputs_do_not_call_either_agent(self):
        for goals, situation in [("", "Income 1000"), ("Save", "  \n")]:
            with self.subTest(goals=goals, situation=situation):
                researcher, planner = Mock(), Mock()
                with self.assertRaises(ValueError):
                    generate_financial_plan(researcher, planner, goals, situation)
                researcher.run.assert_not_called()
                planner.run.assert_not_called()

    def test_empty_research_does_not_generate_a_plan(self):
        for content in [None, "", " \n", []]:
            with self.subTest(content=content):
                researcher, planner = Mock(), Mock()
                researcher.run.return_value = SimpleNamespace(content=content)
                with self.assertRaises(RuntimeError):
                    generate_financial_plan(researcher, planner, "Save", "Income 1000")
                planner.run.assert_not_called()

    def test_failed_research_does_not_call_planner(self):
        researcher, planner = Mock(), Mock()
        researcher.run.side_effect = RuntimeError("Search unavailable")
        with self.assertRaisesRegex(RuntimeError, "Search unavailable"):
            generate_financial_plan(researcher, planner, "Save", "Income 1000")
        planner.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
