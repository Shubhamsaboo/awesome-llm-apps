"""Offline FastAPI endpoint tests using TestClient and FakeListChatModel."""

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from api import create_app
from src.store import SupportStore


def test_health_and_orders_endpoints():
    client = TestClient(create_app(store=SupportStore(), llm=FakeListChatModel(responses=["ok"])))
    assert client.get("/health").json() == {"status": "ok"}
    orders = client.get("/orders").json()
    assert len(orders) == 5
    assert any(o["order_id"] == "ORD-1005" and o["currency"] == "INR" for o in orders)


def test_chat_and_supervisor_approve_flow():
    store = SupportStore()
    llm = FakeListChatModel(responses=["Supervisor approved the $249.00 refund for ORD-1002."])
    client = TestClient(create_app(store=store, llm=llm))

    res1 = client.post("/chat", json={"message": "Refund ORD-1002", "thread_id": "api-t1"})
    assert res1.status_code == 200
    body1 = res1.json()
    assert body1["status"] == "awaiting_approval"
    assert body1["pending_approval"]["order_id"] == "ORD-1002"

    res2 = client.post("/approve", json={"thread_id": "api-t1", "approved": True, "note": "Verified"})
    assert res2.status_code == 200
    body2 = res2.json()
    assert body2["status"] == "completed"
    assert "ORD-1002" in body2["reply"]
    assert store.orders["ORD-1002"].status == "refunded"
    assert len(client.get("/tickets").json()) == 1


def test_approve_without_pending_interrupt_returns_404():
    client = TestClient(create_app(store=SupportStore(), llm=FakeListChatModel(responses=["ok"])))
    res = client.post("/approve", json={"thread_id": "missing-thread", "approved": True})
    assert res.status_code == 404
