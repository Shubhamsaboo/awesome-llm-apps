import copy
import unittest

from ag_ui_adk.event_translator import EventTranslator
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.models.llm_request import LlmRequest
from google.adk.sessions import InMemorySessionService
from google.adk.tools import FunctionTool, ToolContext
from google.genai import types

import main


REPORT_KEYS = ("budget_analysis", "savings_strategy", "debt_reduction")


class ProfileReportsTest(unittest.IsolatedAsyncioTestCase):
    async def context(self):
        service = InMemorySessionService()
        session = await service.create_session(
            app_name="finance-test", user_id="user", state={
                "financial_data": {
                    "monthly_income": 8000,
                    "dependants": 2,
                    "manual_expenses": {"Housing": 2400, "Food": 700},
                    "debts": [{"name": "Car", "amount": 500, "interest_rate": 5}],
                },
                "budget_analysis": main.BudgetAnalysis(
                    total_expenses=3100, monthly_income=8000,
                    spending_categories=[], recommendations=[{
                        "category": "Food", "recommendation": "OLD-budget_analysis",
                    }],
                ).model_dump(),
                "savings_strategy": main.SavingsStrategy(
                    emergency_fund={
                        "recommended_amount": 9300, "current_status": "OLD-savings_strategy",
                    }, recommendations=[],
                ).model_dump(),
                "debt_reduction": main.DebtReduction(
                    total_debt=500, debts=[], payoff_plans={
                        "avalanche": {"total_interest": 15, "months_to_payoff": 6},
                        "snowball": {"total_interest": 15, "months_to_payoff": 6},
                    }, recommendations=[{
                        "title": "Payment", "description": "OLD-debt_reduction",
                    }],
                ).model_dump(),
                "conversation_marker": "keep me",
            },
        )
        invocation = InvocationContext(
            session_service=service, session=session,
            invocation_id="invocation", agent=main.coach_agent,
        )
        return ToolContext(invocation), service, session

    async def test_profile_changes_clear_reports_in_state_delta_and_later_prompts(self):
        patches = [
            {"monthly_income": 6000},
            {"dependants": 3},
            {"expenses_patch": {"Food": 800}},
            {"add_debts": [{"name": "Student", "amount": 1000, "interest_rate": 3}]},
            {"remove_debt_names": ["Car"]},
        ]
        tool = FunctionTool(main.update_financial_data)
        for patch in patches:
            with self.subTest(patch=patch):
                context, service, session = await self.context()
                previous_profile = copy.deepcopy(context.state["financial_data"])
                result = await tool.run_async(args=patch, tool_context=context)
                self.assertNotEqual(result["financial_data"], previous_profile)
                self.assertEqual(context.state["conversation_marker"], "keep me")
                for key in REPORT_KEYS:
                    self.assertIsNone(context.state[key])
                    self.assertIn(key, context.actions.state_delta)
                    self.assertIsNone(context.actions.state_delta[key])

                event = Event(author=main.coach_agent.name, actions=context.actions)
                translated = [item async for item in EventTranslator().translate(
                    event, thread_id="thread", run_id="run"
                )]
                patches_sent = [operation for item in translated
                                for operation in getattr(item, "delta", [])]
                for key in REPORT_KEYS:
                    self.assertIn({"op": "add", "path": f"/{key}", "value": None}, patches_sent)

                await service.append_event(session=session, event=event)
                restored = await service.get_session(
                    app_name=session.app_name, user_id=session.user_id, session_id=session.id
                )
                self.assertTrue(all(restored.state[key] is None for key in REPORT_KEYS))

                request = LlmRequest(config=types.GenerateContentConfig(system_instruction="Original instructions"))
                main.debt_agent.before_model_callback(context, request)
                prompt = request.config.system_instruction.parts[0].text
                self.assertNotIn("OLD-", prompt)
                self.assertIn("Original instructions", prompt)
                self.assertIn(main._safe_dumps(result["financial_data"]), prompt)

    async def test_noop_updates_preserve_completed_reports(self):
        for patch in [{}, {"monthly_income": 8000}, {"dependants": 2},
                      {"expenses_patch": {"Food": 700, "Housing": 2400}},
                      {"remove_debt_names": ["Unknown"]}]:
            with self.subTest(patch=patch):
                context, _, _ = await self.context()
                previous = copy.deepcopy(context.state.to_dict())
                await FunctionTool(main.update_financial_data).run_async(args=patch, tool_context=context)
                self.assertEqual(context.state.to_dict(), previous)
                self.assertTrue(all(key not in context.actions.state_delta for key in REPORT_KEYS))

    async def test_failed_profile_update_preserves_profile_and_reports(self):
        context, _, _ = await self.context()
        previous = copy.deepcopy(context.state.to_dict())
        with self.assertRaises(ValueError):
            main.update_financial_data(context, monthly_income=6000, expenses_patch={"Food": "invalid"})
        self.assertEqual(context.state.to_dict(), previous)
        self.assertEqual(context.actions.state_delta, {})


if __name__ == "__main__":
    unittest.main()
