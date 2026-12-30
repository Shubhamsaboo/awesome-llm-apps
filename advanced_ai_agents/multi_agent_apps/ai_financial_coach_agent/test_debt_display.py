import unittest
from unittest.mock import patch

import ai_financial_coach_agent as coach


class DebtDisplayTests(unittest.TestCase):
    def test_no_debts_shows_zero_without_payoff_charts(self):
        plan = {'total_debt': 0, 'debts': [], 'payoff_plans': {}}
        with patch.object(coach, 'st') as ui:
            coach.display_debt_reduction(plan)

        ui.metric.assert_called_once_with('Total Debt', '$0.00')
        ui.info.assert_called_once_with('No debts to display.')
        ui.plotly_chart.assert_not_called()
        ui.tabs.assert_not_called()

    def test_one_debt_still_shows_its_balance(self):
        debt = {'name': 'Example', 'amount': 250, 'interest_rate': 5}
        with patch.object(coach, 'st') as ui:
            coach.display_debt_reduction({'total_debt': 250, 'debts': [debt]})

        chart = ui.plotly_chart.call_args.args[0]
        self.assertEqual(list(chart.data[0].x), ['Example'])
        self.assertEqual(list(chart.data[0].y), [250])
