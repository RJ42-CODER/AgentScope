"""Unit tests for ingestion accounting, version/case metadata, and safe DB migration."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import database as db
from backend.adapter import adapt_traces
from backend.main import create_app


def _make_temp_client(tmp_path: Path) -> tuple[TestClient, Path]:
    db_path = tmp_path / "phase1.db"
    db.initialize_db(db_path)
    return TestClient(create_app()), db_path


def test_reupload_batch_reports_duplicates_without_409() -> None:
    """Re-uploading the same batch reports duplicates > 0 and ingested == 0 with HTTP 200."""
    payload = [
        {
            "trace_id": "dup-1",
            "user_query": "Where is my order?",
            "agent_response": "It is in transit.",
            "tool_calls": [{"name": "lookup_order", "status": "success"}],
            "latency_ms": 210,
            "tokens": {"total": 90},
        },
        {
            "trace_id": "dup-2",
            "user_query": "Check status",
            "agent_response": "All set.",
            "tool_calls": [],
            "latency_ms": 150,
            "tokens": {"total": 60},
        },
    ]
    raw = json.dumps(payload).encode("utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "ingest_dup.db"
        with patch.object(db, "DEFAULT_DB_PATH", db_path), patch.dict(
            "os.environ", {"GROQ_API_KEY": "", "ADAPTION_API_KEY": ""}, clear=False
        ):
            client = TestClient(create_app())
            first = client.post(
                "/ingest", files={"file": ("batch.json", raw, "application/json")}
            )
            assert first.status_code == 200
            body1 = first.json()
            assert body1["total_received"] == 2
            assert body1["ingested"] == 2
            assert body1["duplicates"] == 0
            assert body1["malformed"] == 0

            second = client.post(
                "/ingest", files={"file": ("batch.json", raw, "application/json")}
            )
            assert second.status_code == 200
            body2 = second.json()
            assert body2["total_received"] == 2
            assert body2["ingested"] == 0
            assert body2["duplicates"] == 2
            assert set(body2["duplicate_ids"]) == {"dup-1", "dup-2"}
            assert body2["malformed"] == 0


def test_mixed_batch_accounting_ingests_valid_only() -> None:
    """Mixed batch ingests valid items while flagging in-batch duplicates and malformed rows."""
    payload = [
        {
            "trace_id": "mix-1",
            "user_query": "Hi",
            "agent_response": "Hello!",
            "tool_calls": [],
        },
        {
            "trace_id": "mix-1",
            "user_query": "Hi again",
            "agent_response": "Duplicate!",
            "tool_calls": [],
        },
        "not-a-dict",
    ]
    raw = json.dumps(payload).encode("utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "ingest_mix.db"
        with patch.object(db, "DEFAULT_DB_PATH", db_path), patch.dict(
            "os.environ", {"GROQ_API_KEY": "", "ADAPTION_API_KEY": ""}, clear=False
        ):
            client = TestClient(create_app())
            resp = client.post(
                "/ingest", files={"file": ("mix.json", raw, "application/json")}
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["total_received"] == 3
            assert body["ingested"] == 1
            assert body["duplicates"] == 1
            assert body["duplicate_ids"] == ["mix-1"]
            assert body["malformed"] == 1
            assert body["malformed_details"][0]["index"] == 2


def test_aliases_parsed_and_persisted_across_db_and_migration() -> None:
    """agent_version and case_id parse from non-standard aliases and migrate legacy DBs."""
    raw_batch = [
        {
            "trace_id": "alias-1",
            "user_query": "Refund?",
            "agent_response": "Looking into it.",
            "model_version": "v2.3.1",
            "scenario_id": "case-refund-01",
        },
        {
            "trace_id": "alias-2",
            "user_query": "Status?",
            "agent_response": "On the way.",
            "release": "2026.12",
            "test_case_id": "case-status-02",
        },
        {
            "trace_id": "alias-3",
            "user_query": "Hello",
            "agent_response": "Hi there!",
            "metadata": {"version": "meta-v1"},
        },
        {
            "trace_id": "alias-4",
            "user_query": "No version",
            "agent_response": "Sure.",
        },
    ]

    with patch.dict("os.environ", {"ADAPTION_API_KEY": ""}, clear=False):
        norm = adapt_traces("aliases.json", json.dumps(raw_batch))

    assert norm[0]["agent_version"] == "v2.3.1"
    assert norm[0]["case_id"] == "case-refund-01"
    assert norm[1]["agent_version"] == "2026.12"
    assert norm[1]["case_id"] == "case-status-02"
    assert norm[2]["agent_version"] == "meta-v1"
    assert norm[2]["case_id"] is None
    assert norm[3]["agent_version"] == "unknown"
    assert norm[3]["case_id"] is None

    # Create a legacy traces table without agent_version or case_id and verify migration.
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "legacy.db"
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE traces (
                trace_id TEXT PRIMARY KEY,
                raw_json TEXT NOT NULL,
                normalized_json TEXT NOT NULL,
                verdict_json TEXT,
                human_status TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
        conn.close()

        db.initialize_db(db_path)
        db.insert_trace("alias-1", raw_batch[0], norm[0], verdict_json=None, db_path=db_path)
        stored = db.get_trace("alias-1", db_path=db_path)
        assert stored is not None
        assert stored["agent_version"] == "v2.3.1"
        assert stored["case_id"] == "case-refund-01"

        listed = db.list_traces(db_path=db_path)
        assert listed[0]["agent_version"] == "v2.3.1"
        assert listed[0]["case_id"] == "case-refund-01"
