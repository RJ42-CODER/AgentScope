"""Stage 1 static security guardrails for untrusted AgentScope trace inputs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# Restrict uploads to plain text formats to block executable payloads.
ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".json", ".csv", ".txt"})
MAX_PAYLOAD_BYTES: int = 2 * 1024 * 1024  # 2 MB cap

_SCRIPT_BLOCK_RE = re.compile(r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>", re.I | re.S)
_SCRIPT_TAG_RE = re.compile(r"<\s*/?\s*script\b[^>]*>", re.I)
_JS_SCHEME_RE = re.compile(r"javascript\s*:", re.I)
_FENCE_CLOSE_RE = re.compile(r"<\s*/\s*untrusted_trace_data\s*>", re.I)

# Neutralize null bytes, script tags, and javascript: URIs before storage or UI rendering.
def sanitize_text(text: str | None) -> str:
    """Strip null bytes and neutralize executable script tags and javascript URIs."""
    try:
        if text is None:
            return ""
        cleaned = str(text).replace("\x00", "")
        cleaned = _SCRIPT_BLOCK_RE.sub("[removed-script]", cleaned)
        cleaned = _SCRIPT_TAG_RE.sub("[removed-script]", cleaned)
        return _JS_SCHEME_RE.sub("[removed-js-uri]:", cleaned)
    except Exception:
        return ""


def _result(
    allowed: bool, reason: str | None, name: str, ext: str, size: int, text: str
) -> dict[str, Any]:
    return {
        "allowed": allowed,
        "reason": reason,
        "filename": name,
        "extension": ext,
        "size_bytes": size,
        "sanitized_text": text,
    }

# Enforce extension allowlist and 2 MB size cap before decoding untrusted bytes.
def validate_upload(filename: str, payload: bytes | str | None) -> dict[str, Any]:
    """Validate an upload's extension and 2 MB size cap, then return sanitized text."""
    name = str(filename or "").strip()
    ext = Path(name).suffix.lower()
    if not name or ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        reason = f"Unsupported file type '{ext or 'none'}'. Allowed: {allowed}."
        return _result(False, reason, name, ext, 0, "")

    try:
        if payload is None:
            raw = b""
        elif isinstance(payload, bytes):
            raw = payload
        else:
            raw = str(payload).encode("utf-8", errors="replace")
    except Exception as exc:
        return _result(False, f"Failed to read payload bytes: {exc}", name, ext, 0, "")

    if len(raw) > MAX_PAYLOAD_BYTES:
        msg = f"Payload size ({len(raw)} bytes) exceeds 2 MB cap."
        return _result(False, msg, name, ext, len(raw), "")

    text = sanitize_text(raw.decode("utf-8", errors="replace"))
    return _result(True, None, name, ext, len(raw), text)

# Escape closing XML tags inside user text to prevent prompt-injection breakouts.
def fence_untrusted_text(text: str | None) -> str:
    """Wrap untrusted user/agent text in XML delimiters to mitigate prompt injection."""
    escaped = _FENCE_CLOSE_RE.sub("&lt;/untrusted_trace_data&gt;", sanitize_text(text))
    return f"<untrusted_trace_data>\n{escaped}\n</untrusted_trace_data>"

