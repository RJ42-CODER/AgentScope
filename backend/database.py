"""Lightweight SQLite persistence layer for AgentScope traces and verdicts."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
    """Create the traces table if it does not already exist and return the DB path."""
    target = _resolve_db_path(db_path)
    with _connect(target) as conn:
        conn.execute(_CREATE_TRACES_TABLE_SQL)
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
