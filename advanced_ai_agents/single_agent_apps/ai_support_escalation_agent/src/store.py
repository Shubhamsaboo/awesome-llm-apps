"""Deterministic order store, ticket tracker, and refund eligibility rules."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from src.persistence import SqlitePersistence

ORDER_ID_PATTERN = re.compile(r"\bORD-\d{4}\b", re.IGNORECASE)
DEFAULT_REFUND_THRESHOLD = 50.0
CURRENCY_SYMBOLS: dict[str, str] = {"USD": "$", "EUR": "€", "INR": "₹", "GBP": "£"}
DEFAULT_CURRENCY_THRESHOLDS: dict[str, float] = {
    "USD": 50.0,
    "EUR": 45.0,
    "GBP": 40.0,
    "INR": 4000.0,
}


def format_amount(amount: float, currency: str = "USD") -> str:
    """Format an amount with the appropriate currency symbol."""
    code = (currency or "USD").upper()
    symbol = CURRENCY_SYMBOLS.get(code, f"{code} ")
    return f"{symbol}{amount:.2f}"


def get_refund_threshold(currency: str = "USD") -> float:
    """Return the auto-approval refund threshold for a given currency."""
    code = (currency or "USD").upper()
    if code == "USD":
        raw = (os.getenv("REFUND_APPROVAL_THRESHOLD") or "").strip()
        if raw:
            try:
                value = float(raw)
                return value if value >= 0 else DEFAULT_REFUND_THRESHOLD
            except ValueError:
                return DEFAULT_REFUND_THRESHOLD
    return DEFAULT_CURRENCY_THRESHOLDS.get(code, DEFAULT_REFUND_THRESHOLD)


def extract_order_id(text: str) -> str | None:
    """Extract an order ID like ORD-1001 from free-form text."""
    match = ORDER_ID_PATTERN.search(text or "")
    return match.group(0).upper() if match else None


@dataclass
class Order:
    order_id: str
    customer_name: str
    item: str
    amount: float
    status: str  # delivered, in_transit, refunded, cancelled
    currency: str = "USD"
    days_since_delivery: int | None = None
    refundable: bool = True


@dataclass
class SupportTicket:
    ticket_id: str
    order_id: str | None
    priority: str
    reason: str
    status: str = "open"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))


class SupportStore:
    """Order and ticket store, optionally backed by SQLite persistence."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.persistence: SqlitePersistence | None = SqlitePersistence(db_path) if db_path else None
        default_orders = [
            Order("ORD-1001", "Aarav Mehta", "Wireless Keyboard", 39.00, "delivered", currency="USD", days_since_delivery=5),
            Order("ORD-1002", "Priya Nair", "4K USB-C Monitor", 249.00, "delivered", currency="USD", days_since_delivery=8),
            Order("ORD-1003", "Rohan Shah", "Noise-Cancelling Headphones", 129.00, "in_transit", currency="USD", days_since_delivery=None),
            Order("ORD-1004", "Neha Patel", "Clearance Gift Card", 25.00, "delivered", currency="USD", days_since_delivery=3, refundable=False),
            Order("ORD-1005", "Kabir Joshi", "Mechanical Mouse", 2499.00, "delivered", currency="INR", days_since_delivery=4),
        ]
        if self.persistence:
            self.persistence.seed_orders_if_empty(
                [
                    {
                        "order_id": o.order_id,
                        "customer_name": o.customer_name,
                        "item": o.item,
                        "amount": o.amount,
                        "status": o.status,
                        "currency": o.currency,
                        "days_since_delivery": o.days_since_delivery,
                        "refundable": int(o.refundable),
                    }
                    for o in default_orders
                ]
            )
            self.orders: dict[str, Order] = {
                row["order_id"]: Order(
                    order_id=row["order_id"],
                    customer_name=row["customer_name"],
                    item=row["item"],
                    amount=float(row["amount"]),
                    status=row["status"],
                    currency=row["currency"],
                    days_since_delivery=row["days_since_delivery"],
                    refundable=bool(row["refundable"]),
                )
                for row in self.persistence.load_orders()
            }
            self.tickets: list[SupportTicket] = [
                SupportTicket(
                    ticket_id=row["ticket_id"],
                    order_id=row["order_id"],
                    priority=row["priority"],
                    reason=row["reason"],
                    status=row["status"],
                    created_at=row["created_at"],
                )
                for row in self.persistence.load_tickets()
            ]
        else:
            self.orders = {o.order_id: o for o in default_orders}
            self.tickets = []

    def lookup_order(self, order_id: str) -> dict:
        """Look up an order by ID and return structured status details."""
        order = self.orders.get(order_id.upper())
        if not order:
            return {"found": False, "order_id": order_id.upper(), "error": f"Order {order_id.upper()} not found."}
        return {
            "found": True,
            "order_id": order.order_id,
            "customer_name": order.customer_name,
            "item": order.item,
            "amount": order.amount,
            "currency": order.currency,
            "formatted_amount": format_amount(order.amount, order.currency),
            "status": order.status,
            "days_since_delivery": order.days_since_delivery,
            "refundable": order.refundable,
        }

    def create_ticket(self, order_id: str | None, priority: str, reason: str) -> dict:
        """Create and store a support/escalation ticket."""
        ticket_id = f"TKT-{100 + len(self.tickets) + 1}"
        ticket = SupportTicket(
            ticket_id=ticket_id,
            order_id=order_id.upper() if order_id else None,
            priority=priority,
            reason=reason,
        )
        self.tickets.append(ticket)
        if self.persistence:
            self.persistence.save_ticket(
                {
                    "ticket_id": ticket.ticket_id,
                    "order_id": ticket.order_id,
                    "priority": ticket.priority,
                    "reason": ticket.reason,
                    "status": ticket.status,
                    "created_at": ticket.created_at,
                }
            )
        return {
            "ticket_id": ticket.ticket_id,
            "order_id": ticket.order_id,
            "priority": ticket.priority,
            "reason": ticket.reason,
            "status": ticket.status,
        }

    def evaluate_refund(self, order_id: str, threshold: float | None = None) -> dict:
        """Evaluate whether an order is eligible for auto-refund or needs human approval."""
        order = self.orders.get(order_id.upper())
        if not order:
            return {"eligible": False, "requires_approval": False, "reason": f"Order {order_id.upper()} not found."}
        limit = get_refund_threshold(order.currency) if threshold is None else threshold
        formatted_amt = format_amount(order.amount, order.currency)
        formatted_limit = format_amount(limit, order.currency)
        if order.status == "refunded":
            return {"eligible": False, "requires_approval": False, "reason": f"Order {order.order_id} is already refunded."}
        if not order.refundable:
            return {"eligible": False, "requires_approval": False, "reason": f"{order.item} is marked non-refundable per policy."}
        if order.status != "delivered":
            ticket = self.create_ticket(order.order_id, "P2", f"Refund requested for {order.status} order")
            return {
                "eligible": False,
                "requires_approval": False,
                "reason": f"Order {order.order_id} is currently '{order.status}' (not yet delivered). Opened ticket {ticket['ticket_id']}.",
                "ticket": ticket,
            }
        if order.days_since_delivery is not None and order.days_since_delivery > 30:
            return {"eligible": False, "requires_approval": False, "reason": "Order is past the 30-day return window."}

        if order.amount <= limit:
            order.status = "refunded"
            if self.persistence:
                self.persistence.update_order_status(order.order_id, "refunded")
            ticket = self.create_ticket(order.order_id, "P3", f"Auto-approved refund of {formatted_amt}")
            return {
                "eligible": True,
                "auto_approved": True,
                "requires_approval": False,
                "amount": order.amount,
                "currency": order.currency,
                "order_id": order.order_id,
                "ticket": ticket,
                "reason": f"Auto-approved refund of {formatted_amt} (within {formatted_limit} limit).",
            }

        return {
            "eligible": True,
            "auto_approved": False,
            "requires_approval": True,
            "amount": order.amount,
            "currency": order.currency,
            "order_id": order.order_id,
            "threshold": limit,
            "reason": f"Refund of {formatted_amt} exceeds auto-approval limit of {formatted_limit}; supervisor approval required.",
        }

    def finalize_approved_refund(self, order_id: str, approved: bool, reviewer_note: str = "") -> dict:
        """Apply or reject a pending high-value refund after human supervisor review."""
        order = self.orders.get(order_id.upper())
        if not order:
            return {"processed": False, "reason": f"Order {order_id.upper()} not found."}

        formatted_amt = format_amount(order.amount, order.currency)
        if approved:
            order.status = "refunded"
            if self.persistence:
                self.persistence.update_order_status(order.order_id, "refunded")
            ticket = self.create_ticket(
                order.order_id,
                "P2",
                f"Supervisor-approved refund of {formatted_amt}. Note: {reviewer_note or 'Approved'}",
            )
            return {
                "processed": True,
                "approved": True,
                "order_id": order.order_id,
                "amount": order.amount,
                "currency": order.currency,
                "ticket": ticket,
                "reason": f"Supervisor approved refund of {formatted_amt} for {order.order_id}.",
            }

        ticket = self.create_ticket(
            order.order_id,
            "P2",
            f"Supervisor declined refund of {formatted_amt}. Note: {reviewer_note or 'Declined'}",
        )
        return {
            "processed": True,
            "approved": False,
            "order_id": order.order_id,
            "amount": order.amount,
            "currency": order.currency,
            "ticket": ticket,
            "reason": f"Supervisor declined refund for {order.order_id}. Escalation ticket {ticket['ticket_id']} recorded.",
        }
