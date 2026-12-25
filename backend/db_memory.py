"""Customer memory persistence helpers extracted from backend.database."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path

CREATE_TRACES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS traces (
    trace_id TEXT PRIMARY KEY,
    raw_json TEXT NOT NULL,
    normalized_json TEXT NOT NULL,
    verdict_json TEXT,
    human_status TEXT,
    agent_version TEXT DEFAULT 'unknown',
    case_id TEXT,
    created_at TEXT NOT NULL
)
"""

INSERT_TRACE_SQL = """
INSERT INTO traces (
    trace_id, raw_json, normalized_json, verdict_json,
    human_status, agent_version, case_id, created_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_TRACE_SQL = """
SELECT trace_id, raw_json, normalized_json, verdict_json,
       human_status, agent_version, case_id, created_at
FROM traces
WHERE trace_id = ?
"""

LIST_TRACES_SQL = """
SELECT trace_id, raw_json, normalized_json, verdict_json,
       human_status, agent_version, case_id, created_at
FROM traces
ORDER BY created_at DESC
LIMIT ? OFFSET ?
"""

# Never touch raw_json or normalized_json when updating an evaluation verdict.
UPDATE_VERDICT_SQL = """
UPDATE traces
SET verdict_json = ?
WHERE trace_id = ?
"""

SELECT_METRICS_SQL = """
SELECT normalized_json, verdict_json
FROM traces
"""

CREATE_CUSTOMER_MEMORY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS customer_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_key TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    user_message TEXT NOT NULL,
    agent_response TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

CREATE_CUSTOMER_MEMORY_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_customer_memory_lookup
ON customer_memory (customer_key, id DESC)
"""

INSERT_CUSTOMER_MEMORY_SQL = """
INSERT INTO customer_memory (
    customer_key, trace_id, user_message, agent_response, created_at
) VALUES (?, ?, ?, ?, ?)
"""

SELECT_CUSTOMER_MEMORY_SQL = """
SELECT trace_id, user_message, agent_response, created_at
FROM customer_memory
WHERE customer_key = ?
ORDER BY id DESC
LIMIT ?
"""

SELECT_CUSTOMER_VERDICTS_SQL = """
SELECT DISTINCT cm.trace_id, t.verdict_json
FROM customer_memory AS cm
INNER JOIN traces AS t ON t.trace_id = cm.trace_id
WHERE cm.customer_key = ?
  AND t.verdict_json IS NOT NULL
"""

ConnectFn = Callable[[Path | str | None], AbstractContextManager[sqlite3.Connection]]


def resolve_customer_key(
    customer_id: str | None = None,
    customer_email: str | None = None,
) -> str | None:
    """Return a privacy-safe customer key from customer_id or hashed email."""
    if isinstance(customer_id, str) and customer_id.strip():
        return f"cid:{customer_id.strip()}"
    if isinstance(customer_email, str) and customer_email.strip():
        # Hash normalized email addresses so plaintext emails are never stored.
        digest = hashlib.sha256(customer_email.strip().lower().encode("utf-8")).hexdigest()
        return f"email:{digest}"
    return None


def save_customer_interaction_with(
    connect: ConnectFn,
    customer_key: str,
    trace_id: str,
    user_message: str,
    agent_response: str,
    db_path: Path | str | None = None,
) -> None:
    """Persist one customer interaction in customer_memory."""
    if not customer_key or not trace_id:
        raise ValueError("customer_key and trace_id are required.")
    created_at = datetime.now(UTC).isoformat()
    with connect(db_path) as conn:
        conn.execute(
            INSERT_CUSTOMER_MEMORY_SQL,
            (customer_key, trace_id, user_message, agent_response, created_at),
        )


def get_customer_history_with(
    connect: ConnectFn,
    customer_key: str,
    limit: int = 5,
    db_path: Path | str | None = None,
) -> list[dict[str, str]]:
    """Retrieve up to the latest `limit` interactions for a customer chronologically."""
    if not customer_key:
        return []
    safe_limit = max(1, min(int(limit), 5))
    with connect(db_path) as conn:
        rows = conn.execute(SELECT_CUSTOMER_MEMORY_SQL, (customer_key, safe_limit)).fetchall()
    # Reverse descending rows so callers receive oldest-to-newest chronological context.
    return [
        {
            "trace_id": row["trace_id"],
            "user_message": row["user_message"],
            "agent_response": row["agent_response"],
            "created_at": row["created_at"],
        }
        for row in reversed(rows)
    ]


def count_customer_past_failures_with(
    connect: ConnectFn,
    customer_key: str | None,
    db_path: Path | str | None = None,
) -> int:
    """Count distinct prior FAIL or UNKNOWN traces linked to a customer_key."""
    if not isinstance(customer_key, str) or not customer_key.strip():
        return 0
    with connect(db_path) as conn:
        rows = conn.execute(SELECT_CUSTOMER_VERDICTS_SQL, (customer_key.strip(),)).fetchall()
    failures = 0
    for row in rows:
        verdict = json.loads(row["verdict_json"])
        if isinstance(verdict, dict) and verdict.get("overall_status") in {"FAIL", "UNKNOWN"}:
            failures += 1
    return failures
