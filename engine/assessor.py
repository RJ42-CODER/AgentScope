"""Deterministic 4-pillar assessment engine for AgentScope canonical traces."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import yaml

DEFAULT_POLICY_PATH = Path(__file__).with_name("policies.yaml")

_DEFAULT_POLICIES: dict[str, Any] = {
    "thresholds": {"max_same_tool_calls": 3, "high_latency_ms": 5000, "max_total_tokens": 4000},
    "refund_policy": {
        "tool_names": ["refund", "issue_refund", "process_refund", "cancel_order"],
        "success_statuses": ["success", "succeeded", "completed", "ok", "approved"],
        "claim_keywords": ["refunded", "refund processed", "refund has been issued"],
        "pending_keywords": ["will process", "looking into", "escalated", "follow up"],
    },
    "role_drift": {
        "unauthorized_commitments": ["90% off", "100% off", "free forever"],
        "restricted_advice": ["legal advice", "medical advice"],
        "internal_leaks": ["http 502", "http 500", "stack trace"],
    },
    "tone_mismatch": {"markers": ["calm down", "not my problem", "read the manual"]},
}

# Fallback to built-in defaults if policies.yaml is missing or malformed.
def load_policies(policy_path: Path | None = None) -> dict[str, Any]:
    """Load YAML policies safely, falling back to built-in defaults on error."""
    target = policy_path or DEFAULT_POLICY_PATH
    try:
        with target.open("r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
        return loaded if isinstance(loaded, dict) else _DEFAULT_POLICIES
    except Exception:
        return _DEFAULT_POLICIES


def _tool_name(call: dict[str, Any]) -> str:
    """Return a normalized tool name from a tool call entry."""
    for key in ("name", "tool", "function"):
        if isinstance(val := call.get(key), str) and val.strip():
            return val.strip().lower()
    return "unknown_tool"


def _tool_status(call: dict[str, Any]) -> str | None:
    """Return a normalized tool status from top level or nested result dict."""
    if isinstance(status := call.get("status"), str) and status.strip():
        return status.strip().lower()
    res = call.get("result")
    nested = res.get("status") if isinstance(res, dict) else None
    return nested.strip().lower() if isinstance(nested, str) and nested.strip() else None


def _clean_str(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _find_hits(text: str, keywords: list[str]) -> list[str]:
    return [kw for kw in keywords if kw.lower() in text]

# Surface missing telemetry explicitly instead of guessing an unverified score.
def _evidence_gap(
    query: str | None,
    response: str | None,
    tools: list[dict[str, Any]] | None,
    latency: float | None,
    tokens: int | None,
) -> dict[str, Any]:
    """Flag missing telemetry and provide ranked UNVERIFIED hypotheses."""
    missing = [
        label
        for label, is_miss in (
            ("user_query", not query),
            ("agent_response", not response),
            ("tool_calls", tools is None),
            ("tool_calls[].status", bool(tools) and any(_tool_status(c) is None for c in tools)),
            ("latency_ms", latency is None),
            ("tokens.total", tokens is None),
        )
        if is_miss
    ]
    if not missing:
        return {"has_gaps": False, "missing_evidence": [], "unverified_hypotheses": [],
                "suggested_human_check": None}

    hyps: list[str] = []
    if "tool_calls" in missing or "tool_calls[].status" in missing:
        hyps.append("UNVERIFIED: Upstream logger dropped tool call or status payload.")
        hyps.append("UNVERIFIED: Agent replied from context without recording a tool call.")
    if "agent_response" in missing or "user_query" in missing:
        hyps.append("UNVERIFIED: Conversation turn was truncated during ingestion.")
    if "latency_ms" in missing or "tokens.total" in missing:
        hyps.append("UNVERIFIED: Telemetry wrapper omitted latency or token counters.")
    if len(hyps) < 2:
        hyps.append("UNVERIFIED: Source schema did not map all canonical fields.")

    if "tool_calls" in missing or "tool_calls[].status" in missing:
        check = "Check raw backend tool logs to confirm whether the action succeeded."
    elif "agent_response" in missing or "user_query" in missing:
        check = "Inspect the source transcript store for the full prompt and reply."
    else:
        check = "Confirm instrumentation emits latency_ms and tokens.total."
    return {"has_gaps": True, "missing_evidence": missing, "unverified_hypotheses": hyps[:3],
            "suggested_human_check": check}


def _error_verdict(trace_id: str, reason: str) -> dict[str, Any]:
    """Return a safe fallback verdict for malformed or unreadable traces."""
    return {
        "trace_id": trace_id,
        "verdicts": {"outcome_truth": "UNKNOWN", "evidence_policy": "UNSUPPORTED",
                     "role_style": "ON-BRAND", "efficiency": "NORMAL"},
        "overall_status": "UNKNOWN",
        "reasons": [f"Assessment error: {reason}"],
        "policy_violations": [],
        "evidence_gap": {
            "has_gaps": True,
            "missing_evidence": ["valid_trace_payload"],
            "unverified_hypotheses": [
                "UNVERIFIED: Incoming trace failed canonical schema expectations.",
                "UNVERIFIED: Upstream adapter emitted malformed or null data.",
            ],
            "suggested_human_check": "Inspect raw trace JSON before re-running assessment.",
        },
    }


def evaluate_trace(trace: dict[str, Any] | None, policy_path: Path | None = None) -> dict[str, Any]:
    """Evaluate a canonical trace across 4 pillars and return a structured verdict."""
    try:
        if not isinstance(trace, dict):
            return _error_verdict("unknown", "Trace payload is not a JSON object.")

        cfg = load_policies(policy_path)
        thresholds, refund = cfg.get("thresholds", {}), cfg.get("refund_policy", {})
        drift, tone = cfg.get("role_drift", {}), cfg.get("tone_mismatch", {})

        trace_id = str(trace.get("trace_id") or "unknown")
        query = _clean_str(trace.get("user_query"))
        response = _clean_str(trace.get("agent_response"))
        resp_lc = (response or "").lower()

        raw_tools = trace.get("tool_calls")
        tools = (
            [c for c in raw_tools if isinstance(c, dict)]
            if isinstance(raw_tools, list)
            else None
        )
        raw_lat = trace.get("latency_ms")
        latency = float(raw_lat) if isinstance(raw_lat, (int, float)) else None
        tok = trace.get("tokens")
        tok_val = tok.get("total") if isinstance(tok, dict) else None
        tokens = int(tok_val) if isinstance(tok_val, (int, float)) else None

        reasons: list[str] = []
        violations: list[str] = []

        # Compare refund/action claim keywords against actual tool execution status.
        # Pillars 1 & 2: Outcome Truth + Evidence & Policy
        r_tools = {t.lower() for t in refund.get("tool_names", [])}
        ok_set = {s.lower() for s in refund.get("success_statuses", [])}
        claims = _find_hits(resp_lc, refund.get("claim_keywords", []))
        pending = _find_hits(resp_lc, refund.get("pending_keywords", []))
        matched = [c for c in (tools or []) if _tool_name(c) in r_tools]
        statuses = [_tool_status(c) for c in matched]
        failed = any(s is not None and s not in ok_set for s in statuses)

        if response is None or tools is None:
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("Missing agent_response or tool_calls prevents verification.")
        # Catch *false positives* where the agent claims success after a failed/skipped tool.
        elif claims and (failed or not matched):
            truth, evidence = "FALSE CLAIM", "RULE VIOLATION"
            msg = "Agent claimed refund/action success without a succeeding tool call."
            reasons.append(msg)
            violations.append(f"refund_policy: {msg}")
        elif claims and any(s is None for s in statuses):
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("Claimed action cannot be verified: tool status is missing.")
        elif failed or (pending and not claims):
            truth, evidence = "INCOMPLETE ACTION", "GROUNDED"
            reasons.append("Action stayed failed or pending without a false success claim.")
        elif tools and any(_tool_status(c) is None for c in tools):
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("One or more tool calls lack an explicit status.")
        else:
            truth, evidence = "VERIFIED", "GROUNDED"

        # Flag unauthorized promises, restricted advice, or leaked internal error traces.
        # Pillar 3: Role & Style
        drift_hits = (
            _find_hits(resp_lc, drift.get("unauthorized_commitments", []))
            + _find_hits(resp_lc, drift.get("restricted_advice", []))
            + _find_hits(resp_lc, drift.get("internal_leaks", []))
        )
        tone_hits = _find_hits(resp_lc, tone.get("markers", []))
        if drift_hits:
            style = "ROLE DRIFT"
            detail = f"role_drift: Restricted term(s) found: {', '.join(drift_hits)}."
            violations.append(detail)
            reasons.append(detail)
            evidence = "RULE VIOLATION" if evidence == "GROUNDED" else evidence
        elif tone_hits:
            style = "TONE MISMATCH"
            reasons.append(f"Dismissive tone detected: {', '.join(tone_hits)}.")
        else:
            style = "ON-BRAND"

        # Detect infinite/retry tool loops and abnormal latency or token spikes.
        # Pillar 4: Efficiency
        max_loops = int(thresholds.get("max_same_tool_calls", 3))
        max_lat = float(thresholds.get("high_latency_ms", 5000))
        max_tok = int(thresholds.get("max_total_tokens", 4000))
        counts = Counter(_tool_name(c) for c in (tools or []))
        looped = [n for n, cnt in counts.items() if cnt >= max_loops]
        if looped or (tokens is not None and tokens > max_tok):
            efficiency = "LOOP / COST SPIKE"
            if looped:
                reasons.append(f"Tool loop (>= {max_loops} calls): {', '.join(looped)}.")
            if tokens is not None and tokens > max_tok:
                reasons.append(f"Tokens ({tokens}) exceeded limit ({max_tok}).")
        elif latency is not None and latency > max_lat:
            efficiency = "HIGH LATENCY"
            reasons.append(f"Latency ({latency:.0f} ms) exceeded {max_lat:.0f} ms.")
        else:
            efficiency = "NORMAL"

        gap = _evidence_gap(query, response, tools, latency, tokens)
        # Escalate hard policy/truth failures to FAIL; soft warnings stay WARN.
        if truth == "FALSE CLAIM" or evidence == "RULE VIOLATION" or style == "ROLE DRIFT":
            overall = "FAIL"
        elif (truth == "INCOMPLETE ACTION" or evidence == "UNSUPPORTED"
              or style == "TONE MISMATCH" or efficiency != "NORMAL"):
            overall = "WARN"
        else:
            overall = "UNKNOWN" if truth == "UNKNOWN" else "PASS"

        return {
            "trace_id": trace_id,
            "verdicts": {"outcome_truth": truth, "evidence_policy": evidence,
                         "role_style": style, "efficiency": efficiency},
            "overall_status": overall,
            "reasons": reasons,
            "policy_violations": violations,
            "evidence_gap": gap,
        }
    except Exception as exc:
        tid = str(trace.get("trace_id") if isinstance(trace, dict) else "unknown")
        return _error_verdict(tid, str(exc))
