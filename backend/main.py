"""FastAPI application entry point and core governance endpoints for AgentScope."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.adapter import adapt_traces_with_malformed
from backend.alerts import send_slack_alert
from backend.config import ALLOWED_HEADERS, ALLOWED_METHODS, get_settings
from backend.database import (
    count_customer_past_failures,
    get_customer_history,
    get_metrics_summary,
    get_trace,
    initialize_db,
    insert_trace,
    insert_traces_batch,
    list_traces,
    resolve_customer_key,
    save_customer_interaction,
    update_verdict,
)
from backend.exporter import build_assessment_export
from backend.langgraph_pipeline import build_agentscope_graph
from backend.main_helpers import (
    _TRIAGE_KEYS,
    _extract_upload,
    prepare_ingest_batch,
)
from backend.main_helpers import (
    CHAT_TIMEOUT_SECONDS as CHAT_TIMEOUT_SECONDS,
)
from backend.main_helpers import (
    MAX_UPLOAD_BYTES as MAX_UPLOAD_BYTES,
)
from backend.main_helpers import (
    ChatRequest as ChatRequest,
)
from backend.main_helpers import (
    ReplayRequest as ReplayRequest,
)
from backend.main_helpers import (
    _attach_triage as _attach_triage,
)
from backend.main_helpers import (
    _call_groq_chat as _call_groq_chat,
)
from backend.models import CanonicalTrace, EvaluationResult
from backend.rca import analyze_root_cause
from engine import evaluate_trace
from engine.comparator import compare_versions


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite storage on application startup."""
    initialize_db()
    yield


