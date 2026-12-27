"""Offline tests for SQLite persistence and RLHF feedback dataset export."""

import json

from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from api import create_app
from src.store import SupportStore


def test_sqlite_persistence_survives_restart(tmp_path):
    db_file = tmp_path / "support.db"
    store1 = SupportStore(db_path=db_file)
    res = store1.evaluate_refund("ORD-1001", threshold=50.0)
    assert res["auto_approved"] is True
    assert store1.persistence is not None

    store1.persistence.append_turn("thread-a", "user", "Check ORD-1001")
    store1.persistence.append_turn("thread-a", "assistant", "Refunded ORD-1001", route_history=["classify_intent", "respond"])
    store1.persistence.record_feedback("thread-a", "Check ORD-1001", "Refunded ORD-1001", reward=1, route_history=["classify_intent", "respond"])

    # Simulate fresh process / browser reopen
    store2 = SupportStore(db_path=db_file)
    assert store2.orders["ORD-1001"].status == "refunded"
    assert len(store2.tickets) == 1
    assert store2.persistence is not None
    assert store2.persistence.list_threads() == ["thread-a"]
    assert len(store2.persistence.load_thread_turns("thread-a")) == 2

    jsonl = store2.persistence.export_rl_jsonl()
    record = json.loads(jsonl.splitlines()[0])
    assert record["reward"] == 1
    assert record["prompt"] == "Check ORD-1001"


def test_api_feedback_and_rl_dataset_endpoints(tmp_path):
    db_file = tmp_path / "api_support.db"
    store = SupportStore(db_path=db_file)
    client = TestClient(create_app(store=store, llm=FakeListChatModel(responses=["ok"])))

    res = client.post(
        "/feedback",
        json={
            "thread_id": "t-1",
            "prompt": "What is the return window?",
            "response": "30 days for unused items.",
            "reward": 1,
            "route_history": ["classify_intent", "policy_rag", "respond"],
        },
    )
    assert res.status_code == 200
    assert res.json()["recorded"] is True

    dataset = client.get("/rl-dataset").json()
    assert dataset["count"] == 1
    assert dataset["records"][0]["reward"] == 1
