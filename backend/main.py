"""FastAPI application entry point and core governance endpoints for AgentScope."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from backend.adapter import adapt_traces_with_raw
from backend.config import ALLOWED_HEADERS, ALLOWED_METHODS, get_settings
from backend.database import (
    DuplicateTraceError,
    get_metrics_summary,
    initialize_db,
    insert_traces_batch,
    list_traces,
)
from backend.models import CanonicalTrace, EvaluationResult
from engine import evaluate_trace

MAX_UPLOAD_BYTES = 2 * 1024 * 1024


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize SQLite storage on application startup."""
    initialize_db()
    yield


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

            verdict = evaluate_trace(norm_rec)
            batch_rows.append({
                "trace_id": trace_id,
                "raw_json": raw_rec,
                "normalized_json": norm_rec,
                "verdict_json": verdict,
            })
            summary_results.append({
                "trace_id": trace_id,
                "overall_status": verdict["overall_status"],
                "verdicts": verdict["verdicts"],
                "reasons": verdict["reasons"],
                "id_generated": id_generated,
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

    return application


app = create_app()
