import unittest
from unittest.mock import patch

import llm_panel_agent_team as panel


class ModelRosterTests(unittest.TestCase):
    def test_invalid_rosters_are_rejected_before_any_paid_request(self):
        for models in ([], ["model-a", "model-a"], ["model-a", ""], [" "]):
            with self.subTest(models=models), patch.object(
                panel, "ask", side_effect=lambda _c, m, _p, _t: panel.Answer(m, text="review")
            ) as ask:
                with self.assertRaises(ValueError):
                    panel.round_one(object(), models, "review", 10)
                ask.assert_not_called()

    def test_valid_models_keep_input_order_and_independent_usage(self):
        def answer(_client, model, _prompt, _timeout):
            return panel.Answer(model, text=model, cost=0.01)

        with patch.object(panel, "ask", side_effect=answer) as ask:
            results = panel.round_one(object(), ["model-b", "model-a"], "review", 10)
        self.assertEqual([a.model for a in results], ["model-b", "model-a"])
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(sum(a.cost for a in results), 0.02)

    def test_full_letter_capacity_is_accepted(self):
        models = [f"model-{i}" for i in range(27)]
        with patch.object(panel, "ask", side_effect=lambda _c, m, _p, _t: panel.Answer(m)):
            self.assertEqual(len(panel.round_one(object(), models, "review", 10)), 27)


if __name__ == "__main__":
    unittest.main()
