import copy

import pytest
from google.adk.agents.invocation_context import InvocationContext
from google.adk.sessions import InMemorySessionService, Session
from google.adk.tools import ToolContext

import agent


@pytest.fixture
def battle():
    context = ToolContext(InvocationContext(
        session_service=InMemorySessionService(), invocation_id="test",
        agent=agent.negotiation_agent,
        session=Session(id="battle", app_name="negotiation_test", user_id="test"),
    ))
    agent.configure_negotiation(tool_context=context)
    agent.start_negotiation(tool_context=context)
    return context


def rejected_without_change(battle, call):
    before = copy.deepcopy(battle.state.to_dict())
    assert "error" in call()
    assert battle.state.to_dict() == before


@pytest.mark.parametrize("action", ["accept", "counter", "reject", "walk"])
def test_seller_cannot_respond_without_a_pending_offer(battle, action):
    rejected_without_change(battle, lambda: agent.seller_respond(action, counter_amount=14000, tool_context=battle))


@pytest.mark.parametrize("amount", [0, -1, True, 12.5])
def test_invalid_offer_never_enters_history(battle, amount):
    rejected_without_change(battle, lambda: agent.buyer_make_offer(amount, "offer", tool_context=battle))


def test_buyer_cannot_overwrite_a_pending_turn(battle):
    agent.buyer_make_offer(11000, "offer", tool_context=battle)
    rejected_without_change(battle, lambda: agent.buyer_make_offer(12000, "another offer", tool_context=battle))


@pytest.mark.parametrize("action, amount", [
    ("unknown", None), ("counter", None), ("counter", 0), ("counter", -1),
    ("counter", True), ("counter", 12.5),
])
def test_invalid_seller_decision_leaves_offer_pending(battle, action, amount):
    agent.buyer_make_offer(11000, "offer", tool_context=battle)
    rejected_without_change(battle, lambda: agent.seller_respond(action, counter_amount=amount, tool_context=battle))


def test_seller_cannot_respond_twice_or_accept_a_previous_round_offer(battle):
    agent.buyer_make_offer(11000, "offer", tool_context=battle)
    agent.seller_respond("counter", counter_amount=14000, tool_context=battle)
    rejected_without_change(battle, lambda: agent.seller_respond("accept", tool_context=battle))
    rejected_without_change(battle, lambda: agent.seller_respond("reject", tool_context=battle))


def test_alternating_offers_complete_at_the_current_price(battle):
    assert agent.buyer_make_offer(11000, "offer", tool_context=battle)["status"] == "offer_made"
    assert agent.seller_respond("counter", counter_amount=14000, tool_context=battle)["counter_amount"] == 14000
    assert agent.buyer_make_offer(13000, "new offer", tool_context=battle)["round"] == 2
    result = agent.seller_respond("accept", tool_context=battle)
    assert result["outcome"] == "DEAL"
    assert result["final_price"] == 13000
    assert agent.get_negotiation_state(tool_context=battle)["final_price"] == 13000
    assert agent.get_negotiation_state(tool_context=battle)["status"] == "deal"
    assert len(agent.get_negotiation_state(tool_context=battle)["rounds"]) == 4


def test_rejection_allows_a_new_offer_and_walking_ends_the_battle(battle):
    agent.buyer_make_offer(11000, "offer", tool_context=battle)
    agent.seller_respond("reject", tool_context=battle)
    agent.buyer_make_offer(12000, "new offer", tool_context=battle)
    assert agent.seller_respond("walk", tool_context=battle)["outcome"] == "SELLER_WALKED"
    assert agent.get_negotiation_state(tool_context=battle)["status"] == "no_deal"
