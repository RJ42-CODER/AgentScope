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
from engine import validate_upload

MAX_BATCH_SIZE = 50
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
ADAPTION_RESPONSES_URL = "https://api.prod.adaptionlabs.ai/api/v1/responses"
ADAPTION_DEFAULT_MODEL = "qwen3.5-397b"
ADAPTION_TIMEOUT_SECONDS = 4.5

CANONICAL_FIELDS: tuple[str, ...] = (
    "trace_id",
    "user_query",
    "agent_response",
    "tool_calls",
    "latency_ms",
    "tokens",
    "metadata",
)
REQUIRED_CANONICAL_FIELDS: tuple[str, ...] = ("user_query", "agent_response")
_PROTECTED_IDENTITY_KEYS: frozenset[str] = frozenset({"customerid", "customeremail"})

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


def _describe_value_type(value: Any) -> str:
    """Return a basic JSON schema type label without exposing raw values."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "string"


def _get_adaption_keys() -> list[str]:
    """Load primary and optional backup Adaption API keys from environment."""
    get_settings()
    keys: list[str] = []
    for env_name in ("ADAPTION_API_KEY", "ADAPTION_API_KEY_BACKUP", "ADAPTION_API_KEY_BACKUP_2"):
        val = os.getenv(env_name, "").strip()
        if val and val not in keys:
            keys.append(val)
    return keys


def _extract_adaption_mapping(resp_json: dict[str, Any]) -> dict[str, Any] | None:
    """Extract proposed {source_key: canonical_field} mapping from Responses API output."""
    if not isinstance(resp_json, dict):
        return None
    for item in resp_json.get("output") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "function_call" and item.get("name") == "propose_field_mapping":
            args = item.get("arguments")
            parsed = json.loads(args) if isinstance(args, str) else args
            if isinstance(parsed, dict) and isinstance(parsed.get("mapping"), dict):
                return parsed["mapping"]
        for content in item.get("content") or []:
            if isinstance(content, dict) and isinstance(content.get("text"), str):
                parsed = json.loads(content["text"])
                if isinstance(parsed, dict):
                    mapping = parsed.get("mapping", parsed)
                    return mapping if isinstance(mapping, dict) else None
    if isinstance(resp_json.get("output_text"), str):
        parsed = json.loads(resp_json["output_text"])
        if isinstance(parsed, dict):
            mapping = parsed.get("mapping", parsed)
            return mapping if isinstance(mapping, dict) else None
    return None


def _infer_adaption_mapping(
    candidate_schema: dict[str, str],
    missing_required: list[str],
) -> dict[str, str]:
    """Stage 2 (optional): Call Adaption Responses API with schema-only metadata."""
    keys = _get_adaption_keys()
    if not keys or not candidate_schema or not missing_required:
        return {}

    model = os.getenv("ADAPTION_MODEL", ADAPTION_DEFAULT_MODEL).strip() or ADAPTION_DEFAULT_MODEL
    payload = {
        "model": model,
        "instructions": (
            "Map unfamiliar trace field names to allowed canonical AgentScope fields. "
            "Only use exact source keys and allowed canonical destinations."
        ),
        "input": json.dumps({
            "missing_required_fields": missing_required,
            "allowed_canonical_fields": list(CANONICAL_FIELDS),
            "candidate_source_fields": candidate_schema,
        }),
        "temperature": 0,
        "max_output_tokens": 256,
        "store": False,
        "tools": [{
            "type": "function",
            "name": "propose_field_mapping",
            "description": "Propose exact source-to-canonical field mappings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mapping": {
                        "type": "object",
                        "additionalProperties": {"type": "string"},
                    }
                },
                "required": ["mapping"],
            },
        }],
        "tool_choice": {"type": "function", "name": "propose_field_mapping"},
    }

    # Try primary key once; retry with at most one backup key only on 401/403 auth failure.
    for idx, api_key in enumerate(keys[:2]):
        try:
            resp = requests.post(
                ADAPTION_RESPONSES_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=ADAPTION_TIMEOUT_SECONDS,
            )
        except requests.RequestException:
            return {}

        if resp.status_code in {401, 403} and idx == 0 and len(keys) > 1:
            continue
        if resp.status_code != 200:
            return {}

        try:
            proposed = _extract_adaption_mapping(resp.json())
        except (json.JSONDecodeError, TypeError, ValueError):
            return {}
        if not isinstance(proposed, dict):
            return {}

        return {
            str(k): str(v)
            for k, v in proposed.items()
            if (
                isinstance(k, str)
                and isinstance(v, str)
                and k in candidate_schema
                and _normalize_key(k) not in _PROTECTED_IDENTITY_KEYS
                and v in CANONICAL_FIELDS
            )
        }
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
    # Run deterministic normalization first; only invoke Adaption if required fields remain None.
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

    adaption_map = _infer_adaption_mapping(candidate_schema, missing_required)
    if not adaption_map:
        return list(zip(records, deterministic, strict=True))
    return [(rec, _normalize_record(rec, adaption_map)) for rec in records]


def adapt_traces(filename: str, payload: bytes | str) -> list[dict[str, Any]]:
    """Validate, parse, and normalize untrusted JSON/CSV trace payloads into canonical dicts."""
    return [norm for _, norm in adapt_traces_with_raw(filename, payload)]
