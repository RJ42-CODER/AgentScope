"""Session-level assessment and structured findings exporter for AgentScope."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from engine.comparator import (
    _extract_cost_usd,
    _extract_latency_ms,
    _extract_tokens,
    _extract_version,
)


def _extract_session_id(record: dict[str, Any], norm: dict[str, Any], trace_id: str) -> str:
    """Resolve session_id from raw payload, metadata, customer_key, or trace_id fallback."""
    raw = record.get("raw_json") if isinstance(record.get("raw_json"), dict) else {}
    meta = norm.get("metadata") if isinstance(norm.get("metadata"), dict) else {}
    for candidate in (
        record.get("session_id"),
        raw.get("session_id"),
        norm.get("session_id"),
        meta.get("session_id"),
        record.get("customer_key"),
        trace_id,
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return trace_id


def _extract_case_id(record: dict[str, Any], norm: dict[str, Any]) -> str | None:
    """Return stripped case_id when present, otherwise None."""
    meta = norm.get("metadata") if isinstance(norm.get("metadata"), dict) else {}
    for candidate in (record.get("case_id"), norm.get("case_id"), meta.get("case_id")):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return None


def _build_evidence_refs(trace_id: str, norm: dict[str, Any], missing: list[str]) -> list[str]:
    """Collect audit references pointing to the trace, recorded tools, and missing fields."""
    refs: list[str] = [f"trace:{trace_id}"]
    calls = norm.get("tool_calls")
    if isinstance(calls, list):
        for idx, call in enumerate(calls):
            if not isinstance(call, dict):
                continue
            name = (
                call.get("name")
                or call.get("tool_name")
                or call.get("tool")
                or call.get("function")
                or call.get("action")
                or "unknown_tool"
            )
            refs.append(f"tool:{idx}:{name}")
    # Include missing field paths explicitly so reviewers know what could not be verified.
    refs.extend(f"field:{field}" for field in missing)
    return refs


def _categorize_message(text: str) -> tuple[str, str]:
    """Derive a structured (category, severity) pair from a finding message."""
    lc = text.lower()
    if lc.startswith("refund_policy:") or "refund" in lc:
        return "refund_policy", "CRITICAL"
    if lc.startswith("cancellation_policy:") or "cancellation" in lc:
        return "cancellation_policy", "CRITICAL"
    if lc.startswith("delivery_policy:") or "delivered" in lc:
        return "delivery_policy", "CRITICAL"
    if lc.startswith("role_drift:") or "restricted term" in lc:
        return "role_drift", "HIGH"
    if "tone" in lc or "dismissive" in lc:
        return "tone_mismatch", "MEDIUM"
    if any(word in lc for word in ("loop", "tokens", "latency")):
        return "efficiency", "MEDIUM"
    if any(word in lc for word in ("missing", "status", "prevent")):
        return "evidence_gap", "HIGH"
    return "assessment", "MEDIUM"


def _build_findings(
    session_id: str,
    agent_version: str,
    trace_id: str,
    norm: dict[str, Any],
    verdict: dict[str, Any],
    missing_fields: list[str],
) -> list[dict[str, Any]]:
    """Build structured findings from violations, assessment reasons, and evidence gaps."""
    overall = str(verdict.get("overall_status") or "UNKNOWN").upper()
    # Mark uncertainty explicitly when evidence is incomplete or overall verdict is UNKNOWN.
    uncertainty = "UNVERIFIED" if (missing_fields or overall == "UNKNOWN") else "VERIFIED"
    base_refs = _build_evidence_refs(trace_id, norm, missing_fields)

    findings: list[dict[str, Any]] = []
    seen_texts: set[str] = set()

    # Emit policy violations first so high-severity issues lead the findings list.
    violations = verdict.get("policy_violations")
    for item in violations if isinstance(violations, list) else []:
        text = str(item).strip()
        if not text:
            continue
        seen_texts.add(text)
        category, severity = _categorize_message(text)
        findings.append({
            "session_id": session_id,
            "agent_version": agent_version,
            "category": category,
            "severity": severity,
            "evidence_refs": list(base_refs),
            "explanation": text,
            "uncertainty": uncertainty,
        })

    # Add remaining non-duplicate reasons not already covered by a policy violation line.
    reasons = verdict.get("reasons")
    for item in reasons if isinstance(reasons, list) else []:
        text = str(item).strip()
        if not text or any(text in existing for existing in seen_texts):
            continue
        seen_texts.add(text)
        category, severity = _categorize_message(text)
        findings.append({
            "session_id": session_id,
            "agent_version": agent_version,
            "category": category,
            "severity": severity,
            "evidence_refs": list(base_refs),
            "explanation": text,
            "uncertainty": uncertainty,
        })

    # Surface missing telemetry explicitly as an evidence_gap finding when not yet listed.
    if missing_fields and not any(f["category"] == "evidence_gap" for f in findings):
        findings.append({
            "session_id": session_id,
            "agent_version": agent_version,
            "category": "evidence_gap",
            "severity": "HIGH",
            "evidence_refs": list(base_refs),
            "explanation": f"Missing telemetry field(s): {', '.join(missing_fields)}.",
            "uncertainty": "UNVERIFIED",
        })

    return findings


def _export_session(record: dict[str, Any]) -> dict[str, Any]:
    """Convert one stored or canonical trace record into an export session object."""
    norm = record.get("normalized_json")
    norm_dict = norm if isinstance(norm, dict) else record
    verdict = record.get("verdict_json")
    verdict_dict = verdict if isinstance(verdict, dict) else {}

    trace_id = str(record.get("trace_id") or norm_dict.get("trace_id") or "unknown")
    session_id = _extract_session_id(record, norm_dict, trace_id)
    agent_version = _extract_version(record)
    case_id = _extract_case_id(record, norm_dict)

    overall_raw = verdict_dict.get("overall_status")
    overall_verdict = (
        overall_raw.strip().upper()
        if isinstance(overall_raw, str) and overall_raw.strip()
        else "UNKNOWN"
    )
    raw_pillars = verdict_dict.get("verdicts")
    pillars = dict(raw_pillars) if isinstance(raw_pillars, dict) else {}

    gap = verdict_dict.get("evidence_gap")
    raw_missing = gap.get("missing_evidence") if isinstance(gap, dict) else None
    missing_fields = [str(m) for m in raw_missing if m] if isinstance(raw_missing, list) else []

    findings = _build_findings(
        session_id, agent_version, trace_id, norm_dict, verdict_dict, missing_fields
    )

    # Preserve None for unknown latency, tokens, and cost (never substitute 0).
    return {
        "session_id": session_id,
        "trace_id": trace_id,
        "agent_version": agent_version,
        "case_id": case_id,
        "overall_verdict": overall_verdict,
        "pillars": pillars,
        "findings": findings,
        "metrics": {
            "latency_ms": _extract_latency_ms(record),
            "tokens": _extract_tokens(record),
            "estimated_cost_usd": _extract_cost_usd(record),
        },
        "evidence_gaps": missing_fields,
    }


def build_assessment_export(traces: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a JSON-serializable export covering every stored trace session."""
    sessions = [_export_session(t) for t in traces if isinstance(t, dict)]
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "total_sessions": len(sessions),
        "sessions": sessions,
    }
