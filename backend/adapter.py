"""Three-stage trace schema adapter for AgentScope ingestion."""

from __future__ import annotations

import csv
import io
import json
import math
from typing import Any

import requests

from backend.adapter_adaption import (
    ADAPTION_DEFAULT_MODEL as ADAPTION_DEFAULT_MODEL,
)
from backend.adapter_adaption import (
    ADAPTION_RESPONSES_URL as ADAPTION_RESPONSES_URL,
)
from backend.adapter_adaption import (
    ADAPTION_TIMEOUT_SECONDS as ADAPTION_TIMEOUT_SECONDS,
)
from backend.adapter_adaption import (
    PROTECTED_IDENTITY_KEYS as _PROTECTED_IDENTITY_KEYS,
)
from backend.adapter_adaption import (
    _describe_value_type,
    _infer_adaption_mapping,
    _normalize_key,
)
from engine import validate_upload

MAX_BATCH_SIZE = 50
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_AGENT_VERSION = "unknown"

CANONICAL_FIELDS: tuple[str, ...] = (
    "trace_id",
    "user_query",
    "agent_response",
    "tool_calls",
    "latency_ms",
    "tokens",
    "metadata",
    "agent_version",
    "case_id",
)
REQUIRED_CANONICAL_FIELDS: tuple[str, ...] = ("user_query", "agent_response")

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
    "agentversion": "agent_version",
    "version": "agent_version",
    "modelversion": "agent_version",
    "release": "agent_version",
    "caseid": "case_id",
    "scenarioid": "case_id",
    "testcaseid": "case_id",
}

_VERSION_ALIASES: tuple[str, ...] = ("agent_version", "version", "model_version", "release")
_CASE_ALIASES: tuple[str, ...] = ("case_id", "scenario_id", "test_case_id")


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


def _parse_payload(
    filename: str, payload: bytes | str, *, allow_malformed_items: bool = False
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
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

    malformed: list[dict[str, Any]] = []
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
            if allow_malformed_items:
                if len(parsed) > MAX_BATCH_SIZE:
                    raise ValueError(
                        f"Batch size ({len(parsed)}) exceeds maximum of {MAX_BATCH_SIZE} traces."
                    )
                records = []
                for idx, item in enumerate(parsed):
                    if isinstance(item, dict):
                        records.append(item)
                    else:
                        malformed.append({"index": idx, "reason": "Record must be a JSON object."})
                return records, malformed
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
            for idx, row in enumerate(reader):
                if None in row:
                    if allow_malformed_items:
                        malformed.append(
                            {"index": idx, "reason": "Malformed CSV row: column count mismatch."}
                        )
                        continue
                    raise ValueError("Malformed CSV row: column count mismatch.")
                records.append({k: _maybe_parse_json(v) for k, v in row.items()})
        except csv.Error:
            raise ValueError("Malformed CSV payload.") from None
        if not records and not malformed:
            raise ValueError("CSV file contains no trace records.")

    if len(records) + len(malformed) > MAX_BATCH_SIZE:
        total = len(records) + len(malformed)
        raise ValueError(f"Batch size ({total}) exceeds maximum of {MAX_BATCH_SIZE} traces.")
    return records, malformed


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
    if field in {"trace_id", "user_query", "agent_response", "agent_version", "case_id"}:
        if isinstance(val, (dict, list, bool)):
            return None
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


def _pick_meta_alias(meta: dict[str, Any] | None, aliases: tuple[str, ...]) -> str | None:
    """Return the first non-empty string value matching alias keys in metadata."""
    if not isinstance(meta, dict):
        return None
    for alias in aliases:
        target_nk = _normalize_key(alias)
        for key, val in meta.items():
            if isinstance(key, str) and _normalize_key(key) == target_nk:
                coerced = _coerce_field("case_id", val)
                if coerced is not None:
                    return coerced
    return None


def _normalize_record(record: dict[str, Any], adaption_map: dict[str, str]) -> dict[str, Any]:
    """Apply canonical precedence, alias/Adaption mapping, and metadata defaults."""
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
        elif key in adaption_map:
            target = adaption_map[key]
            if out[target] is None:
                out[target] = _coerce_field(target, val)
        else:
            unmapped[key] = val

    # Fall back to nested metadata keys for agent_version and case_id before applying defaults.
    meta = out["metadata"] if isinstance(out["metadata"], dict) else None
    if out["agent_version"] is None:
        out["agent_version"] = _pick_meta_alias(meta, _VERSION_ALIASES) or DEFAULT_AGENT_VERSION
    if out["case_id"] is None:
        out["case_id"] = _pick_meta_alias(meta, _CASE_ALIASES)

    if unmapped:
        updated_meta = dict(meta) if meta is not None else {}
        updated_meta["unmapped_fields"] = unmapped
        out["metadata"] = updated_meta
    return out


def _adapt_records(
    records: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Normalize parsed dicts deterministically, invoking Adaption only for missing fields."""
    if not records:
        return []
    deterministic = [_normalize_record(rec, {}) for rec in records]
    missing_required = sorted({
        req
        for norm in deterministic
        for req in REQUIRED_CANONICAL_FIELDS
        if norm.get(req) is None
    })
    if not missing_required:
        return list(zip(records, deterministic, strict=True))

    candidate_schema: dict[str, str] = {}
    for rec in records:
        for k, val in rec.items():
            nk = _normalize_key(k)
            if (
                k not in CANONICAL_FIELDS
                and nk not in ALIAS_MAP
                and nk != "apires"
                and nk not in _PROTECTED_IDENTITY_KEYS
                and k not in candidate_schema
            ):
                candidate_schema[k] = _describe_value_type(val)

    if not candidate_schema:
        return list(zip(records, deterministic, strict=True))

    adaption_map = _infer_adaption_mapping(
        candidate_schema, missing_required, CANONICAL_FIELDS, http_post=requests.post
    )
    if not adaption_map:
        return list(zip(records, deterministic, strict=True))
    return [(rec, _normalize_record(rec, adaption_map)) for rec in records]


def adapt_traces_with_malformed(
    filename: str, payload: bytes | str
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[dict[str, Any]]]:
    """Return ((raw, normalized) pairs, malformed item summaries) for batch ingestion."""
    records, malformed = _parse_payload(filename, payload, allow_malformed_items=True)
    return _adapt_records(records), malformed


def adapt_traces_with_raw(
    filename: str, payload: bytes | str
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Return (sanitized_raw_record, normalized_record) pairs for ingestion."""
    records, _ = _parse_payload(filename, payload, allow_malformed_items=False)
    return _adapt_records(records)


def adapt_traces(filename: str, payload: bytes | str) -> list[dict[str, Any]]:
    """Validate, parse, and normalize untrusted JSON/CSV trace payloads into canonical dicts."""
    return [norm for _, norm in adapt_traces_with_raw(filename, payload)]
