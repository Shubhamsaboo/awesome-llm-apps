"""Streamlit UI for the Multi-Turn LangGraph Support & Auto-Refund Escalation Agent."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command

from src.store import SupportStore, format_amount
from src.support_graph import build_support_graph, get_gemini_model_id, get_openai_model_id

load_dotenv()

DEFAULT_DB_PATH = Path(__file__).resolve().parent / ".data" / "support_agent.db"


def _init_state() -> None:
    if "store" not in st.session_state:
        st.session_state.store = SupportStore(db_path=DEFAULT_DB_PATH)
    if "provider" not in st.session_state:
        st.session_state.provider = "gemini"
    if "api_key" not in st.session_state:
        st.session_state.api_key = ""
    if "graph" not in st.session_state:
        st.session_state.graph = build_support_graph(
            store=st.session_state.store,
            provider=st.session_state.provider,
            api_key=st.session_state.api_key,
        )
    if "thread_id" not in st.session_state:
        st.session_state.thread_id = f"support-{uuid.uuid4().hex[:8]}"
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "pending_interrupt" not in st.session_state:
        st.session_state.pending_interrupt = None
    if "last_route" not in st.session_state:
        st.session_state.last_route = []
    if "feedback_saved_for_turn" not in st.session_state:
        st.session_state.feedback_saved_for_turn = set()


def _extract_interrupt(result: dict) -> dict | None:
    interrupts = result.get("__interrupt__")
    if not interrupts:
        return None
    first = interrupts[0]
    return first.value if hasattr(first, "value") else dict(first)


def _record_ai_reply(result: dict) -> None:
    route = result.get("route_history", [])
    st.session_state.last_route = route
    messages = result.get("messages") or []
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            reply = str(msg.content)
            st.session_state.chat_history.append({"role": "assistant", "content": reply, "route": route})
            if st.session_state.store.persistence:
                st.session_state.store.persistence.append_turn(
                    st.session_state.thread_id, "assistant", reply, route_history=route
                )
            break


def _start_new_topic() -> None:
    st.session_state.thread_id = f"support-{uuid.uuid4().hex[:8]}"
    st.session_state.chat_history = []
    st.session_state.pending_interrupt = None
    st.session_state.last_route = []


def _load_saved_thread(thread_id: str) -> None:
    st.session_state.thread_id = thread_id
    st.session_state.pending_interrupt = None
    if st.session_state.store.persistence:
        turns = st.session_state.store.persistence.load_thread_turns(thread_id)
        st.session_state.chat_history = [
            {"role": t["role"], "content": t["content"], "route": t["route_history"]} for t in turns
        ]
        st.session_state.last_route = turns[-1]["route_history"] if turns else []


def main() -> None:
    st.set_page_config(page_title="LangGraph Support & Escalation Agent", page_icon="🛟", layout="wide")
    _init_state()

    st.title("🛟 Multi-Turn Support & Auto-Refund Escalation Agent")
    st.caption(
        "Powered by LangGraph `StateGraph`, `MemorySaver`, local Policy RAG, Human-in-the-Loop `interrupt()`, and SQLite RL persistence."
    )

    with st.sidebar:
        st.header("Configuration")
        provider_label = st.selectbox("LLM Provider", ["Gemini (Free Tier)", "OpenAI"], index=0)
        selected_provider = "gemini" if provider_label.startswith("Gemini") else "openai"
        key_label = "Gemini API Key" if selected_provider == "gemini" else "OpenAI API Key"
        entered_key = st.text_input(key_label, type="password", placeholder="Uses env key if left blank")

        env_key = os.getenv("GEMINI_API_KEY" if selected_provider == "gemini" else "OPENAI_API_KEY", "")
        effective_key = entered_key.strip() or env_key.strip()
        if selected_provider != st.session_state.provider or effective_key != st.session_state.api_key:
            st.session_state.provider = selected_provider
            st.session_state.api_key = effective_key
            st.session_state.graph = build_support_graph(
                store=st.session_state.store,
                provider=selected_provider,
                api_key=effective_key,
            )

        st.text(f"Model: {get_gemini_model_id() if selected_provider == 'gemini' else get_openai_model_id()}")
        st.text(f"Thread ID: {st.session_state.thread_id}")

        if st.button("New Topic / Ticket", use_container_width=True):
            _start_new_topic()
            st.rerun()

        if st.session_state.store.persistence:
            saved_threads = st.session_state.store.persistence.list_threads()
            if saved_threads:
                chosen = st.selectbox("Saved Conversations", ["(current)"] + saved_threads, index=0)
                if chosen != "(current)" and chosen != st.session_state.thread_id:
                    _load_saved_thread(chosen)
                    st.rerun()

        st.divider()
        st.subheader("Sample Orders")
        for order in st.session_state.store.orders.values():
            st.markdown(f"- **{order.order_id}** ({order.item}) — `{format_amount(order.amount, order.currency)}` · `{order.status}`")

        st.subheader("Support Tickets")
        if not st.session_state.store.tickets:
            st.caption("No tickets created yet.")
        else:
            for t in st.session_state.store.tickets:
                st.markdown(f"- **{t.ticket_id}** [{t.priority}] `{t.order_id or '-'}`: {t.reason}")

    for idx, entry in enumerate(st.session_state.chat_history):
        with st.chat_message(entry["role"]):
            st.markdown(entry["content"])
            if (
                entry["role"] == "assistant"
                and idx == len(st.session_state.chat_history) - 1
                and idx > 0
                and st.session_state.chat_history[idx - 1]["role"] == "user"
            ):
                turn_key = f"{st.session_state.thread_id}:{idx}"
                if turn_key in st.session_state.feedback_saved_for_turn:
                    st.caption("Feedback saved for RL training.")
                elif st.session_state.store.persistence:
                    c1, c2, _ = st.columns([1, 1, 6])
                    user_prompt = st.session_state.chat_history[idx - 1]["content"]
                    route = entry.get("route") or []
                    if c1.button("👍 Helpful", key=f"up_{turn_key}"):
                        st.session_state.store.persistence.record_feedback(
                            st.session_state.thread_id, user_prompt, entry["content"], reward=1, route_history=route
                        )
                        st.session_state.feedback_saved_for_turn.add(turn_key)
                        st.rerun()
                    if c2.button("👎 Needs Fix", key=f"down_{turn_key}"):
                        st.session_state.store.persistence.record_feedback(
                            st.session_state.thread_id, user_prompt, entry["content"], reward=-1, route_history=route
                        )
                        st.session_state.feedback_saved_for_turn.add(turn_key)
                        st.rerun()

    if st.session_state.pending_interrupt:
        payload = st.session_state.pending_interrupt
        formatted_amt = format_amount(float(payload.get("amount") or 0), str(payload.get("currency") or "USD"))
        st.warning(
            f"**Supervisor Approval Required** — Order `{payload.get('order_id')}` "
            f"({formatted_amt}): {payload.get('reason')}"
        )
        note = st.text_input("Supervisor note (optional):", key="supervisor_note")
        col1, col2 = st.columns(2)
        config = {"configurable": {"thread_id": st.session_state.thread_id}}
        if col1.button("Approve", type="primary"):
            result = st.session_state.graph.invoke(Command(resume={"approved": True, "note": note}), config=config)
            st.session_state.pending_interrupt = None
            _record_ai_reply(result)
            st.rerun()
        if col2.button("Decline"):
            result = st.session_state.graph.invoke(Command(resume={"approved": False, "note": note}), config=config)
            st.session_state.pending_interrupt = None
            _record_ai_reply(result)
            st.rerun()
        return

    prompt = st.chat_input("Ask about an order (e.g. 'Check ORD-1001' or 'Refund ORD-1002')...")
    if prompt:
        if not st.session_state.api_key:
            st.error(f"Please enter your {'Gemini' if selected_provider == 'gemini' else 'OpenAI'} API key in the sidebar (or set it in .env).")
            return
        st.session_state.chat_history.append({"role": "user", "content": prompt})
        if st.session_state.store.persistence:
            st.session_state.store.persistence.append_turn(st.session_state.thread_id, "user", prompt)
        config = {"configurable": {"thread_id": st.session_state.thread_id}}
        try:
            result = st.session_state.graph.invoke({"messages": [HumanMessage(content=prompt)]}, config=config)
        except Exception as exc:
            st.session_state.chat_history.pop()
            st.error(f"Model call failed: {exc}")
            return
        pending = _extract_interrupt(result)
        if pending:
            st.session_state.pending_interrupt = pending
        else:
            _record_ai_reply(result)
        st.rerun()


if __name__ == "__main__":
    main()
