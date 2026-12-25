"""Lightweight SQLite persistence layer for AgentScope traces and verdicts."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class DuplicateTraceError(ValueError):
    """Raised when a batch insert encounters an already-existing trace_id."""

BACKEND_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BACKEND_DIR / "agentscope.db"

_CREATE_TRACES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS traces (
    trace_id TEXT PRIMARY KEY,
    raw_json TEXT NOT NULL,
    normalized_json TEXT NOT NULL,
    verdict_json TEXT,
    human_status TEXT,
    created_at TEXT NOT NULL
)
"""

_INSERT_TRACE_SQL = """
INSERT INTO traces (
    trace_id, raw_json, normalized_json, verdict_json, human_status, created_at
) VALUES (?, ?, ?, ?, ?, ?)
"""

_SELECT_TRACE_SQL = """
SELECT trace_id, raw_json, normalized_json, verdict_json, human_status, created_at
FROM traces
WHERE trace_id = ?
"""

_LIST_TRACES_SQL = """
SELECT trace_id, raw_json, normalized_json, verdict_json, human_status, created_at
FROM traces
ORDER BY created_at DESC
LIMIT ? OFFSET ?
"""

# Never touch raw_json or normalized_json when updating an evaluation verdict.
_UPDATE_VERDICT_SQL = """
UPDATE traces
SET verdict_json = ?
WHERE trace_id = ?
"""

_SELECT_METRICS_SQL = """
SELECT normalized_json, verdict_json
FROM traces
"""

_CREATE_CUSTOMER_MEMORY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS customer_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_key TEXT NOT NULL,
    trace_id TEXT NOT NULL,
    user_message TEXT NOT NULL,
    agent_response TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""

_CREATE_CUSTOMER_MEMORY_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_customer_memory_lookup
ON customer_memory (customer_key, id DESC)
"""

_INSERT_CUSTOMER_MEMORY_SQL = """
INSERT INTO customer_memory (
    customer_key, trace_id, user_message, agent_response, created_at
) VALUES (?, ?, ?, ?, ?)
"""

_SELECT_CUSTOMER_MEMORY_SQL = """
SELECT trace_id, user_message, agent_response, created_at
FROM customer_memory
WHERE customer_key = ?
ORDER BY id DESC
LIMIT ?
"""

_SELECT_CUSTOMER_VERDICTS_SQL = """
SELECT DISTINCT cm.trace_id, t.verdict_json
FROM customer_memory AS cm
INNER JOIN traces AS t ON t.trace_id = cm.trace_id
WHERE cm.customer_key = ?
  AND t.verdict_json IS NOT NULL
"""


def _resolve_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve the SQLite file path independently of the current working directory."""
    return Path(db_path).resolve() if db_path is not None else DEFAULT_DB_PATH


