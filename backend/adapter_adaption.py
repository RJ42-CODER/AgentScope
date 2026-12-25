"""Optional Adaption Responses API schema-mapping helpers for backend.adapter."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import requests

from backend.config import get_settings

ADAPTION_RESPONSES_URL = "https://api.prod.adaptionlabs.ai/api/v1/responses"
ADAPTION_DEFAULT_MODEL = "qwen3.5-397b"
ADAPTION_TIMEOUT_SECONDS = 4.5
PROTECTED_IDENTITY_KEYS: frozenset[str] = frozenset({"customerid", "customeremail"})


def _normalize_key(key: str) -> str:
    """Normalize case, spaces, hyphens, and underscores for alias matching."""
    return re.sub(r"[\s_-]+", "", key.strip()).lower()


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
    canonical_fields: tuple[str, ...],
    http_post: Any = None,
) -> dict[str, str]:
    """Call Adaption Responses API with schema-only metadata to map unfamiliar keys."""
    keys = _get_adaption_keys()
    if not keys or not candidate_schema or not missing_required:
        return {}

    post_fn = http_post or requests.post
    model = os.getenv("ADAPTION_MODEL", ADAPTION_DEFAULT_MODEL).strip() or ADAPTION_DEFAULT_MODEL
    payload = {
        "model": model,
        "instructions": (
            "Map unfamiliar trace field names to allowed canonical AgentScope fields. "
            "Only use exact source keys and allowed canonical destinations."
        ),
        "input": json.dumps({
            "missing_required_fields": missing_required,
            "allowed_canonical_fields": list(canonical_fields),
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
            resp = post_fn(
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
                and _normalize_key(k) not in PROTECTED_IDENTITY_KEYS
                and v in canonical_fields
            )
        }
    return {}
