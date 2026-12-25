"""Lightweight SQLite persistence layer for AgentScope traces and verdicts."""

from __future__ import annotations

import json
import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.db_memory import (
    CREATE_CUSTOMER_MEMORY_INDEX_SQL,
    CREATE_CUSTOMER_MEMORY_TABLE_SQL,
    CREATE_TRACES_TABLE_SQL,
    INSERT_CUSTOMER_MEMORY_SQL,
    INSERT_TRACE_SQL,
    LIST_TRACES_SQL,
    SELECT_METRICS_SQL,
    SELECT_TRACE_SQL,
    UPDATE_VERDICT_SQL,
    count_customer_past_failures_with,
    get_customer_history_with,
    save_customer_interaction_with,
)
from backend.db_memory import resolve_customer_key as resolve_customer_key


class DuplicateTraceError(ValueError):
    """Raised when a batch insert encounters an already-existing trace_id."""


BACKEND_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BACKEND_DIR / "agentscope.db"
DEFAULT_AGENT_VERSION = "unknown"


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


def _migrate_traces_table(conn: sqlite3.Connection) -> None:
    """Add agent_version and case_id columns safely to existing legacy traces tables."""
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(traces)").fetchall()}
    if "agent_version" not in cols:
        conn.execute("ALTER TABLE traces ADD COLUMN agent_version TEXT DEFAULT 'unknown'")
    if "case_id" not in cols:
        conn.execute("ALTER TABLE traces ADD COLUMN case_id TEXT")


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


def _clean_version(value: Any) -> str:
    """Normalize agent_version to a non-empty string, defaulting to 'unknown'."""
    return value.strip() if isinstance(value, str) and value.strip() else DEFAULT_AGENT_VERSION


def _clean_case_id(value: Any) -> str | None:
    """Normalize case_id to a stripped string or None."""
    return value.strip() if isinstance(value, str) and value.strip() else None


