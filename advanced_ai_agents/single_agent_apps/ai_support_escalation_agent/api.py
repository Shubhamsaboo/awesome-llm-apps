"""FastAPI REST API wrapper for integrating the LangGraph support agent from any SDK or frontend."""

from __future__ import annotations

import uuid
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field

from src.store import SupportStore
from src.support_graph import build_support_graph

load_dotenv()


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Customer message")
    thread_id: str | None = Field(default=None, description="Conversation thread ID for multi-turn memory")


class ApproveRequest(BaseModel):
    thread_id: str = Field(..., min_length=1, description="Paused conversation thread ID")
    approved: bool = Field(..., description="Whether the supervisor approved the action")
    note: str = Field(default="", description="Optional supervisor note")


class FeedbackRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    prompt: str = Field(..., min_length=1)
    response: str = Field(..., min_length=1)
    reward: int = Field(..., ge=-1, le=1, description="1 for helpful, -1 for needs improvement")
    route_history: list[str] = Field(default_factory=list)
    note: str = Field(default="")


class ChatResponse(BaseModel):
    thread_id: str
    status: str  # completed | awaiting_approval
    reply: str | None = None
    pending_approval: dict[str, Any] | None = None
    route_history: list[str] = Field(default_factory=list)


def _extract_interrupt(result: dict[str, Any]) -> dict[str, Any] | None:
    interrupts = result.get("__interrupt__")
    if not interrupts:
        return None
    first = interrupts[0]
    return first.value if hasattr(first, "value") else dict(first)


def _extract_reply(result: dict[str, Any]) -> str | None:
    for msg in reversed(result.get("messages") or []):
        if isinstance(msg, AIMessage):
            return str(msg.content)
    return None


def create_app(store: SupportStore | None = None, llm: BaseChatModel | None = None) -> FastAPI:
    """Create the FastAPI app with an isolated store and optional injected LLM."""
    active_store = store or SupportStore()
    graph = build_support_graph(store=active_store, llm=llm)

    api = FastAPI(
        title="LangGraph Support & Auto-Refund Escalation API",
        version="0.1.0",
        description="REST interface for multi-turn support, multi-currency auto-refunds, and human-in-the-loop approval.",
    )

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/orders")
    def list_orders() -> list[dict[str, Any]]:
        return [active_store.lookup_order(order_id) for order_id in active_store.orders]

    @api.get("/tickets")
    def list_tickets() -> list[dict[str, Any]]:
        return [
            {
                "ticket_id": t.ticket_id,
                "order_id": t.order_id,
                "priority": t.priority,
                "reason": t.reason,
                "status": t.status,
                "created_at": t.created_at,
            }
            for t in active_store.tickets
        ]

    @api.post("/chat", response_model=ChatResponse)
    def chat(payload: ChatRequest) -> ChatResponse:
        thread_id = payload.thread_id or f"support-{uuid.uuid4().hex[:8]}"
        config = {"configurable": {"thread_id": thread_id}}
        result = graph.invoke({"messages": [HumanMessage(content=payload.message)]}, config=config)
        pending = _extract_interrupt(result)
        if pending:
            return ChatResponse(
                thread_id=thread_id,
                status="awaiting_approval",
                pending_approval=pending,
                route_history=result.get("route_history", []),
            )
        return ChatResponse(
            thread_id=thread_id,
            status="completed",
            reply=_extract_reply(result),
            route_history=result.get("route_history", []),
        )

    @api.post("/approve", response_model=ChatResponse)
    def approve(payload: ApproveRequest) -> ChatResponse:
        config = {"configurable": {"thread_id": payload.thread_id}}
        state = graph.get_state(config)
        if not state or not state.next:
            raise HTTPException(status_code=404, detail=f"No pending approval found for thread '{payload.thread_id}'.")

        result = graph.invoke(
            Command(resume={"approved": payload.approved, "note": payload.note}),
            config=config,
        )
        return ChatResponse(
            thread_id=payload.thread_id,
            status="completed",
            reply=_extract_reply(result),
            route_history=result.get("route_history", []),
        )

    @api.post("/feedback")
    def record_feedback(payload: FeedbackRequest) -> dict[str, Any]:
        if not active_store.persistence:
            raise HTTPException(status_code=400, detail="Persistence is not enabled on this store.")
        feedback_id = active_store.persistence.record_feedback(
            thread_id=payload.thread_id,
            prompt=payload.prompt,
            response=payload.response,
            reward=payload.reward,
            route_history=payload.route_history,
            note=payload.note,
        )
        return {"recorded": True, "id": feedback_id}

    @api.get("/rl-dataset")
    def export_rl_dataset() -> dict[str, Any]:
        if not active_store.persistence:
            return {"count": 0, "records": []}
        records = active_store.persistence.load_feedback()
        return {"count": len(records), "records": records}

    return api


app = create_app()
