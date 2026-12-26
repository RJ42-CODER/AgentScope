"""Unit and API tests for agent version comparison, unknown-cost handling, and case diffs."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import database as db
from backend.main import create_app
from engine.comparator import compare_versions

_SAMPLE_PATH = Path(__file__).resolve().parent.parent / "samples" / "version_compare_sample.json"


def test_compare_versions_metrics_and_unknown_never_zero() -> None:
    """Missing cost, tokens, and latency remain None rather than defaulting to 0."""
    traces = [
        {
            "trace_id": "v1-a",
            "agent_version": "v1.0",
            "case_id": "c1",
            "user_query": "Refund?",
            "tool_calls": [{"name": "issue_refund", "status": "failed"}],
            "latency_ms": 1000,
            "tokens": {"total": 200},
            "metadata": {"cost": "$0.01"},
            "verdict_json": {"overall_status": "FAIL", "escalate_to_human": True},
        },
        {
            "trace_id": "v2-a",
            "agent_version": "v2.0",
            "case_id": "c1",
            "user_query": "Refund?",
            "tool_calls": [{"name": "issue_refund", "status": "success"}],
            # Omit latency, tokens, and cost on v2.0 to verify strict None handling.
            "metadata": {},
            "verdict_json": {"overall_status": "PASS", "escalate_to_human": False},
        },
    ]

    result = compare_versions(traces, "v1.0", "v2.0")
    assert result["versions"] == ["v1.0", "v2.0"]
    assert result["metrics"]["v1"]["total_sessions"] == 1
    assert result["metrics"]["v1"]["task_completion_rate"] == 0.0
    assert result["metrics"]["v1"]["escalation_rate"] == 100.0
    assert result["metrics"]["v1"]["tool_failure_rate"] == 100.0
    assert result["metrics"]["v1"]["estimated_cost_usd"] == 0.01

    # Unknown telemetry in v2.0 must stay None, and matching deltas must also be None.
    m2 = result["metrics"]["v2"]
    assert m2["avg_latency_ms"] is None
    assert m2["total_tokens"] is None
    assert m2["avg_tokens"] is None
    assert m2["estimated_cost_usd"] is None
    assert result["deltas"]["avg_latency_ms"] is None
    assert result["deltas"]["estimated_cost_usd"] is None
    assert result["deltas"]["task_completion_rate"] == 100.0
    assert result["matched_cases"][0]["status"] == "IMPROVEMENT"


def test_compare_versions_query_fallback_and_regression() -> None:
    """When case_id is absent, matching falls back to normalized user_query."""
    traces = [
        {
            "trace_id": "old-1",
            "agent_version": "alpha",
            "user_query": "  Where is   my order? ",
            "verdict_json": {"overall_status": "PASS"},
        },
        {
            "trace_id": "new-1",
            "agent_version": "beta",
            "user_query": "where is my order?",
            "verdict_json": {"overall_status": "FAIL"},
        },
    ]

    result = compare_versions(traces)
    assert result["v1"] == "alpha"
    assert result["v2"] == "beta"
    assert len(result["matched_cases"]) == 1
    pair = result["matched_cases"][0]
    assert pair["match_source"] == "user_query"
    assert pair["status"] == "REGRESSION"
    assert result["summary"]["regressions"] == 1


def test_compare_endpoint_with_sample_fixture() -> None:
    """GET /compare auto-selects versions and classifies all 3 sample cases accurately."""
    raw = _SAMPLE_PATH.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "compare_api.db"
        with patch.object(db, "DEFAULT_DB_PATH", db_path), patch.dict(
            "os.environ", {"GROQ_API_KEY": "", "ADAPTION_API_KEY": ""}, clear=False
        ):
            client = TestClient(create_app())
            # Empty DB reports fewer than 2 versions cleanly without crashing.
            empty = client.get("/compare")
            assert empty.status_code == 200
            assert empty.json()["versions"] == []
            assert empty.json()["metrics"] is None

            ingested = client.post(
                "/ingest",
                files={"file": ("version_compare_sample.json", raw, "application/json")},
            )
            assert ingested.status_code == 200
            assert ingested.json()["ingested"] == 6

            comp = client.get("/compare")
            assert comp.status_code == 200
            body = comp.json()
            assert body["versions"] == ["v1.0", "v2.0"]
            assert body["v1"] == "v1.0"
            assert body["v2"] == "v2.0"
            assert body["summary"] == {
                "total_matched": 3,
                "improvements": 1,
                "regressions": 1,
                "unchanged": 1,
            }
            # v2.0 has no cost metadata, so estimated_cost_usd must stay None.
            assert body["metrics"]["v1"]["estimated_cost_usd"] == 0.008
            assert body["metrics"]["v2"]["estimated_cost_usd"] is None
            assert body["deltas"]["estimated_cost_usd"] is None

            by_case = {row["case_id"]: row["status"] for row in body["matched_cases"]}
            assert by_case == {
                "case-refund-01": "IMPROVEMENT",
                "case-delivery-02": "REGRESSION",
                "case-order-03": "UNCHANGED",
            }
