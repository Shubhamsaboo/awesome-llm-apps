import copy

import pytest

import agent


@pytest.fixture(autouse=True)
def battle():
    agent.configure_negotiation()
    agent.start_negotiation()
    yield
    agent.negotiation_state.reset()


def rejected_without_change(call):
    before = copy.deepcopy(vars(agent.negotiation_state))
    assert "error" in call()
    assert vars(agent.negotiation_state) == before


@pytest.mark.parametrize("action", ["accept", "counter", "reject", "walk"])
def test_seller_cannot_respond_without_a_pending_offer(action):
    rejected_without_change(lambda: agent.seller_respond(action, counter_amount=14000))


@pytest.mark.parametrize("amount", [0, -1, True, 12.5])
def test_invalid_offer_never_enters_history(amount):
    rejected_without_change(lambda: agent.buyer_make_offer(amount, "offer"))


def test_buyer_cannot_overwrite_a_pending_turn():
    agent.buyer_make_offer(11000, "offer")
    rejected_without_change(lambda: agent.buyer_make_offer(12000, "another offer"))


@pytest.mark.parametrize("action, amount", [
    ("unknown", None), ("counter", None), ("counter", 0), ("counter", -1),
    ("counter", True), ("counter", 12.5),
])
def test_invalid_seller_decision_leaves_offer_pending(action, amount):
    agent.buyer_make_offer(11000, "offer")
    rejected_without_change(lambda: agent.seller_respond(action, counter_amount=amount))


def test_seller_cannot_respond_twice_or_accept_a_previous_round_offer():
    agent.buyer_make_offer(11000, "offer")
    agent.seller_respond("counter", counter_amount=14000)
    rejected_without_change(lambda: agent.seller_respond("accept"))
    rejected_without_change(lambda: agent.seller_respond("reject"))


def test_alternating_offers_complete_at_the_current_price():
    assert agent.buyer_make_offer(11000, "offer")["status"] == "offer_made"
    assert agent.seller_respond("counter", counter_amount=14000)["counter_amount"] == 14000
    assert agent.buyer_make_offer(13000, "new offer")["round"] == 2
    result = agent.seller_respond("accept")
    assert result["outcome"] == "DEAL"
    assert result["final_price"] == 13000
    assert agent.negotiation_state.final_price == 13000
    assert agent.negotiation_state.status == "deal"
    assert len(agent.negotiation_state.rounds) == 4


def test_rejection_allows_a_new_offer_and_walking_ends_the_battle():
    agent.buyer_make_offer(11000, "offer")
    agent.seller_respond("reject")
    agent.buyer_make_offer(12000, "new offer")
    assert agent.seller_respond("walk")["outcome"] == "SELLER_WALKED"
    assert agent.negotiation_state.status == "no_deal"
