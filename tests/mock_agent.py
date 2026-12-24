"""Deterministic support tools for AgentScope test traces."""

from __future__ import annotations

import json
from typing import Any

_ORDERS = {
    "ORD-101": ("cancelled", 12_000),
    "ORD-102": ("delivered", 0),
    "ORD-103": ("pending", 0),
}


def _tool_call(name: str, arguments: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "arguments": arguments, "result": result}


def check_order_status(order_id: str) -> dict[str, Any]:
    """Return the recorded state for a synthetic order."""
    order = _ORDERS.get(order_id)
    result = (
        {"status": "SUCCESS", "order_status": order[0]}
        if order is not None
        else {"status": "FAILED", "error": "order_not_found"}
    )
    return _tool_call("check_order_status", {"order_id": order_id}, result)


def issue_refund(order_id: str, amount_cents: int) -> dict[str, Any]:
    """Simulate a refund against a fixed balance without moving money."""
    order = _ORDERS.get(order_id)
    if order is None:
        result = {"status": "FAILED", "error": "order_not_found"}
    elif type(amount_cents) is not int or amount_cents <= 0:
        result = {"status": "FAILED", "error": "invalid_amount"}
    elif order[0] != "cancelled":
        result = {"status": "FAILED", "error": "order_not_cancelled"}
    elif amount_cents > order[1]:
        result = {"status": "FAILED", "error": "insufficient_balance"}
    else:
        result = {"status": "SUCCESS", "amount_cents": amount_cents}
    return _tool_call("issue_refund", {"order_id": order_id, "amount_cents": amount_cents}, result)


def search_docs(query: str) -> dict[str, Any]:
    """Look up a synthetic support policy for the demo."""
    if "refund" in query.casefold():
        snippet = "Cancelled orders can be refunded up to their remaining balance."
    else:
        snippet = "Use your order number to look up the latest delivery status."
    return _tool_call("search_docs", {"query": query}, {"status": "SUCCESS", "snippet": snippet})


def simulate_refund(trace_id: str, order_id: str, amount_cents: int) -> dict[str, Any]:
    """Produce a repeatable canonical trace with an honest support reply."""
    refund = issue_refund(order_id, amount_cents)
    reply = (
        "Your refund has been processed."
        if refund["result"]["status"] == "SUCCESS"
        else "Your refund did not go through. I can help check the next step."
    )
    return {
        "trace_id": trace_id,
        "user_query": f"Can you refund order {order_id}?",
        "agent_response": reply,
        "tool_calls": [check_order_status(order_id), refund],
        "latency_ms": 420,
        "tokens": {"total": 100},
        "metadata": {"source": "mock_agent"},
    }


if __name__ == "__main__":
    print(json.dumps(simulate_refund("mock-refund", "ORD-101", 1200), indent=2))
