"""Offline unit tests for SupportStore and local policy RAG."""

import os
from unittest.mock import patch

from src.policy_rag import retrieve_policies
from src.store import SupportStore, extract_order_id, format_amount, get_refund_threshold


def test_extract_order_id():
    assert extract_order_id("Please check ord-1001 for me") == "ORD-1001"
    assert extract_order_id("No order mentioned") is None


def test_auto_refund_within_threshold():
    store = SupportStore()
    result = store.evaluate_refund("ORD-1001", threshold=50.0)
    assert result["eligible"] is True
    assert result["auto_approved"] is True
    assert result["requires_approval"] is False
    assert store.orders["ORD-1001"].status == "refunded"
    assert len(store.tickets) == 1


def test_high_value_refund_requires_supervisor_approval():
    store = SupportStore()
    result = store.evaluate_refund("ORD-1002", threshold=50.0)
    assert result["eligible"] is True
    assert result["auto_approved"] is False
    assert result["requires_approval"] is True
    assert store.orders["ORD-1002"].status == "delivered"

    final = store.finalize_approved_refund("ORD-1002", approved=True, reviewer_note="Verified damage photo")
    assert final["approved"] is True
    assert store.orders["ORD-1002"].status == "refunded"


def test_non_refundable_and_in_transit_orders():
    store = SupportStore()
    non_ref = store.evaluate_refund("ORD-1004", threshold=50.0)
    assert non_ref["eligible"] is False

    in_transit = store.evaluate_refund("ORD-1003", threshold=50.0)
    assert in_transit["eligible"] is False
    assert in_transit["ticket"]["priority"] == "P2"


def test_get_refund_threshold_env_override():
    with patch.dict(os.environ, {"REFUND_APPROVAL_THRESHOLD": "75.5"}, clear=True):
        assert get_refund_threshold("USD") == 75.5
    with patch.dict(os.environ, {"REFUND_APPROVAL_THRESHOLD": "invalid"}, clear=True):
        assert get_refund_threshold("USD") == 50.0
    assert get_refund_threshold("INR") == 4000.0


def test_inr_order_auto_refund_within_inr_threshold():
    store = SupportStore()
    result = store.evaluate_refund("ORD-1005")
    assert result["eligible"] is True
    assert result["auto_approved"] is True
    assert result["currency"] == "INR"
    assert format_amount(result["amount"], result["currency"]) == "₹2499.00"
    assert store.orders["ORD-1005"].status == "refunded"


def test_retrieve_policies_ranks_relevant_section():
    chunks = retrieve_policies("What is the auto-approval refund threshold?")
    assert chunks
    assert any("Auto-Approval Threshold" in chunk.section for chunk in chunks)
