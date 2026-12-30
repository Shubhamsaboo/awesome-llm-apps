"""Run the lesson's real LoopAgent and session service with a fake model (no API key)."""

import unittest

import agent
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types


class FakeModel(BaseLlm):
    calls: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        self.calls += 1
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=f"plan {self.calls}")])
        )


class LoopStateTests(unittest.IsolatedAsyncioTestCase):
    async def run_loop(self, user_id, topic, target):
        agent.plan_refiner.model = FakeModel(model="fake")
        result = await agent.iterate_spec_until_acceptance(user_id, topic, target)
        self.assertEqual(result["final_plan"], f"plan {agent.plan_refiner.model.calls}")
        return result

    async def saved_state(self, user_id):
        session = await agent.session_service.get_session(
            app_name="loop_refinement_app", user_id=user_id, session_id=f"loop_refinement_{user_id}"
        )
        return session.state

    async def test_each_run_reports_its_own_iterations_and_target(self):
        for topic, target in [("first", 3), ("second", 5), ("third", 2)]:
            with self.subTest(topic=topic):
                result = await self.run_loop("rerun", topic, target)
                self.assertEqual(result["iterations"], target)
                self.assertEqual(result["stopped_reason"], "target_iterations")
                state = await self.saved_state("rerun")
                self.assertEqual(state["topic"], topic)
                self.assertEqual(state["target_iterations"], target)

    async def test_accepted_flag_stops_the_loop_early(self):
        await agent.session_service.create_session(
            app_name="loop_refinement_app",
            user_id="accepted",
            session_id="loop_refinement_accepted",
            state={"accepted": True},
        )
        result = await self.run_loop("accepted", "topic", 4)
        self.assertEqual(result["iterations"], 1)
        self.assertEqual(result["stopped_reason"], "accepted")

    async def test_max_iterations_still_caps_the_loop(self):
        result = await self.run_loop("capped", "topic", 50)
        self.assertEqual(result["iterations"], 10)
        self.assertEqual(result["stopped_reason"], "max_iterations_or_other")


if __name__ == "__main__":
    unittest.main()
