"""LangGraph multi-turn support & auto-refund escalation workflow."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt

from src.policy_rag import retrieve_policies
from src.store import SupportStore, extract_order_id

DEFAULT_OPENAI_MODEL = "gpt-6-luna"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def get_openai_model_id() -> str:
    """Return the configured OpenAI model ID from OPENAI_MODEL, or the default."""
    return (os.getenv("OPENAI_MODEL") or "").strip() or DEFAULT_OPENAI_MODEL


def get_gemini_model_id() -> str:
    """Return the configured Gemini model ID from GEMINI_MODEL, or the default."""
    return (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL


def build_chat_model(provider: str | None = None, api_key: str | None = None) -> BaseChatModel:
    """Create a chat model for the selected provider ('gemini' or 'openai')."""
    chosen = (provider or "").strip().lower()
    if not chosen:
        chosen = "gemini" if (os.getenv("GEMINI_API_KEY") and not os.getenv("OPENAI_API_KEY")) else "openai"
    if chosen == "gemini":
        resolved_key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip() or None
        return ChatGoogleGenerativeAI(
            model=get_gemini_model_id(),
            google_api_key=resolved_key,
            temperature=0,
        )
    resolved_key = (api_key or os.getenv("OPENAI_API_KEY") or "").strip() or None
    return ChatOpenAI(model=get_openai_model_id(), api_key=resolved_key, temperature=0)


class SupportState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    intent: str
    order_id: str | None
    policy_context: str
    tool_result: dict[str, Any]
    needs_human_approval: bool
    route_history: list[str]


def _extract_text_content(content: Any) -> str:
    """Normalize string or multimodal/reasoning block-list message content to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") in (None, "text", "output_text") and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(part for part in parts if part).strip()
    return str(content)


def _classify_intent_deterministic(text: str) -> str:
    lower = (text or "").lower()
    has_order_id = extract_order_id(text) is not None
    if any(word in lower for word in ("supervisor", "manager", "human", "escalate")):
        return "escalation"
    if not has_order_id and any(word in lower for word in ("policy", "window", "sla", "shipping", "days", "delivery")):
        return "policy_question"
    if any(word in lower for word in ("refund", "return", "money back", "reimburse")):
        return "refund_request"
    if any(word in lower for word in ("order", "status", "track", "where is", "ord-")):
        return "order_lookup"
    return "general_help"


