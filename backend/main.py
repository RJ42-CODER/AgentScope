"""FastAPI application entry point and core governance endpoints for AgentScope."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from backend.adapter import adapt_traces_with_raw
from backend.config import ALLOWED_HEADERS, ALLOWED_METHODS, get_settings
from backend.database import (
    DuplicateTraceError,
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
from backend.main_helpers import (
    _TRIAGE_KEYS,
    _extract_ingest_customer_key,
    _extract_upload,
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
from engine import evaluate_trace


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
        """Ingest JSON/CSV traces, normalize, evaluate, and persist atomically."""
        filename, raw_bytes = await _extract_upload(request, file)
        try:
            pairs = adapt_traces_with_raw(filename, raw_bytes)
        except ValueError as exc:
            msg = str(exc)
            status = 413 if "2 MB" in msg else 400
            raise HTTPException(status_code=status, detail=msg) from None

        batch_rows: list[dict[str, Any]] = []
        summary_results: list[dict[str, Any]] = []
        for raw_rec, norm_rec in pairs:
            existing_id = norm_rec.get("trace_id")
            id_generated = not isinstance(existing_id, str) or not existing_id.strip()
            trace_id = str(uuid.uuid4()) if id_generated else existing_id.strip()
            norm_rec["trace_id"] = trace_id

            customer_key = _extract_ingest_customer_key(raw_rec, norm_rec)
            try:
                past_failures = (
                    count_customer_past_failures(customer_key)
                    if customer_key is not None
                    else 0
                )
            except sqlite3.Error:
                raise HTTPException(status_code=500, detail="Database read failed.") from None

            verdict = _attach_triage(norm_rec, past_failures)
            batch_rows.append({
                "trace_id": trace_id,
                "raw_json": raw_rec,
                "normalized_json": norm_rec,
                "verdict_json": verdict,
                "customer_key": customer_key,
                "user_message": norm_rec.get("user_query") or "",
                "agent_response": norm_rec.get("agent_response") or "",
            })
            summary_results.append({
                "trace_id": trace_id,
                "overall_status": verdict["overall_status"],
                "verdicts": verdict["verdicts"],
                "reasons": verdict["reasons"],
                "id_generated": id_generated,
                **{k: verdict[k] for k in _TRIAGE_KEYS},
            })

        try:
            insert_traces_batch(batch_rows)
        except DuplicateTraceError:
            raise HTTPException(
                status_code=409,
                detail="Duplicate trace_id detected; batch rejected without partial writes.",
            ) from None
        except (sqlite3.Error, ValueError):
            raise HTTPException(
                status_code=500,
                detail="Failed to persist ingested traces.",
            ) from None

        return {"ingested_count": len(summary_results), "results": summary_results}

    @application.post("/evaluate")
    def evaluate(trace: CanonicalTrace) -> dict[str, Any]:
        """Evaluate one canonical trace without persisting it."""
        result = evaluate_trace(trace.model_dump())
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
            "previous_verdict": previous_verdict,
            "new_verdict": new_verdict,
            "overall_status": validated_verdict.overall_status,
        }

    @application.post("/chat")
    def chat(payload: ChatRequest) -> dict[str, Any]:
        """Run live Groq support chat with bounded customer memory, evaluate, and persist."""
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

        agent_response, tokens, latency_ms, model = _call_groq_chat(payload.message, history)
        canonical = CanonicalTrace(
            trace_id=trace_id,
            user_query=payload.message,
            agent_response=agent_response,
            tool_calls=[],
            latency_ms=latency_ms,
            tokens=tokens,
            metadata={
                "model": model,
                "source": "live_chat",
                "has_customer_memory": customer_key is not None,
                "history_turns": len(history),
            },
        )
        norm_dict = canonical.model_dump()
        verdict = _attach_triage(norm_dict, past_failures)

        try:
            stored = insert_trace(trace_id, norm_dict, norm_dict, verdict_json=verdict)
            if customer_key is not None:
                save_customer_interaction(customer_key, trace_id, payload.message, agent_response)
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Trace ID already exists.") from None
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Failed to persist chat trace.") from None

        return {
            "trace_id": trace_id,
            "agent_response": agent_response,
            "trace": stored,
            **{k: verdict[k] for k in _TRIAGE_KEYS},
        }

    return application


app = create_app()
