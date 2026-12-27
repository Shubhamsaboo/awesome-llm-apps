"""Offline tests for the LangGraph support & escalation StateGraph."""

import os
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from src.store import SupportStore
from src.support_graph import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OPENAI_MODEL,
    _extract_text_content,
    build_chat_model,
    build_support_graph,
    get_gemini_model_id,
    get_openai_model_id,
)


def test_extract_text_content_handles_gemini_and_openai_block_lists():
    gemini_blocks = [
        {"type": "text", "text": "Our return window is 30 days.", "extras": {"signature": "abc123"}},
    ]
    openai_blocks = [
        {"type": "reasoning", "summary": [], "text": "internal thought"},
        {"type": "output_text", "text": "Your refund is approved."},
    ]
    assert _extract_text_content(gemini_blocks) == "Our return window is 30 days."
    assert _extract_text_content(openai_blocks) == "Your refund is approved."
    assert _extract_text_content("Plain text") == "Plain text"


def test_openai_model_env_configuration():
    with patch.dict(os.environ, {}, clear=True):
        assert get_openai_model_id() == DEFAULT_OPENAI_MODEL
        assert get_gemini_model_id() == DEFAULT_GEMINI_MODEL
    with patch.dict(os.environ, {"OPENAI_MODEL": "gpt-5-mini", "GEMINI_MODEL": "gemini-2.5-pro"}, clear=True):
        assert get_openai_model_id() == "gpt-5-mini"
        assert get_gemini_model_id() == "gemini-2.5-pro"


def test_build_chat_model_selects_gemini_or_openai():
    with (
        patch.dict(os.environ, {"GEMINI_API_KEY": "gem-test"}, clear=True),
        patch("src.support_graph.ChatGoogleGenerativeAI") as mock_gemini,
    ):
        build_chat_model()
        mock_gemini.assert_called_once_with(
            model=DEFAULT_GEMINI_MODEL,
            google_api_key="gem-test",
            temperature=0,
        )

    with (
        patch.dict(os.environ, {"OPENAI_API_KEY": "oa-test"}, clear=True),
        patch("src.support_graph.ChatOpenAI") as mock_openai,
    ):
        build_chat_model()
        mock_openai.assert_called_once_with(model=DEFAULT_OPENAI_MODEL, api_key="oa-test", temperature=0)

    with (
        patch.dict(os.environ, {}, clear=True),
        patch("src.support_graph.ChatGoogleGenerativeAI") as mock_gemini,
    ):
        build_chat_model(provider="gemini", api_key="session-only-key")
        mock_gemini.assert_called_once_with(
            model=DEFAULT_GEMINI_MODEL,
            google_api_key="session-only-key",
            temperature=0,
        )
        assert "GEMINI_API_KEY" not in os.environ


def test_policy_question_routes_without_tool():
    llm = FakeListChatModel(responses=["Damaged items can be returned within 14 days."])
    graph = build_support_graph(store=SupportStore(), llm=llm)
    result = graph.invoke(
        {"messages": [HumanMessage(content="What is your return policy window?")]},
        config={"configurable": {"thread_id": "policy-thread"}},
    )
    assert result["route_history"] == ["classify_intent", "policy_rag", "respond"]
    assert isinstance(result["messages"][-1], AIMessage)
    assert "14 days" in result["messages"][-1].content


def test_multi_turn_memory_remembers_order_id_for_auto_refund():
    store = SupportStore()
    llm = FakeListChatModel(
        responses=[
            "Order ORD-1001 (Wireless Keyboard, $39.00) was delivered 5 days ago.",
            "Your $39.00 refund for ORD-1001 has been auto-approved.",
        ]
    )
    graph = build_support_graph(store=store, llm=llm)
    cfg = {"configurable": {"thread_id": "multi-turn-1"}}

    turn1 = graph.invoke({"messages": [HumanMessage(content="Check order ORD-1001")]}, config=cfg)
    assert turn1["order_id"] == "ORD-1001"
    assert turn1["route_history"] == ["classify_intent", "policy_rag", "execute_tool", "respond"]

    turn2 = graph.invoke({"messages": [HumanMessage(content="Please refund it")]}, config=cfg)
    assert turn2["order_id"] == "ORD-1001"
    assert store.orders["ORD-1001"].status == "refunded"


def test_high_value_refund_triggers_interrupt_and_resumes():
    store = SupportStore()
    llm = FakeListChatModel(responses=["Supervisor approved your $249.00 refund for ORD-1002."])
    graph = build_support_graph(store=store, llm=llm)
    cfg = {"configurable": {"thread_id": "interrupt-thread"}}

    paused = graph.invoke(
        {"messages": [HumanMessage(content="I want a refund for ORD-1002")]},
        config=cfg,
    )
    assert "__interrupt__" in paused
    assert store.orders["ORD-1002"].status == "delivered"

    resumed = graph.invoke(
        Command(resume={"approved": True, "note": "Approved by lead"}),
        config=cfg,
    )
    assert "__interrupt__" not in resumed
    assert resumed["route_history"][-2:] == ["human_escalation", "respond"]
    assert store.orders["ORD-1002"].status == "refunded"
    assert len(store.tickets) == 1