@contextmanager
def _connect(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with row_factory, transaction handling, and guaranteed close."""
    target = _resolve_db_path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def _serialize_json(payload: Any, *, allow_none: bool = False) -> str | None:
    """Validate and serialize a JSON payload; reject NaN/Infinity and invalid strings."""
    if payload is None:
        if allow_none:
            return None
        raise ValueError("JSON payload cannot be None for a NOT NULL column.")
    if isinstance(payload, str):
        json.loads(payload)
        return payload
    return json.dumps(payload, allow_nan=False)


def _deserialize_row(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite Row into a dictionary with parsed JSON fields."""
    verdict_raw = row["verdict_json"]
    return {
        "trace_id": row["trace_id"],
        "raw_json": json.loads(row["raw_json"]),
        "normalized_json": json.loads(row["normalized_json"]),
        "verdict_json": json.loads(verdict_raw) if verdict_raw is not None else None,
        "human_status": row["human_status"],
        "created_at": row["created_at"],
    }


def initialize_db(db_path: Path | str | None = None) -> Path:
    """Create required tables and indexes if missing, and return the DB path."""
    target = _resolve_db_path(db_path)
    with _connect(target) as conn:
        conn.execute(_CREATE_TRACES_TABLE_SQL)
        conn.execute(_CREATE_CUSTOMER_MEMORY_TABLE_SQL)
        conn.execute(_CREATE_CUSTOMER_MEMORY_INDEX_SQL)
    return target


def insert_trace(
    trace_id: str,
    raw_json: Any,
    normalized_json: Any,
    verdict_json: Any = None,
    human_status: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Persist a new trace record with separate raw and normalized JSON payloads."""
    if not isinstance(trace_id, str) or not trace_id.strip():
        raise ValueError("trace_id must be a non-empty string.")

    raw_text = _serialize_json(raw_json)
    norm_text = _serialize_json(normalized_json)
    verdict_text = _serialize_json(verdict_json, allow_none=True)
    created_at = datetime.now(UTC).isoformat()

    with _connect(db_path) as conn:
        conn.execute(
            _INSERT_TRACE_SQL,
            (trace_id.strip(), raw_text, norm_text, verdict_text, human_status, created_at),
        )
    stored = get_trace(trace_id.strip(), db_path=db_path)
    if stored is None:
        raise RuntimeError(f"Failed to retrieve trace '{trace_id}' after insert.")
    return stored


def get_trace(trace_id: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    """Fetch a single trace by ID, returning None if not found."""
    if not isinstance(trace_id, str) or not trace_id.strip():
        return None
    with _connect(db_path) as conn:
        row = conn.execute(_SELECT_TRACE_SQL, (trace_id.strip(),)).fetchone()
    return _deserialize_row(row) if row is not None else None


def list_traces(
    limit: int = 50,
    offset: int = 0,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return paginated trace records ordered newest-first."""
    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    with _connect(db_path) as conn:
        rows = conn.execute(_LIST_TRACES_SQL, (safe_limit, safe_offset)).fetchall()
    return [_deserialize_row(row) for row in rows]


def update_verdict(
    trace_id: str,
    verdict_json: Any,
    db_path: Path | str | None = None,
) -> bool:
    """Update only verdict_json for an existing trace; return False if missing."""
    if not isinstance(trace_id, str) or not trace_id.strip():
        return False
    verdict_text = _serialize_json(verdict_json, allow_none=True)
    with _connect(db_path) as conn:
        cursor = conn.execute(_UPDATE_VERDICT_SQL, (verdict_text, trace_id.strip()))
        return cursor.rowcount > 0


def insert_traces_batch(
    records: list[dict[str, Any]],
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Atomically persist a batch of traces; roll back the whole batch on duplicate ID."""
    if not records:
        return []

    created_at = datetime.now(UTC).isoformat()
    params: list[tuple[str, str, str, str | None, str | None, str]] = []
    seen_ids: set[str] = set()

    for rec in records:
        tid = rec.get("trace_id")
        if not isinstance(tid, str) or not tid.strip():
            raise ValueError("Every trace in a batch must have a non-empty trace_id.")
        clean_id = tid.strip()
        if clean_id in seen_ids:
            raise DuplicateTraceError(f"Duplicate trace_id '{clean_id}' in batch.")
        seen_ids.add(clean_id)
        params.append((
            clean_id,
            _serialize_json(rec.get("raw_json")) or "{}",
            _serialize_json(rec.get("normalized_json")) or "{}",
            _serialize_json(rec.get("verdict_json"), allow_none=True),
            rec.get("human_status"),
            created_at,
        ))

    # Execute all inserts in one transaction so any IntegrityError rolls back everything.
    memory_params: list[tuple[str, str, str, str, str]] = []
    for rec, p in zip(records, params, strict=True):
        ckey = rec.get("customer_key")
        if isinstance(ckey, str) and ckey.strip():
            memory_params.append((
                ckey.strip(),
                p[0],
                str(rec.get("user_message") or ""),
                str(rec.get("agent_response") or ""),
                created_at,
            ))

    try:
        with _connect(db_path) as conn:
            conn.executemany(_INSERT_TRACE_SQL, params)
            if memory_params:
                conn.executemany(_INSERT_CUSTOMER_MEMORY_SQL, memory_params)
    except sqlite3.IntegrityError as exc:
        raise DuplicateTraceError("One or more trace IDs already exist.") from exc

    return [
        {
            "trace_id": p[0],
            "raw_json": json.loads(p[1]),
            "normalized_json": json.loads(p[2]),
            "verdict_json": json.loads(p[3]) if p[3] is not None else None,
            "human_status": p[4],
            "created_at": p[5],
        }
        for p in params
    ]


def get_metrics_summary(db_path: Path | str | None = None) -> dict[str, Any]:
    """Compute aggregate KPI metrics across all stored traces."""
    with _connect(db_path) as conn:
        rows = conn.execute(_SELECT_METRICS_SQL).fetchall()

    total_traces = len(rows)
    verified_passes = 0
    false_claims = 0
    unknown_gaps = 0
    latencies: list[float] = []

    for row in rows:
        norm = json.loads(row["normalized_json"])
        lat = norm.get("latency_ms") if isinstance(norm, dict) else None
        if isinstance(lat, (int, float)) and not isinstance(lat, bool) and math.isfinite(lat):
            latencies.append(float(lat))

        verdict_raw = row["verdict_json"]
        if verdict_raw is None:
            continue
        verdict = json.loads(verdict_raw)
        if not isinstance(verdict, dict):
            continue

        overall = verdict.get("overall_status")
        if overall == "PASS":
            verified_passes += 1
        if verdict.get("verdicts", {}).get("outcome_truth") == "FALSE CLAIM":
            false_claims += 1
        if verdict.get("evidence_gap", {}).get("has_gaps") or overall == "UNKNOWN":
            unknown_gaps += 1

    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else None
    return {
        "total_traces": total_traces,
        "verified_passes": verified_passes,
        "false_claims": false_claims,
        "unknown_gaps": unknown_gaps,
        "avg_latency_ms": avg_latency,
    }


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


def save_customer_interaction(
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
    with _connect(db_path) as conn:
        conn.execute(
            _INSERT_CUSTOMER_MEMORY_SQL,
            (customer_key, trace_id, user_message, agent_response, created_at),
        )


def get_customer_history(
    customer_key: str,
    limit: int = 5,
    db_path: Path | str | None = None,
) -> list[dict[str, str]]:
    """Retrieve up to the latest `limit` interactions for a customer in chronological order."""
    if not customer_key:
        return []
    safe_limit = max(1, min(int(limit), 5))
    with _connect(db_path) as conn:
        rows = conn.execute(_SELECT_CUSTOMER_MEMORY_SQL, (customer_key, safe_limit)).fetchall()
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


def count_customer_past_failures(
    customer_key: str | None,
    db_path: Path | str | None = None,
) -> int:
    """Count distinct prior FAIL or UNKNOWN traces linked to a customer_key."""
    if not isinstance(customer_key, str) or not customer_key.strip():
        return 0
    with _connect(db_path) as conn:
        rows = conn.execute(_SELECT_CUSTOMER_VERDICTS_SQL, (customer_key.strip(),)).fetchall()
    failures = 0
    for row in rows:
        verdict = json.loads(row["verdict_json"])
        if isinstance(verdict, dict) and verdict.get("overall_status") in {"FAIL", "UNKNOWN"}:
            failures += 1
    return failures
