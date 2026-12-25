"""Unit and API tests for session-level assessment and structured findings export."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import database as db
from backend.exporter import build_assessment_export
from backend.main import create_app

_SAMPLE_PATH = Path(__file__).resolve().parent.parent / "samples" / "version_compare_sample.json"
_REQUIRED_FINDING_KEYS = {
    "session_id",
    "agent_version",
    "category",
    "severity",
    "evidence_refs",
    "explanation",
    "uncertainty",
}


def test_export_empty_db_returns_zero_sessions() -> None:
    """GET /export on an empty DB returns total_sessions == 0 and sessions == []."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "export_empty.db"
        with patch.object(db, "DEFAULT_DB_PATH", db_path), patch.dict(
            "os.environ", {"GROQ_API_KEY": "", "ADAPTION_API_KEY": ""}, clear=False
        ):
            client = TestClient(create_app())
            resp = client.get("/export")
            assert resp.status_code == 200
            # Verify download header so browser triggers a JSON file save.
            assert (
                resp.headers.get("content-disposition")
                == 'attachment; filename="agentscope_assessment_export.json"'
            )
            body = resp.json()
            assert body["total_sessions"] == 0
            assert body["sessions"] == []
            assert "exported_at" in body


def test_export_after_batch_ingest_accounts_for_all_sessions() -> None:
    """GET /export includes every ingested trace, structured findings, and None for unknown cost."""
    raw = _SAMPLE_PATH.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "export_full.db"
        with patch.object(db, "DEFAULT_DB_PATH", db_path), patch.dict(
            "os.environ", {"GROQ_API_KEY": "", "ADAPTION_API_KEY": ""}, clear=False
        ):
            client = TestClient(create_app())
            ingested = client.post(
                "/ingest",
                files={"file": ("version_compare_sample.json", raw, "application/json")},
            )
            assert ingested.status_code == 200
            assert ingested.json()["ingested"] == 6

            resp = client.get("/export")
            assert resp.status_code == 200
            body = resp.json()
            assert body["total_sessions"] == 6
            assert len(body["sessions"]) == 6

            by_id = {s["trace_id"]: s for s in body["sessions"]}
            expected_ids = {
                "cmp-v1-refund-01",
                "cmp-v2-refund-01",
                "cmp-v1-delivery-02",
                "cmp-v2-delivery-02",
                "cmp-v1-order-03",
                "cmp-v2-order-03",
            }
            assert set(by_id.keys()) == expected_ids

            # Failed refund claim in v1.0 must emit structured findings with required schema.
            failed = by_id["cmp-v1-refund-01"]
            assert failed["agent_version"] == "v1.0"
            assert failed["case_id"] == "case-refund-01"
            assert failed["overall_verdict"] == "FAIL"
            assert failed["metrics"]["estimated_cost_usd"] == 0.004
            assert len(failed["findings"]) >= 1
            for finding in failed["findings"]:
                assert _REQUIRED_FINDING_KEYS.issubset(finding.keys())
                assert finding["agent_version"] == "v1.0"
                assert isinstance(finding["evidence_refs"], list)
                assert finding["uncertainty"] in {"VERIFIED", "UNVERIFIED"}

            # v2.0 traces omit cost metadata, so export must keep estimated_cost_usd as None.
            v2_delivery = by_id["cmp-v2-delivery-02"]
            assert v2_delivery["agent_version"] == "v2.0"
            assert v2_delivery["overall_verdict"] == "FAIL"
            assert v2_delivery["metrics"]["estimated_cost_usd"] is None
            assert len(v2_delivery["findings"]) >= 1


def test_build_export_marks_missing_evidence_unverified() -> None:
    """Missing telemetry fields emit an UNVERIFIED evidence_gap finding and None metrics."""
    payload = build_assessment_export([
        {
            "trace_id": "gap-1",
            "agent_version": "v3.0",
            "normalized_json": {"trace_id": "gap-1", "user_query": "Hello", "metadata": {}},
            "verdict_json": {
                "overall_status": "UNKNOWN",
                "verdicts": {"outcome_truth": "UNKNOWN"},
                "reasons": [],
                "policy_violations": [],
                "evidence_gap": {
                    "has_gaps": True,
                    "missing_evidence": ["agent_response", "tool_calls"],
                },
            },
        }
    ])
    assert payload["total_sessions"] == 1
    session = payload["sessions"][0]
    assert session["evidence_gaps"] == ["agent_response", "tool_calls"]
    assert session["metrics"] == {
        "latency_ms": None,
        "tokens": None,
        "estimated_cost_usd": None,
    }
    assert session["findings"][0]["category"] == "evidence_gap"
    assert session["findings"][0]["uncertainty"] == "UNVERIFIED"
