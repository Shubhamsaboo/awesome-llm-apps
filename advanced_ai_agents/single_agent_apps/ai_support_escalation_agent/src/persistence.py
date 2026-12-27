"""SQLite persistence for orders, tickets, conversation threads, and RL feedback pairs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SqlitePersistence:
    """Lightweight SQLite store so sessions, tickets, and RL feedback survive restarts."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    customer_name TEXT NOT NULL,
                    item TEXT NOT NULL,
                    amount REAL NOT NULL,
                    status TEXT NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    days_since_delivery INTEGER,
                    refundable INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS tickets (
                    ticket_id TEXT PRIMARY KEY,
                    order_id TEXT,
                    priority TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    thread_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    route_history TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rl_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    thread_id TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    response TEXT NOT NULL,
                    route_history TEXT NOT NULL DEFAULT '[]',
                    reward INTEGER NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )

    def seed_orders_if_empty(self, orders: list[dict[str, Any]]) -> None:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            if count == 0:
                conn.executemany(
                    """
                    INSERT INTO orders (order_id, customer_name, item, amount, status, currency, days_since_delivery, refundable)
                    VALUES (:order_id, :customer_name, :item, :amount, :status, :currency, :days_since_delivery, :refundable)
                    """,
                    orders,
                )

    def load_orders(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM orders ORDER BY order_id").fetchall()
            return [dict(r) for r in rows]

    def update_order_status(self, order_id: str, status: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE orders SET status = ? WHERE order_id = ?", (status, order_id))

    def save_ticket(self, ticket: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO tickets (ticket_id, order_id, priority, reason, status, created_at)
                VALUES (:ticket_id, :order_id, :priority, :reason, :status, :created_at)
                """,
                ticket,
            )

    def load_tickets(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM tickets ORDER BY ticket_id").fetchall()
            return [dict(r) for r in rows]

    def append_turn(self, thread_id: str, role: str, content: str, route_history: list[str] | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_turns (thread_id, role, content, route_history, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (thread_id, role, content, json.dumps(route_history or []), now),
            )

    def load_thread_turns(self, thread_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content, route_history, created_at FROM chat_turns WHERE thread_id = ? ORDER BY id",
                (thread_id,),
            ).fetchall()
            return [
                {
                    "role": r["role"],
                    "content": r["content"],
                    "route_history": json.loads(r["route_history"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def list_threads(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT thread_id, MAX(id) AS last_id FROM chat_turns GROUP BY thread_id ORDER BY last_id DESC"
            ).fetchall()
            return [r["thread_id"] for r in rows]

    def record_feedback(
        self,
        thread_id: str,
        prompt: str,
        response: str,
        reward: int,
        route_history: list[str] | None = None,
        note: str = "",
    ) -> int:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO rl_feedback (thread_id, prompt, response, route_history, reward, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (thread_id, prompt, response, json.dumps(route_history or []), reward, note, now),
            )
            return int(cur.lastrowid)

    def load_feedback(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM rl_feedback ORDER BY id").fetchall()
            return [
                {
                    "id": r["id"],
                    "thread_id": r["thread_id"],
                    "prompt": r["prompt"],
                    "response": r["response"],
                    "route_history": json.loads(r["route_history"]),
                    "reward": r["reward"],
                    "note": r["note"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def export_rl_jsonl(self) -> str:
        """Export recorded feedback tuples as JSONL for RLHF / preference tuning."""
        records = self.load_feedback()
        return "\n".join(json.dumps(rec) for rec in records)
