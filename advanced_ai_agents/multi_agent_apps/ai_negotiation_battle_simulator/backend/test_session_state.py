"""Exercise session ownership through the real ADK runner and registered tools."""

import asyncio
import json

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types

import agent


class ToolCallModel(BaseLlm):
    """Replace only the external model with deterministic function calls."""

    model: str = "test-tool-calls"

    async def generate_content_async(self, llm_request, stream=False):
        latest = llm_request.contents[-1]
        if any(part.function_response for part in latest.parts):
            content = types.Content(role="model", parts=[types.Part(text="Done")])
        else:
            request = json.loads(latest.parts[0].text)
            content = types.Content(role="model", parts=[types.Part(
                function_call=types.FunctionCall(
                    name=request["name"], args=request["args"]
                )
            )])
        yield LlmResponse(content=content)


async def invoke(runner, session_id, name, **args):
    message = types.Content(role="user", parts=[types.Part(
        text=json.dumps({"name": name, "args": args})
    )])
    responses = []
    async for event in runner.run_async(
        user_id="battle_user", session_id=session_id, new_message=message
    ):
        for part in event.content.parts if event.content else []:
            if part.function_response:
                responses.append(part.function_response.response)
    assert len(responses) == 1
    return responses[0]


def test_interleaved_sessions_keep_their_own_offers_and_deals():
    async def run():
        test_agent = LlmAgent(
            name="NegotiationSessionTest", model=ToolCallModel(),
            tools=agent.negotiation_agent.tools,
        )
        async with InMemoryRunner(agent=test_agent, app_name="negotiation_test") as runner:
            for session_id in ("car", "guitar", "new"):
                await runner.session_service.create_session(
                    app_name="negotiation_test", user_id="battle_user",
                    session_id=session_id,
                )
            await invoke(runner, "car", "configure_negotiation")
            await invoke(runner, "car", "start_negotiation")
            await invoke(runner, "car", "buyer_make_offer", offer_amount=11000,
                         message="car offer")
            await invoke(runner, "guitar", "configure_negotiation",
                         scenario_id="vintage_guitar", buyer_personality="desperate_dan")
            fresh = await invoke(runner, "new", "get_negotiation_state")
            assert fresh["status"] == "setup"
            assert fresh["rounds"] == []
            assert "error" in await invoke(runner, "new", "seller_respond", action="accept")

            car = await invoke(runner, "car", "get_negotiation_state")
            assert car["status"] == "negotiating"
            assert car["rounds"][0]["offer_amount"] == 11000
            assert car["rounds"][0]["message"] == "car offer"
            await invoke(runner, "guitar", "start_negotiation")
            await invoke(runner, "guitar", "buyer_make_offer", offer_amount=1500,
                         message="guitar offer")
            deal = await invoke(runner, "car", "seller_respond", action="accept")
            assert deal["final_price"] == 11000
            guitar = await invoke(runner, "guitar", "get_negotiation_state")
            assert guitar["status"] == "negotiating"
            assert len(guitar["rounds"]) == 1
            assert guitar["rounds"][0]["offer_amount"] == 1500

            await invoke(runner, "guitar", "configure_negotiation")
            car = await invoke(runner, "car", "get_negotiation_state")
            assert car["status"] == "deal"
            assert car["final_price"] == 11000
            assert len(car["rounds"]) == 2

    asyncio.run(run())


def test_session_state_survives_restoring_a_json_snapshot_in_a_new_runner():
    async def run():
        test_agent = LlmAgent(
            name="NegotiationPersistenceTest", model=ToolCallModel(),
            tools=agent.negotiation_agent.tools,
        )
        async with InMemoryRunner(agent=test_agent, app_name="negotiation_test") as runner:
            await runner.session_service.create_session(
                app_name="negotiation_test", user_id="battle_user", session_id="car"
            )
            await invoke(runner, "car", "configure_negotiation")
            await invoke(runner, "car", "start_negotiation")
            await invoke(runner, "car", "buyer_make_offer", offer_amount=11000, message="offer")
            stored = await runner.session_service.get_session(
                app_name="negotiation_test", user_id="battle_user", session_id="car"
            )
            # A serializable state snapshot must contain the pending offer.
            saved_state = json.loads(json.dumps(stored.state))

        async with InMemoryRunner(agent=test_agent, app_name="negotiation_test") as restored:
            await restored.session_service.create_session(
                app_name="negotiation_test", user_id="battle_user", session_id="car",
                state=saved_state,
            )
            current = await invoke(restored, "car", "get_negotiation_state")
            assert current["status"] == "negotiating"
            assert current["rounds"][0]["offer_amount"] == 11000
            assert saved_state  # The history must be stored, not process-global.
            result = await invoke(restored, "car", "seller_respond", action="accept")
            assert result["final_price"] == 11000

    asyncio.run(run())
