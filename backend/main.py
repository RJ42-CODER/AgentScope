"""FastAPI application entry point and core governance endpoints for AgentScope."""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import requests
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ValidationError, field_validator

from backend.adapter import GROQ_CHAT_URL, adapt_traces_with_raw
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
from backend.langgraph_pipeline import build_agentscope_graph
from backend.models import CanonicalTrace, EvaluationResult
from backend.rca import analyze_root_cause
from backend.slack_notifier import send_slack_alert
from engine import evaluate_trace, fence_untrusted_text
from engine.sentiment import analyze_sentiment_and_triage

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
CHAT_TIMEOUT_SECONDS = 10.0


class ReplayRequest(BaseModel):
    """Request payload for re-evaluating an existing stored trace."""

    trace_id: str

    @field_validator("trace_id")
    @classmethod
    def _validate_trace_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("trace_id must be a non-empty string.")
        return cleaned


class ChatRequest(BaseModel):
    """Request payload for the live support chat endpoint."""

    message: str
    trace_id: str | None = None
    customer_id: str | None = None
    customer_email: str | None = None

    @field_validator("message")
    @classmethod
    def _validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must be a non-empty string.")
        return cleaned


def _call_groq_chat(
    message: str,
    history: list[dict[str, str]],
    tool_calls: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, int] | None, float, str]:
    """Call Groq chat completions with fenced customer context and tool evidence."""
    get_settings()
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Live chat unavailable: GROQ_API_KEY is not configured.",
        )

    model = (
        os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
        or "openai/gpt-oss-120b"
    )
    system_prompt = (
        "You are an AI customer support agent. Be concise, accurate, and polite. "
        "Use prior customer history strictly as background context, not as verified "
        "current facts. Rely ONLY on verified tool results before claiming an order "
        "or refund action succeeded; if a tool failed, explain clearly without "
        "pretending the operation succeeded."
    )
    llm_messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    if history:
        bounded_lines = [
            f"Turn {idx + 1}: customer={item['user_message'][:300]} | "
            f"agent={item['agent_response'][:300]}"
            for idx, item in enumerate(history)
        ]
        fenced_history = fence_untrusted_text("\n".join(bounded_lines))
        llm_messages.append({
            "role": "system",
            "content": f"Recent customer history (context only):\n{fenced_history}",
        })
    if tool_calls:
        tool_summary = fence_untrusted_text(str(tool_calls)[:1200])
        llm_messages.append({
            "role": "system",
            "content": f"Executed tool results (verified evidence):\n{tool_summary}",
        })
    llm_messages.append({"role": "user", "content": fence_untrusted_text(message)})

    started = time.perf_counter()
    try:
        resp = requests.post(
            GROQ_CHAT_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={"model": model, "temperature": 0.2, "messages": llm_messages},
            timeout=CHAT_TIMEOUT_SECONDS,
        )
    except requests.Timeout:
        raise HTTPException(status_code=504, detail="Chat upstream timed out.") from None
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="Chat upstream request failed.") from None

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    if resp.status_code == 429:
        raise HTTPException(status_code=429, detail="Chat upstream rate limit exceeded.")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail="Chat upstream returned an error.")

    try:
        body = resp.json()
        reply = str(body["choices"][0]["message"]["content"]).strip()
        if not reply:
            raise ValueError("Empty reply")
        usage = body.get("usage")
        tokens = (
            {
                "prompt": int(usage.get("prompt_tokens", 0)),
                "completion": int(usage.get("completion_tokens", 0)),
                "total": int(usage.get("total_tokens", 0)),
            }
            if isinstance(usage, dict)
            else None
        )
        return reply, tokens, latency_ms, model
    except (ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(
            status_code=502, detail="Invalid response from chat upstream."
        ) from None


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite storage on application startup."""
    initialize_db()
    yield


_TRIAGE_KEYS: tuple[str, ...] = (
    "sentiment",
    "sentiment_score",
    "priority",
    "escalate_to_human",
    "triage_reason",
)


def _attach_triage(norm_dict: dict[str, Any], past_failures: int) -> dict[str, Any]:
    """Evaluate a canonical trace and attach deterministic sentiment/triage fields."""
    validated = EvaluationResult(**evaluate_trace(norm_dict))
    verdict = validated.model_dump()
    try:
        triage = analyze_sentiment_and_triage(
            str(norm_dict.get("user_query") or ""),
            validated.overall_status,
            past_failures,
        )
    except Exception:
        raise HTTPException(status_code=500, detail="Sentiment triage failed.") from None

    for key in _TRIAGE_KEYS:
        if key not in triage:
            raise HTTPException(status_code=500, detail="Incomplete sentiment triage output.")
        verdict[key] = triage[key]
    rca = analyze_root_cause(
        norm_dict.get("tool_calls"),
        verdict,
        user_query=str(norm_dict.get("user_query") or ""),
    )
    verdict.update(rca)
    return verdict


def _extract_ingest_customer_key(
    raw_rec: dict[str, Any], norm_rec: dict[str, Any]
) -> str | None:
    """Resolve customer_key from explicit raw or metadata customer identifiers."""
    meta = norm_rec.get("metadata") if isinstance(norm_rec.get("metadata"), dict) else {}
    unmapped = (
        meta.get("unmapped_fields") if isinstance(meta.get("unmapped_fields"), dict) else {}
    )
    cid = raw_rec.get("customer_id") or meta.get("customer_id") or unmapped.get("customer_id")
    cemail = (
        raw_rec.get("customer_email")
        or meta.get("customer_email")
        or unmapped.get("customer_email")
    )
    return resolve_customer_key(
        cid if isinstance(cid, str) else None,
        cemail if isinstance(cemail, str) else None,
    )


async def _extract_upload(
    request: Request, file: UploadFile | None
) -> tuple[str, bytes]:
    """Extract filename and raw bytes from multipart upload or raw JSON/CSV body."""
    if file is not None:
        filename = (file.filename or "").strip()
        ext = Path(filename).suffix.lower()
        if ext not in {".json", ".csv"}:
            raise HTTPException(
                status_code=415,
                detail="Unsupported file type. Only .json and .csv are accepted.",
            )
        raw_bytes = await file.read()
    else:
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type in {"application/json", "text/json"}:
            filename = "payload.json"
        elif content_type in {"text/csv", "application/csv"}:
            filename = "payload.csv"
        else:
            raise HTTPException(
                status_code=415,
                detail="Unsupported Content-Type. Use multipart/form-data, JSON, or CSV.",
            )
        raw_bytes = await request.body()

    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Payload exceeds 2 MB limit.")
    return filename, raw_bytes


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

        graph = build_agentscope_graph(_call_groq_chat)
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

        canonical = CanonicalTrace(
            trace_id=trace_id,
            user_query=payload.message,
            agent_response=final_response,
            tool_calls=tool_calls,
            latency_ms=latency_ms,
            tokens=tokens,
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
            stored = insert_trace(trace_id, norm_dict, norm_dict, verdict_json=verdict)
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
            slack_notified = bool(alert_res.get("sent"))

        return {
            "trace_id": trace_id,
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