def _deserialize_row(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite Row into a dictionary with parsed JSON fields."""
    verdict_raw = row["verdict_json"]
    keys = row.keys()
    raw_version = row["agent_version"] if "agent_version" in keys else None
    raw_case = row["case_id"] if "case_id" in keys else None
    return {
        "trace_id": row["trace_id"],
        "raw_json": json.loads(row["raw_json"]),
        "normalized_json": json.loads(row["normalized_json"]),
        "verdict_json": json.loads(verdict_raw) if verdict_raw is not None else None,
        "human_status": row["human_status"],
        "agent_version": _clean_version(raw_version),
        "case_id": _clean_case_id(raw_case),
        "created_at": row["created_at"],
    }


def _extract_meta(
    norm_payload: Any, agent_version: str | None, case_id: str | None
) -> tuple[str, str | None]:
    """Resolve agent_version and case_id from explicit arguments or normalized JSON."""
    parsed = json.loads(norm_payload) if isinstance(norm_payload, str) else norm_payload
    norm_dict = parsed if isinstance(parsed, dict) else {}
    resolved_version = _clean_version(
        agent_version if agent_version is not None else norm_dict.get("agent_version")
    )
    resolved_case = _clean_case_id(
        case_id if case_id is not None else norm_dict.get("case_id")
    )
    return resolved_version, resolved_case


def initialize_db(db_path: Path | str | None = None) -> Path:
    """Create required tables/indexes, run safe migrations, and return the DB path."""
    target = _resolve_db_path(db_path)
    with _connect(target) as conn:
        conn.execute(CREATE_TRACES_TABLE_SQL)
        _migrate_traces_table(conn)
        conn.execute(CREATE_CUSTOMER_MEMORY_TABLE_SQL)
        conn.execute(CREATE_CUSTOMER_MEMORY_INDEX_SQL)
    return target


def insert_trace(
    trace_id: str,
    raw_json: Any,
    normalized_json: Any,
    verdict_json: Any = None,
    human_status: str | None = None,
    agent_version: str | None = None,
    case_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Persist a new trace record with separate raw and normalized JSON payloads."""
    if not isinstance(trace_id, str) or not trace_id.strip():
        raise ValueError("trace_id must be a non-empty string.")

    raw_text = _serialize_json(raw_json)
    norm_text = _serialize_json(normalized_json)
    verdict_text = _serialize_json(verdict_json, allow_none=True)
    version_val, case_val = _extract_meta(normalized_json, agent_version, case_id)
    created_at = datetime.now(UTC).isoformat()

    with _connect(db_path) as conn:
        _migrate_traces_table(conn)
        conn.execute(
            INSERT_TRACE_SQL,
            (trace_id.strip(), raw_text, norm_text, verdict_text,
             human_status, version_val, case_val, created_at),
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
        _migrate_traces_table(conn)
        row = conn.execute(SELECT_TRACE_SQL, (trace_id.strip(),)).fetchone()
    return _deserialize_row(row) if row is not None else None


def get_existing_trace_ids(
    trace_ids: list[str], db_path: Path | str | None = None
) -> set[str]:
    """Return the subset of trace_ids that already exist in the traces table."""
    clean = [tid.strip() for tid in trace_ids if isinstance(tid, str) and tid.strip()]
    if not clean:
        return set()
    placeholders = ",".join("?" for _ in clean)
    sql = f"SELECT trace_id FROM traces WHERE trace_id IN ({placeholders})"
    with _connect(db_path) as conn:
        conn.execute(CREATE_TRACES_TABLE_SQL)
        rows = conn.execute(sql, clean).fetchall()
    return {row["trace_id"] for row in rows}


def list_traces(
    limit: int = 50,
    offset: int = 0,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return paginated trace records ordered newest-first."""
    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, int(offset))
    with _connect(db_path) as conn:
        conn.execute(CREATE_TRACES_TABLE_SQL)
        _migrate_traces_table(conn)
        rows = conn.execute(LIST_TRACES_SQL, (safe_limit, safe_offset)).fetchall()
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
        cursor = conn.execute(UPDATE_VERDICT_SQL, (verdict_text, trace_id.strip()))
        return cursor.rowcount > 0


def insert_traces_batch(
    records: list[dict[str, Any]],
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Atomically persist a batch of traces; roll back the whole batch on duplicate ID."""
    if not records:
        return []

    created_at = datetime.now(UTC).isoformat()
    params: list[tuple[str, str, str, str | None, str | None, str, str | None, str]] = []
    seen_ids: set[str] = set()

    for rec in records:
        tid = rec.get("trace_id")
        if not isinstance(tid, str) or not tid.strip():
            raise ValueError("Every trace in a batch must have a non-empty trace_id.")
        clean_id = tid.strip()
        if clean_id in seen_ids:
            raise DuplicateTraceError(f"Duplicate trace_id '{clean_id}' in batch.")
        seen_ids.add(clean_id)
        version_val, case_val = _extract_meta(
            rec.get("normalized_json"), rec.get("agent_version"), rec.get("case_id")
        )
        params.append((
            clean_id,
            _serialize_json(rec.get("raw_json")) or "{}",
            _serialize_json(rec.get("normalized_json")) or "{}",
            _serialize_json(rec.get("verdict_json"), allow_none=True),
            rec.get("human_status"),
            version_val,
            case_val,
            created_at,
        ))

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
            _migrate_traces_table(conn)
            conn.executemany(INSERT_TRACE_SQL, params)
            if memory_params:
                conn.executemany(INSERT_CUSTOMER_MEMORY_SQL, memory_params)
    except sqlite3.IntegrityError as exc:
        raise DuplicateTraceError("One or more trace IDs already exist.") from exc

    return [
        {
            "trace_id": p[0],
            "raw_json": json.loads(p[1]),
            "normalized_json": json.loads(p[2]),
            "verdict_json": json.loads(p[3]) if p[3] is not None else None,
            "human_status": p[4],
            "agent_version": p[5],
            "case_id": p[6],
            "created_at": p[7],
        }
        for p in params
    ]


def get_metrics_summary(db_path: Path | str | None = None) -> dict[str, Any]:
    """Compute aggregate KPI metrics across all stored traces."""
    with _connect(db_path) as conn:
        rows = conn.execute(SELECT_METRICS_SQL).fetchall()
    total_traces = len(rows)
    verified_passes = false_claims = unknown_gaps = 0
    latencies: list[float] = []
    for row in rows:
        norm = json.loads(row["normalized_json"])
        lat = norm.get("latency_ms") if isinstance(norm, dict) else None
        if isinstance(lat, (int, float)) and not isinstance(lat, bool) and math.isfinite(lat):
            latencies.append(float(lat))
        verdict = json.loads(row["verdict_json"]) if row["verdict_json"] is not None else None
        if not isinstance(verdict, dict):
            continue
        overall = verdict.get("overall_status")
        verified_passes += int(overall == "PASS")
        false_claims += int(verdict.get("verdicts", {}).get("outcome_truth") == "FALSE CLAIM")
        has_gaps = bool(verdict.get("evidence_gap", {}).get("has_gaps"))
        unknown_gaps += int(has_gaps or overall == "UNKNOWN")
    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else None
    return {
        "total_traces": total_traces, "verified_passes": verified_passes,
        "false_claims": false_claims, "unknown_gaps": unknown_gaps, "avg_latency_ms": avg_latency,
    }


def save_customer_interaction(
    customer_key: str, trace_id: str, user_message: str,
    agent_response: str, db_path: Path | str | None = None,
) -> None:
    """Persist one customer interaction in customer_memory."""
    save_customer_interaction_with(
        _connect, customer_key, trace_id, user_message, agent_response, db_path
    )


def get_customer_history(
    customer_key: str, limit: int = 5, db_path: Path | str | None = None,
) -> list[dict[str, str]]:
    """Retrieve up to the latest `limit` interactions for a customer chronologically."""
    return get_customer_history_with(_connect, customer_key, limit, db_path)


def count_customer_past_failures(
    customer_key: str | None, db_path: Path | str | None = None,
) -> int:
    """Count distinct prior FAIL or UNKNOWN traces linked to a customer_key."""
    return count_customer_past_failures_with(_connect, customer_key, db_path)
