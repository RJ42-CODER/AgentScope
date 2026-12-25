"""Three-stage trace schema adapter for AgentScope ingestion."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
from typing import Any

import requests

from backend.config import get_settings
from engine import fence_untrusted_text, validate_upload

MAX_BATCH_SIZE = 50
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_TIMEOUT_SECONDS = 5.0

CANONICAL_FIELDS: tuple[str, ...] = (
    "trace_id",
    "user_query",
    "agent_response",
    "tool_calls",
    "latency_ms",
    "tokens",
    "metadata",
)

ALIAS_MAP: dict[str, str] = {
    "userquery": "user_query",
    "msg": "user_query",
    "prompt": "user_query",
    "usermessage": "user_query",
    "query": "user_query",
    "agentresponse": "agent_response",
    "reply": "agent_response",
    "botmsg": "agent_response",
    "response": "agent_response",
    "assistantmessage": "agent_response",
    "traceid": "trace_id",
    "id": "trace_id",
    "latencyms": "latency_ms",
    "durationms": "latency_ms",
    "latency": "latency_ms",
    "toolcalls": "tool_calls",
    "tools": "tool_calls",
    "tokenusage": "tokens",
    "tokens": "tokens",
    "meta": "metadata",
    "metadata": "metadata",
}


def _normalize_key(key: str) -> str:
    """Normalize case, spaces, hyphens, and underscores for alias matching."""
    return re.sub(r"[\s_-]+", "", key.strip()).lower()

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
_SECRET_RE = re.compile(
    r"(?i)(sk-[A-Za-z0-9_-]{10,}|bearer\s+\S+|(?:api_key|secret|token|password)\s*[:=]\s*\S+)"
)


def _maybe_parse_json(value: Any) -> Any:
    """Parse JSON-encoded strings for structured CSV/JSON fields when applicable."""
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not stripped:
        return None
    if stripped[0] in ("{", "["):
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            return stripped
    return stripped


def _parse_payload(filename: str, payload: bytes | str) -> list[dict[str, Any]]:
    """Stage 1: Validate upload with engine gate and parse JSON or CSV into raw dicts."""
    gate = validate_upload(filename, payload)
    if not gate["allowed"]:
        raise ValueError(gate["reason"] or "Invalid upload payload.")

    ext = gate["extension"]
    if ext not in {".json", ".csv"}:
        raise ValueError(f"Unsupported file type '{ext}'. Allowed: .json, .csv.")

    text = gate["sanitized_text"].strip()
    if not text:
        raise ValueError("Uploaded file is empty.")

    if ext == ".json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            raise ValueError("Malformed JSON payload.") from None
        if isinstance(parsed, dict):
            records = [parsed]
        elif isinstance(parsed, list):
            if not parsed:
                raise ValueError("JSON array contains no trace records.")
            if not all(isinstance(item, dict) for item in parsed):
                raise ValueError("JSON array must contain only objects.")
            records = parsed
        else:
            raise ValueError("JSON payload must be an object or an array of objects.")
    else:
        try:
            reader = csv.DictReader(io.StringIO(text))
            if not reader.fieldnames or any(not str(f or "").strip() for f in reader.fieldnames):
                raise ValueError("Malformed CSV header.")
            records = []
            for row in reader:
                if None in row:
                    raise ValueError("Malformed CSV row: column count mismatch.")
                records.append({k: _maybe_parse_json(v) for k, v in row.items()})
        except csv.Error:
            raise ValueError("Malformed CSV payload.") from None
        if not records:
            raise ValueError("CSV file contains no trace records.")

    if len(records) > MAX_BATCH_SIZE:
        raise ValueError(f"Batch size ({len(records)}) exceeds maximum of {MAX_BATCH_SIZE} traces.")
    return records


def _redact_value(value: Any) -> Any:
    """Redact emails, phone numbers, credentials, and long text before external LLM calls."""
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = _SECRET_RE.sub("[REDACTED_CREDENTIAL]", text)
    return text[:120] + ("..." if len(text) > 120 else "")


def _infer_groq_mapping(unfamiliar_keys: list[str], sample_row: dict[str, Any]) -> dict[str, str]:
    """Stage 2 (optional): Ask Groq to map unfamiliar keys to canonical schema fields."""
    get_settings()
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or not unfamiliar_keys:
        return {}

    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile"
    safe_sample = {k: _redact_value(sample_row.get(k)) for k in unfamiliar_keys if k in sample_row}
    fenced = fence_untrusted_text(json.dumps({"keys": unfamiliar_keys, "sample": safe_sample}))
    prompt = (
        f"Map unfamiliar source keys to canonical fields {list(CANONICAL_FIELDS)}. "
        "Return strict JSON object {source_key: canonical_field} for confident matches only.\n"
        f"{fenced}"
    )

    try:
        resp = requests.post(
            GROQ_CHAT_URL,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=GROQ_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return {}
        content = resp.json()["choices"][0]["message"]["content"]
        proposed = json.loads(content)
        if not isinstance(proposed, dict):
            return {}
        return {
            str(k): str(v)
            for k, v in proposed.items()
            if k in unfamiliar_keys and v in CANONICAL_FIELDS
        }
    except (
        requests.RequestException,
        json.JSONDecodeError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
    ):
        return {}


def _convert_api_res(value: Any) -> list[dict[str, Any]] | None:
    """Convert api_res into a valid tool_calls list only when structure supports it."""
    parsed = _maybe_parse_json(value)
    if isinstance(parsed, list) and all(isinstance(i, dict) for i in parsed) and parsed:
        return parsed
    if isinstance(parsed, dict):
        has_tool = any(
            isinstance(parsed.get(k), str) and parsed.get(k).strip()
            for k in ("name", "tool", "function")
        )
        nested_status = (
            parsed.get("result", {}).get("status")
            if isinstance(parsed.get("result"), dict)
            else None
        )
        status = parsed.get("status") or nested_status
        if has_tool or isinstance(status, str):
            name = (
                parsed.get("name")
                or parsed.get("tool")
                or parsed.get("function")
                or "api_call"
            )
            args = parsed.get("arguments") if isinstance(parsed.get("arguments"), dict) else {}
            res = (
                parsed.get("result")
                if isinstance(parsed.get("result"), dict)
                else {"status": status}
            )
            return [{"name": name, "arguments": args, "result": res}]
    return None


def _coerce_field(field: str, value: Any) -> Any:
    """Stage 3: Validate and normalize a canonical field value without inventing data."""
    val = _maybe_parse_json(value)
    if val is None:
        return None
    if field in {"trace_id", "user_query", "agent_response"}:
        text = str(val).strip()
        return text if text else None
    if field == "latency_ms":
        if isinstance(val, bool):
            return None
        try:
            num = float(val)
            if not math.isfinite(num):
                return None
            return int(num) if num.is_integer() and isinstance(val, int) else num
        except (TypeError, ValueError):
            return None
    if field == "tool_calls":
        return [c for c in val if isinstance(c, dict)] if isinstance(val, list) else None
    if field in {"tokens", "metadata"}:
        return dict(val) if isinstance(val, dict) else None
    return val


def _normalize_record(record: dict[str, Any], groq_map: dict[str, str]) -> dict[str, Any]:
    """Apply canonical precedence, alias/Groq mapping, and missing-field completion."""
    out: dict[str, Any] = {field: None for field in CANONICAL_FIELDS}
    unmapped: dict[str, Any] = {}

    for key, val in record.items():
        if key in CANONICAL_FIELDS:
            out[key] = _coerce_field(key, val)

    for key, val in record.items():
        if key in CANONICAL_FIELDS:
            continue
        nk = _normalize_key(key)
        if nk in ALIAS_MAP:
            target = ALIAS_MAP[nk]
            if out[target] is None:
                out[target] = _coerce_field(target, val)
        elif nk == "apires":
            converted = _convert_api_res(val) if out["tool_calls"] is None else None
            if converted is not None:
                out["tool_calls"] = converted
            else:
                unmapped[key] = val
        elif key in groq_map:
            target = groq_map[key]
            if out[target] is None:
                out[target] = _coerce_field(target, val)
        else:
            unmapped[key] = val

    if unmapped:
        meta = dict(out["metadata"]) if isinstance(out["metadata"], dict) else {}
        meta["unmapped_fields"] = unmapped
        out["metadata"] = meta
    return out


def adapt_traces_with_raw(
    filename: str, payload: bytes | str
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Return (sanitized_raw_record, normalized_record) pairs for ingestion."""
    records = _parse_payload(filename, payload)
    unfamiliar = sorted({
        k
        for rec in records
        for k in rec
        if (
            k not in CANONICAL_FIELDS
            and _normalize_key(k) not in ALIAS_MAP
            and _normalize_key(k) not in {"apires", "customerid", "customeremail"}
        )
    })
    groq_map = _infer_groq_mapping(unfamiliar, records[0]) if unfamiliar else {}
    return [(rec, _normalize_record(rec, groq_map)) for rec in records]


def adapt_traces(filename: str, payload: bytes | str) -> list[dict[str, Any]]:
    """Validate, parse, and normalize untrusted JSON/CSV trace payloads into canonical dicts."""
    return [norm for _, norm in adapt_traces_with_raw(filename, payload)]