def build_support_graph(
    store: SupportStore | None = None,
    llm: BaseChatModel | None = None,
    policies_dir: Path | None = None,
    checkpointer: MemorySaver | None = None,
    provider: str | None = None,
    api_key: str | None = None,
):
    """Build and compile the LangGraph support & escalation StateGraph."""
    active_store = store or SupportStore()
    active_checkpointer = checkpointer or MemorySaver()

    def _get_llm() -> BaseChatModel:
        if llm is not None:
            return llm
        return build_chat_model(provider=provider, api_key=api_key)

    def classify_intent_node(state: SupportState) -> dict[str, Any]:
        last_user = ""
        for msg in reversed(state["messages"]):
            if isinstance(msg, HumanMessage):
                last_user = str(msg.content)
                break

        intent = _classify_intent_deterministic(last_user)
        found_order = extract_order_id(last_user) or state.get("order_id")
        history = list(state.get("route_history") or [])
        history.append("classify_intent")
        return {
            "intent": intent,
            "order_id": found_order,
            "tool_result": {},
            "needs_human_approval": False,
            "route_history": history,
        }

    def policy_rag_node(state: SupportState) -> dict[str, Any]:
        last_user = ""
        for msg in reversed(state["messages"]):
            if isinstance(msg, HumanMessage):
                last_user = str(msg.content)
                break
        chunks = retrieve_policies(f"{state['intent']} {last_user}", policies_dir=policies_dir, top_k=3)
        formatted = "\n\n".join(f"[{c.section}]\n{c.content}" for c in chunks)
        history = list(state.get("route_history") or [])
        history.append("policy_rag")
        return {"policy_context": formatted, "route_history": history}

    def route_after_policy(state: SupportState) -> str:
        if state["intent"] in {"order_lookup", "refund_request", "escalation"}:
            return "execute_tool"
        return "respond"

    def execute_tool_node(state: SupportState) -> dict[str, Any]:
        intent = state["intent"]
        order_id = state.get("order_id")
        history = list(state.get("route_history") or [])
        history.append("execute_tool")

        if intent == "escalation":
            ticket = active_store.create_ticket(order_id, "P1", "Customer requested human supervisor escalation.")
            return {
                "tool_result": {"action": "escalate", "ticket": ticket, "reason": f"Escalation ticket {ticket['ticket_id']} created."},
                "needs_human_approval": True,
                "route_history": history,
            }

        if not order_id:
            return {
                "tool_result": {"action": intent, "missing_order_id": True, "reason": "Please share your order ID (e.g., ORD-1001) so I can check it."},
                "needs_human_approval": False,
                "route_history": history,
            }

        if intent == "order_lookup":
            result = active_store.lookup_order(order_id)
            return {"tool_result": {"action": "order_lookup", **result}, "needs_human_approval": False, "route_history": history}

        result = active_store.evaluate_refund(order_id)
        return {
            "tool_result": {"action": "refund_request", **result},
            "needs_human_approval": bool(result.get("requires_approval")),
            "route_history": history,
        }

    def route_after_tool(state: SupportState) -> str:
        return "human_escalation" if state.get("needs_human_approval") else "respond"

    def human_escalation_node(state: SupportState) -> dict[str, Any]:
        tool_result = state.get("tool_result") or {}
        order_id = state.get("order_id")
        decision = interrupt(
            {
                "type": "supervisor_approval",
                "intent": state["intent"],
                "order_id": order_id,
                "amount": tool_result.get("amount"),
                "currency": tool_result.get("currency", "USD"),
                "reason": tool_result.get("reason", "Supervisor review requested."),
            }
        )
        approved = bool(isinstance(decision, dict) and decision.get("approved"))
        note = str(decision.get("note", "")) if isinstance(decision, dict) else ""

        history = list(state.get("route_history") or [])
        history.append("human_escalation")

        if state["intent"] == "refund_request" and order_id:
            final_result = active_store.finalize_approved_refund(order_id, approved=approved, reviewer_note=note)
            return {
                "tool_result": {"action": "human_refund_review", **final_result},
                "needs_human_approval": False,
                "route_history": history,
            }

        return {
            "tool_result": {
                "action": "human_escalation_review",
                "approved": approved,
                "note": note,
                "reason": f"Human supervisor reviewed escalation ({'resolved' if approved else 'pending follow-up'}). {note}".strip(),
            },
            "needs_human_approval": False,
            "route_history": history,
        }

    def respond_node(state: SupportState) -> dict[str, Any]:
        history = list(state.get("route_history") or [])
        history.append("respond")
        model = _get_llm()
        system_prompt = (
            "You are a concise, helpful customer support agent. "
            "Ground your answer strictly in the retrieved policy context and tool output below. "
            "Do not invent order statuses, refund amounts, or policy rules.\n\n"
            f"Intent: {state.get('intent')}\n"
            f"Order ID: {state.get('order_id')}\n"
            f"Policy Context:\n{state.get('policy_context') or 'None'}\n\n"
            f"Tool Output:\n{json.dumps(state.get('tool_result') or {}, indent=2)}"
        )
        response = model.invoke([SystemMessage(content=system_prompt), *state["messages"]])
        raw_content = response.content if isinstance(response, AIMessage) else response
        reply_text = _extract_text_content(raw_content)
        return {"messages": [AIMessage(content=reply_text)], "route_history": history}

    graph = StateGraph(SupportState)
    graph.add_node("classify_intent", classify_intent_node)
    graph.add_node("policy_rag", policy_rag_node)
    graph.add_node("execute_tool", execute_tool_node)
    graph.add_node("human_escalation", human_escalation_node)
    graph.add_node("respond", respond_node)

    graph.add_edge(START, "classify_intent")
    graph.add_edge("classify_intent", "policy_rag")
    graph.add_conditional_edges("policy_rag", route_after_policy, {"execute_tool": "execute_tool", "respond": "respond"})
    graph.add_conditional_edges("execute_tool", route_after_tool, {"human_escalation": "human_escalation", "respond": "respond"})
    graph.add_edge("human_escalation", "respond")
    graph.add_edge("respond", END)

    return graph.compile(checkpointer=active_checkpointer)