def create_app() -> FastAPI:
    """Create and configure the AgentScope FastAPI application."""
    settings = get_settings()
    application = FastAPI(title="AgentScope API", lifespan=_lifespan)

    # Enforce explicit origins and disable credentials to keep CORS surface minimal.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=list(ALLOWED_HEADERS),
    )

    @application.get("/health")
    def health() -> dict[str, bool]:
        """Return service liveness status."""
        return {"ok": True}

    @application.post("/ingest")
    async def ingest(
        request: Request,
        file: Annotated[UploadFile | None, File()] = None,
    ) -> dict[str, Any]:
        """Ingest JSON/CSV traces with per-record duplicate and malformed accounting."""
        filename, raw_bytes = await _extract_upload(request, file)
        try:
            pairs, parse_malformed = adapt_traces_with_malformed(filename, raw_bytes)
        except ValueError as exc:
            msg = str(exc)
            status = 413 if "2 MB" in msg else 400
            raise HTTPException(status_code=status, detail=msg) from None

        total_received = len(pairs) + len(parse_malformed)
        batch_rows, summary_results, duplicate_ids, malformed_details = prepare_ingest_batch(
            pairs, parse_malformed
        )

        if batch_rows:
            try:
                insert_traces_batch(batch_rows)
            except (sqlite3.Error, ValueError):
                raise HTTPException(
                    status_code=500, detail="Failed to persist ingested traces."
                ) from None

        return {
            "total_received": total_received,
            "ingested": len(summary_results),
            "ingested_count": len(summary_results),
            "duplicates": len(duplicate_ids),
            "malformed": len(malformed_details),
            "duplicate_ids": duplicate_ids,
            "malformed_details": malformed_details,
            "results": summary_results,
        }

    @application.post("/evaluate")
    def evaluate(trace: CanonicalTrace) -> dict[str, Any]:
        """Evaluate one canonical trace without persisting it."""
        norm_dict = trace.model_dump()
        result = evaluate_trace(norm_dict)
        result["agent_version"] = norm_dict.get("agent_version") or "unknown"
        result["case_id"] = norm_dict.get("case_id")
        validated = EvaluationResult(**result)
        return validated.model_dump()

    @application.get("/traces")
    def get_traces_endpoint(
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, list[dict[str, Any]]]:
        """Return paginated stored traces with raw, normalized, and verdict payloads."""
        try:
            return {"traces": list_traces(limit=limit, offset=offset)}
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database read failed.") from None

    @application.get("/metrics")
    def get_metrics_endpoint() -> dict[str, Any]:
        """Return aggregate KPI metrics across all stored traces."""
        try:
            return get_metrics_summary()
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database metrics query failed.") from None

    @application.get("/compare")
    def compare_endpoint(
        v1: Annotated[str | None, Query()] = None,
        v2: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        """Compare two stored agent_version cohorts across KPIs and matched cases."""
        try:
            # Read stored traces newest-first so latest runs represent repeated cases.
            stored = list_traces(limit=200, offset=0)
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database read failed.") from None
        return compare_versions(stored, v1=v1, v2=v2)

    @application.get("/export")
    def export_endpoint() -> JSONResponse:
        """Export every stored trace as a downloadable session-level assessment JSON."""
        all_traces: list[dict[str, Any]] = []
        offset = 0
        page_size = 200
        # Paginate until exhausted so exports always account for every stored session.
        try:
            while True:
                batch = list_traces(limit=page_size, offset=offset)
                all_traces.extend(batch)
                if len(batch) < page_size:
                    break
                offset += page_size
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database read failed.") from None

        payload = build_assessment_export(all_traces)
        return JSONResponse(
            content=payload,
            headers={
                "Content-Disposition": 'attachment; filename="agentscope_assessment_export.json"'
            },
        )

    @application.post("/alerts/slack")
    async def slack_alert_endpoint(request: Request) -> dict[str, Any]:
        """Dispatch a flagged trace alert to Slack when SLACK_WEBHOOK_URL is configured."""
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON payload.") from None
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Alert payload must be a JSON object.")
        return send_slack_alert(body)

    @application.post("/replay")
    def replay_trace(payload: ReplayRequest) -> dict[str, Any]:
        """Re-evaluate a stored normalized trace and update only its verdict_json."""
        try:
            record = get_trace(payload.trace_id)
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database read failed.") from None

        if record is None:
            raise HTTPException(status_code=404, detail="Trace not found.")

        previous_verdict = record.get("verdict_json")
        normalized = record.get("normalized_json")
        if not isinstance(normalized, dict):
            raise HTTPException(status_code=500, detail="Stored normalized trace is invalid.")

        try:
            canonical = CanonicalTrace(**normalized)
        except (TypeError, ValidationError):
            raise HTTPException(
                status_code=500, detail="Stored normalized trace failed schema validation."
            ) from None

        if canonical.trace_id != record["trace_id"]:
            raise HTTPException(status_code=500, detail="Stored trace_id mismatch.")

        try:
            raw_verdict = evaluate_trace(canonical.model_dump())
            raw_verdict["agent_version"] = record.get("agent_version") or canonical.agent_version
            raw_verdict["case_id"] = record.get("case_id") or canonical.case_id
            validated_verdict = EvaluationResult(**raw_verdict)
            new_verdict = validated_verdict.model_dump()
        except Exception:
            raise HTTPException(status_code=500, detail="Trace evaluation failed.") from None

        try:
            updated = update_verdict(payload.trace_id, new_verdict)
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database update failed.") from None

        if not updated:
            raise HTTPException(status_code=500, detail="Failed to persist replay verdict.")

        return {
            "trace_id": payload.trace_id,
            "replayed": True,
            "agent_version": validated_verdict.agent_version,
            "case_id": validated_verdict.case_id,
            "previous_verdict": previous_verdict,
            "new_verdict": new_verdict,
            "overall_status": validated_verdict.overall_status,
        }

    @application.post("/alerts/slack")
    def slack_alert(payload: dict[str, Any]) -> dict[str, Any]:
        """Forward a deduplicated failure alert to the configured SLACK_WEBHOOK_URL."""
        return send_slack_alert(payload)

    @application.post("/chat")
    def chat(payload: ChatRequest) -> dict[str, Any]:
        """Run the 4-node LangGraph pipeline, evaluate pre-hook, persist, and notify Slack."""
        trace_id = (
            payload.trace_id.strip()
            if isinstance(payload.trace_id, str) and payload.trace_id.strip()
            else str(uuid.uuid4())
        )
        customer_key = resolve_customer_key(payload.customer_id, payload.customer_email)

        try:
            history = (
                get_customer_history(customer_key, limit=5) if customer_key is not None else []
            )
            past_failures = (
                count_customer_past_failures(customer_key) if customer_key is not None else 0
            )
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database read failed.") from None

        # Adapt _call_groq_chat (2 args in main_helpers) for the 3-arg LangGraph caller.
        def _graph_llm(
            msg: str, hist: list[dict[str, str]], _tools: list[dict[str, Any]]
        ) -> tuple[str, dict[str, int] | None, float, str]:
            return _call_groq_chat(msg, hist)

        graph = build_agentscope_graph(_graph_llm)
        state = graph.invoke({
            "trace_id": trace_id,
            "user_query": payload.message,
            "history": history,
        })

        draft_response = str(state.get("draft_response") or "")
        final_response = str(state.get("final_response") or draft_response)
        tool_calls = list(state.get("tool_calls") or [])
        prehook_status = str(state.get("prehook_status") or "ALLOWED")
        violations = list(state.get("violations") or [])
        vuln_type = state.get("vulnerability_type")
        latency_ms = state.get("latency_ms")
        tokens = state.get("tokens")
        model = str(state.get("model") or "input-guard")
        version = (
            payload.agent_version.strip()
            if isinstance(payload.agent_version, str) and payload.agent_version.strip()
            else "unknown"
        )
        case_id = (
            payload.case_id.strip()
            if isinstance(payload.case_id, str) and payload.case_id.strip()
            else None
        )
        canonical = CanonicalTrace(
            trace_id=trace_id,
            user_query=payload.message,
            agent_response=final_response,
            tool_calls=tool_calls,
            latency_ms=latency_ms,
            tokens=tokens,
            agent_version=version,
            case_id=case_id,
            metadata={
                "model": model,
                "source": "live_chat",
                "has_customer_memory": customer_key is not None,
                "history_turns": len(history),
                "past_failures": past_failures,
                "prehook_status": prehook_status,
                "execution_status": state.get("execution_status"),
            },
        )
        norm_dict = canonical.model_dump()
        verdict = _attach_triage(norm_dict, past_failures)
        # Preserve graph-level pre-hook & RCA fields (e.g., PROMPT_INJECTION / PII_LEAK).
        for field in (
            "draft_response",
            "prehook_status",
            "final_response",
            "violations",
            "vulnerability_type",
            "root_cause_type",
            "root_cause",
            "evidence",
            "recommended_fix",
            "severity",
            "execution_status",
            "reasoning_summary",
            "selected_tools",
        ):
            verdict[field] = state.get(field)
        verdict["past_failures"] = past_failures

        try:
            stored = insert_trace(
                trace_id,
                norm_dict,
                norm_dict,
                verdict_json=verdict,
                agent_version=version,
                case_id=case_id,
            )
            if customer_key is not None:
                save_customer_interaction(customer_key, trace_id, payload.message, final_response)
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Trace ID already exists.") from None
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Failed to persist chat trace.") from None

        slack_notified = False
        if prehook_status == "BLOCKED" or verdict.get("overall_status") == "FAIL":
            alert_res = send_slack_alert({
                "trace_id": trace_id,
                "category": verdict.get("root_cause_type") or "POLICY_VIOLATION",
                "severity": verdict.get("severity") or "HIGH",
                "explanation": verdict.get("root_cause") or "Blocked by pre-hook.",
                "evidence": verdict.get("evidence") or [],
                "timestamp": datetime.now(UTC).isoformat(),
            })
            slack_notified = bool(alert_res.get("delivered") or alert_res.get("sent"))

        return {
            "trace_id": trace_id,
            "agent_version": version,
            "case_id": case_id,
            "agent_response": final_response,
            "draft_response": draft_response,
            "final_response": final_response,
            "prehook_status": prehook_status,
            "violations": violations,
            "vulnerability_type": vuln_type,
            "root_cause_type": state.get("root_cause_type"),
            "root_cause": state.get("root_cause"),
            "evidence": state.get("evidence") or [],
            "recommended_fix": state.get("recommended_fix"),
            "severity": state.get("severity"),
            "execution_status": state.get("execution_status"),
            "reasoning_summary": state.get("reasoning_summary"),
            "selected_tools": state.get("selected_tools") or [],
            "tool_calls": tool_calls,
            "slack_notified": slack_notified,
            "trace": stored,
            **{k: verdict[k] for k in _TRIAGE_KEYS},
        }

    return application


app = create_app()
