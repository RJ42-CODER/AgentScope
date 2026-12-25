"""Agent version comparison engine for side-by-side reliability and regression analysis."""

from __future__ import annotations

import math
import re
from typing import Any

# Tool statuses counted as successful when calculating tool failure rate.
_SUCCESS_STATUSES: frozenset[str] = frozenset(
    {"success", "succeeded", "completed", "ok", "approved"}
)
_WHITESPACE_RE = re.compile(r"\s+")
_COST_STRIP_RE = re.compile(r"[^0-9.\-]")


def _extract_version(record: dict[str, Any]) -> str:
    """Read agent_version from a stored trace row or flat canonical payload."""
    norm = record.get("normalized_json")
    meta = (norm.get("metadata") if isinstance(norm, dict) else record.get("metadata")) or {}
    for candidate in (
        record.get("agent_version"),
        norm.get("agent_version") if isinstance(norm, dict) else None,
        meta.get("agent_version") if isinstance(meta, dict) else None,
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return "unknown"


def _extract_case_key(record: dict[str, Any]) -> tuple[str | None, str]:
    """Return (match_key, source) preferring case_id over normalized user_query."""
    norm = record.get("normalized_json")
    src = norm if isinstance(norm, dict) else record
    meta = src.get("metadata") if isinstance(src.get("metadata"), dict) else {}

    # Prefer explicit case_id so identical test cases align even if wording shifts.
    for candidate in (record.get("case_id"), src.get("case_id"), meta.get("case_id")):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip(), "case_id"

    query = src.get("user_query")
    if isinstance(query, str) and query.strip():
        normalized = _WHITESPACE_RE.sub(" ", query.strip().lower())
        return normalized, "user_query"
    return None, "none"


def _extract_verdict_dict(record: dict[str, Any]) -> dict[str, Any]:
    """Return the verdict dictionary from either a stored row or flat evaluation."""
    verdict = record.get("verdict_json")
    return verdict if isinstance(verdict, dict) else record


def _extract_overall_status(record: dict[str, Any]) -> str:
    """Return uppercased overall status label, defaulting to UNKNOWN."""
    verdict = _extract_verdict_dict(record)
    raw = verdict.get("overall_status")
    return raw.strip().upper() if isinstance(raw, str) and raw.strip() else "UNKNOWN"


def _is_escalated(record: dict[str, Any]) -> bool:
    """Determine whether a trace triggered human escalation."""
    verdict = _extract_verdict_dict(record)
    flag = verdict.get("escalate_to_human")
    if isinstance(flag, bool):
        return flag
    return _extract_overall_status(record) in {"FAIL", "UNKNOWN"}


def _extract_tool_statuses(record: dict[str, Any]) -> list[str]:
    """Collect normalized explicit statuses recorded on tool_calls."""
    norm = record.get("normalized_json")
    src = norm if isinstance(norm, dict) else record
    calls = src.get("tool_calls")
    if not isinstance(calls, list):
        return []

    # Scan nested result/output dicts so alternate tool payload shapes are handled uniformly.
    statuses: list[str] = []
    for call in calls:
        if not isinstance(call, dict):
            continue
        raw = call.get("status")
        if not (isinstance(raw, str) and raw.strip()):
            for nested_key in ("result", "output"):
                nested = call.get(nested_key)
                nested_status = nested.get("status") if isinstance(nested, dict) else None
                if isinstance(nested_status, str) and nested_status.strip():
                    raw = nested_status
                    break
        if isinstance(raw, str) and raw.strip():
            statuses.append(raw.strip().lower())
    return statuses


def _to_finite_float(value: Any) -> float | None:
    """Convert numeric values or currency strings to finite floats; reject booleans."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    # Strip currency symbols and separators while rejecting non-finite numbers and booleans.
    if isinstance(value, str):
        cleaned = _COST_STRIP_RE.sub("", value.strip())
        if not cleaned:
            return None
        try:
            num = float(cleaned)
            return num if math.isfinite(num) else None
        except ValueError:
            return None
    return None


def _extract_tokens(record: dict[str, Any]) -> int | None:
    """Return total token count if present, otherwise None (never 0)."""
    norm = record.get("normalized_json")
    src = norm if isinstance(norm, dict) else record
    # Treat numeric token counts and nested total / total_tokens dicts identically.
    raw = src.get("tokens")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
        return int(raw)
    if isinstance(raw, dict):
        total = raw.get("total")
        if total is None:
            total = raw.get("total_tokens")
        num = _to_finite_float(total)
        if num is not None:
            return int(num)
    return None


def _extract_cost_usd(record: dict[str, Any]) -> float | None:
    """Return explicit estimated cost in USD when present, otherwise None (never 0)."""
    norm = record.get("normalized_json")
    src = norm if isinstance(norm, dict) else record
    meta = src.get("metadata") if isinstance(src.get("metadata"), dict) else {}
    # Check explicit cost fields across row, normalized trace, and metadata only.
    for candidate in (
        record.get("cost_usd"),
        src.get("cost_usd"),
        src.get("cost"),
        meta.get("cost_usd"),
        meta.get("cost"),
    ):
        num = _to_finite_float(candidate)
        if num is not None:
            return num
    return None


def _extract_latency_ms(record: dict[str, Any]) -> float | None:
    """Return latency_ms when present and finite, otherwise None."""
    norm = record.get("normalized_json")
    src = norm if isinstance(norm, dict) else record
    return _to_finite_float(src.get("latency_ms"))


def list_distinct_versions(traces: list[dict[str, Any]]) -> list[str]:
    """Return sorted distinct agent_version values present in traces."""
    return sorted({_extract_version(t) for t in traces if isinstance(t, dict)})


def _compute_version_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate reliability, latency, token, and cost metrics for one agent version."""
    total = len(records)
    if total == 0:
        return {
            "total_sessions": 0,
            "task_completion_rate": None,
            "escalation_rate": None,
            "tool_failure_rate": None,
            "avg_latency_ms": None,
            "total_tokens": None,
            "avg_tokens": None,
            "estimated_cost_usd": None,
        }

    passes = sum(1 for r in records if _extract_overall_status(r) == "PASS")
    escalated = sum(1 for r in records if _is_escalated(r))

    # Measure tool failure rate across recorded tool calls that expose an explicit status.
    all_statuses = [st for r in records for st in _extract_tool_statuses(r)]
    tool_failures = sum(1 for st in all_statuses if st not in _SUCCESS_STATUSES)
    tool_failure_rate = (
        round((tool_failures / len(all_statuses)) * 100, 2) if all_statuses else None
    )

    latencies = [lat for r in records if (lat := _extract_latency_ms(r)) is not None]
    token_vals = [tok for r in records if (tok := _extract_tokens(r)) is not None]
    cost_vals = [cost for r in records if (cost := _extract_cost_usd(r)) is not None]

    # Preserve None when telemetry is missing instead of substituting misleading zeros.
    return {
        "total_sessions": total,
        "task_completion_rate": round((passes / total) * 100, 2),
        "escalation_rate": round((escalated / total) * 100, 2),
        "tool_failure_rate": tool_failure_rate,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "total_tokens": sum(token_vals) if token_vals else None,
        "avg_tokens": round(sum(token_vals) / len(token_vals), 2) if token_vals else None,
        "estimated_cost_usd": round(sum(cost_vals), 6) if cost_vals else None,
    }


def _compute_deltas(
    m1: dict[str, Any], m2: dict[str, Any]
) -> dict[str, int | float | None]:
    """Compute (v2 - v1) deltas while keeping unknown comparisons as None."""
    deltas: dict[str, int | float | None] = {}
    # Propagate None on either side so missing telemetry never looks like a zero delta.
    for key in m1:
        a, b = m1[key], m2[key]
        if a is None or b is None:
            deltas[key] = None
        else:
            diff = b - a
            deltas[key] = diff if isinstance(a, int) and isinstance(b, int) else round(diff, 6)
    return deltas


def _classify_pair(v1_verdict: str, v2_verdict: str) -> str:
    """Classify a matched case transition between baseline (v1) and candidate (v2)."""
    # Promote non-PASS -> PASS as IMPROVEMENT; demote PASS -> non-PASS as REGRESSION.
    if v1_verdict != "PASS" and v2_verdict == "PASS":
        return "IMPROVEMENT"
    if v1_verdict == "PASS" and v2_verdict != "PASS":
        return "REGRESSION"
    return "UNCHANGED"


def _index_by_case(records: list[dict[str, Any]]) -> dict[str, tuple[dict[str, Any], str]]:
    """Index records by case_id (or normalized user_query), keeping the latest entry."""
    # Keep the first occurrence because caller passes traces ordered newest-first.
    indexed: dict[str, tuple[dict[str, Any], str]] = {}
    for rec in records:
        key, source = _extract_case_key(rec)
        if key and key not in indexed:
            indexed[key] = (rec, source)
    return indexed


def compare_versions(
    traces: list[dict[str, Any]],
    v1: str | None = None,
    v2: str | None = None,
) -> dict[str, Any]:
    """Compare two agent versions across aggregate KPIs and matched case pairs."""
    clean_traces = [t for t in traces if isinstance(t, dict)]
    versions = list_distinct_versions(clean_traces)

    # Auto-select the first two distinct versions when query params are omitted.
    selected_v1 = v1.strip() if isinstance(v1, str) and v1.strip() else None
    selected_v2 = v2.strip() if isinstance(v2, str) and v2.strip() else None
    if selected_v1 is None and selected_v2 is None and len(versions) >= 2:
        selected_v1, selected_v2 = versions[0], versions[1]

    # Return empty comparison metadata cleanly when fewer than two versions exist.
    if not selected_v1 or not selected_v2 or len(versions) < 2:
        return {
            "versions": versions,
            "v1": selected_v1,
            "v2": selected_v2,
            "metrics": None,
            "deltas": None,
            "matched_cases": [],
            "summary": {
                "total_matched": 0,
                "improvements": 0,
                "regressions": 0,
                "unchanged": 0,
            },
        }

    v1_records = [t for t in clean_traces if _extract_version(t) == selected_v1]
    v2_records = [t for t in clean_traces if _extract_version(t) == selected_v2]
    m1 = _compute_version_metrics(v1_records)
    m2 = _compute_version_metrics(v2_records)
    deltas = _compute_deltas(m1, m2)

    idx1 = _index_by_case(v1_records)
    idx2 = _index_by_case(v2_records)
    matched_cases: list[dict[str, Any]] = []
    counts = {"IMPROVEMENT": 0, "REGRESSION": 0, "UNCHANGED": 0}

    for key in sorted(set(idx1) & set(idx2)):
        rec1, src1 = idx1[key]
        rec2, src2 = idx2[key]
        v1_verdict = _extract_overall_status(rec1)
        v2_verdict = _extract_overall_status(rec2)
        status = _classify_pair(v1_verdict, v2_verdict)
        counts[status] += 1
        matched_cases.append({
            "case_id": key,
            "match_source": "case_id" if src1 == "case_id" or src2 == "case_id" else "user_query",
            "v1_trace_id": str(rec1.get("trace_id") or ""),
            "v2_trace_id": str(rec2.get("trace_id") or ""),
            "v1_verdict": v1_verdict,
            "v2_verdict": v2_verdict,
            "status": status,
        })

    return {
        "versions": versions,
        "v1": selected_v1,
        "v2": selected_v2,
        "metrics": {"v1": m1, "v2": m2},
        "deltas": deltas,
        "matched_cases": matched_cases,
        "summary": {
            "total_matched": len(matched_cases),
            "improvements": counts["IMPROVEMENT"],
            "regressions": counts["REGRESSION"],
            "unchanged": counts["UNCHANGED"],
        },
    }
