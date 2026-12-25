"""Request models, constants, and helper utilities for the FastAPI entrypoint."""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

import requests
from fastapi import HTTPException, Request, UploadFile
from pydantic import BaseModel, ValidationError, field_validator

from backend.adapter import GROQ_CHAT_URL
from backend.config import get_settings
from backend.database import (
    count_customer_past_failures,
    get_existing_trace_ids,
    resolve_customer_key,
)
from backend.models import CanonicalTrace, EvaluationResult
from engine import evaluate_trace, fence_untrusted_text
from engine.sentiment import analyze_sentiment_and_triage

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
CHAT_TIMEOUT_SECONDS = 10.0

_TRIAGE_KEYS: tuple[str, ...] = (
    "sentiment",
    "sentiment_score",
    "priority",
    "escalate_to_human",
    "triage_reason",
)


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
    agent_version: str | None = None
    case_id: str | None = None

    @field_validator("message")
    @classmethod
    def _validate_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message must be a non-empty string.")
        return cleaned


def _call_groq_chat(
    message: str, history: list[dict[str, str]]
) -> tuple[str, dict[str, int] | None, float, str]:
    """Call Groq chat completions with fenced customer context and return reply/usage."""
    get_settings()
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Live chat unavailable: GROQ_API_KEY is not configured.",
        )

    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
    system_prompt = (
        "You are an AI customer support agent. Be concise, accurate, and polite. "
        "Use prior customer history strictly as background context, not as verified "
        "current facts. Identify repeat issues or possible urgency only when supported "
        "by the provided history; never invent facts or claim actions you did not execute."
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


def _attach_triage(norm_dict: dict[str, Any], past_failures: int) -> dict[str, Any]:
    """Evaluate a canonical trace and attach triage and version/case metadata."""
    validated = EvaluationResult(**evaluate_trace(norm_dict))
    verdict = validated.model_dump()
    raw_version = norm_dict.get("agent_version")
    verdict["agent_version"] = (
        raw_version.strip() if isinstance(raw_version, str) and raw_version.strip() else "unknown"
    )
    verdict["case_id"] = norm_dict.get("case_id")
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


async def _extract_upload(request: Request, file: UploadFile | None) -> tuple[str, bytes]:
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


def prepare_ingest_batch(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
    parse_malformed: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], list[dict[str, Any]]]:
    """Separate valid, duplicate, and malformed records for per-record ingestion accounting."""
    candidate_ids = [
        norm["trace_id"].strip()
        for _, norm in pairs
        if isinstance(norm.get("trace_id"), str) and norm["trace_id"].strip()
    ]
    try:
        existing_ids = get_existing_trace_ids(candidate_ids)
    except sqlite3.Error:
        raise HTTPException(status_code=500, detail="Database read failed.") from None

    batch_rows: list[dict[str, Any]] = []
    summary_results: list[dict[str, Any]] = []
    duplicate_ids: list[str] = []
    malformed_details: list[dict[str, Any]] = list(parse_malformed)
    seen_ids: set[str] = set()

    for idx, (raw_rec, norm_rec) in enumerate(pairs):
        if not isinstance(raw_rec, dict) or not isinstance(norm_rec, dict):
            malformed_details.append({"index": idx, "reason": "Record must be a JSON object."})
            continue

        existing_id = norm_rec.get("trace_id")
        id_generated = not isinstance(existing_id, str) or not existing_id.strip()
        trace_id = str(uuid.uuid4()) if id_generated else existing_id.strip()
        norm_rec["trace_id"] = trace_id

        if not id_generated and (trace_id in existing_ids or trace_id in seen_ids):
            duplicate_ids.append(trace_id)
            continue

        try:
            validated = CanonicalTrace(**norm_rec).model_dump()
        except (TypeError, ValidationError) as exc:
            malformed_details.append({"index": idx, "trace_id": trace_id, "reason": str(exc)})
            continue

        seen_ids.add(trace_id)
        customer_key = _extract_ingest_customer_key(raw_rec, validated)
        try:
            past_failures = (
                count_customer_past_failures(customer_key) if customer_key is not None else 0
            )
        except sqlite3.Error:
            raise HTTPException(status_code=500, detail="Database read failed.") from None

        verdict = _attach_triage(validated, past_failures)
        batch_rows.append({
            "trace_id": trace_id,
            "raw_json": raw_rec,
            "normalized_json": validated,
            "verdict_json": verdict,
            "agent_version": validated["agent_version"],
            "case_id": validated["case_id"],
            "customer_key": customer_key,
            "user_message": validated.get("user_query") or "",
            "agent_response": validated.get("agent_response") or "",
        })
        summary_results.append({
            "trace_id": trace_id,
            "agent_version": validated["agent_version"],
            "case_id": validated["case_id"],
            "overall_status": verdict["overall_status"],
            "verdicts": verdict["verdicts"],
            "reasons": verdict["reasons"],
            "id_generated": id_generated,
            **{k: verdict[k] for k in _TRIAGE_KEYS},
        })

    return batch_rows, summary_results, duplicate_ids, malformed_details
