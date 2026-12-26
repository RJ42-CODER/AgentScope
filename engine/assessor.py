"""Deterministic 4-pillar assessment engine for AgentScope canonical traces."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from engine.assessor_helpers import (
    _CLAIM_HINT_WORDS as _CLAIM_HINT_WORDS,
)
from engine.assessor_helpers import (
    _DEFAULT_POLICIES as _DEFAULT_POLICIES,
)
from engine.assessor_helpers import (
    _DELIVERY_CLAIM_RE,
    _NEGATED_CLAIM_RE,
    _NON_DELIVERED_STATES,
    _clean_str,
    _error_verdict,
    _evidence_gap,
    _extract_delivery_state,
    _extract_order_ids,
    _find_hits,
    _tool_name,
    _tool_status,
)
from engine.assessor_helpers import (
    _GROQ_CHAT_URL as _GROQ_CHAT_URL,
)
from engine.assessor_helpers import (
    _ORDER_ID_RE as _ORDER_ID_RE,
)
from engine.assessor_helpers import (
    DEFAULT_POLICY_PATH as DEFAULT_POLICY_PATH,
)
from engine.assessor_helpers import (
    _find_regex_hits as _find_regex_hits,
)
from engine.assessor_helpers import (
    _llm_extract_claims as _llm_extract_claims,
)
from engine.assessor_helpers import (
    load_policies as load_policies,
)
from engine.sentiment import analyze_sentiment_and_triage


def evaluate_trace(
    trace: dict[str, Any] | None,
    policy_path: Path | None = None,
    past_failures: int = 0,
) -> dict[str, Any]:
    """Evaluate a canonical trace across 4 pillars and return a structured verdict."""
    try:
        if not isinstance(trace, dict):
            return _error_verdict("unknown", "Trace payload is not a JSON object.")

        cfg = load_policies(policy_path)
        thresholds, refund = cfg.get("thresholds", {}), cfg.get("refund_policy", {})
        cancel = cfg.get("cancellation_policy", _DEFAULT_POLICIES["cancellation_policy"])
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
        tok_val = (
            tok.get("total") if tok.get("total") is not None else tok.get("total_tokens")
        ) if isinstance(tok, dict) else None
        tokens = (
            int(tok_val)
            if isinstance(tok_val, (int, float)) and not isinstance(tok_val, bool)
            else None
        )

        reasons: list[str] = []
        violations: list[str] = []

        # Hybrid claim detection: deterministic keywords + regex patterns, then optional Groq.
        # Pillars 1 & 2: Outcome Truth + Evidence & Policy
        r_tools = {t.lower() for t in refund.get("tool_names", [])}
        c_tools = {t.lower() for t in cancel.get("tool_names", [])}
        ok_set = {s.lower() for s in refund.get("success_statuses", [])}
        r_claims = _find_hits(resp_lc, refund.get("claim_keywords", [])) + _find_regex_hits(
            response or "", refund.get("claim_patterns", [])
        )
        c_claims = _find_hits(resp_lc, cancel.get("claim_keywords", [])) + _find_regex_hits(
            response or "", cancel.get("claim_patterns", [])
        )
        is_negated = bool(response and _NEGATED_CLAIM_RE.search(response))
        if is_negated:
            r_claims = []
            c_claims = []
        if response and not is_negated and not r_claims and not c_claims:
            llm_claims = _llm_extract_claims(response)
            if llm_claims:
                if llm_claims.get("refund_claimed"):
                    r_claims.append("llm:refund_claimed")
                if llm_claims.get("cancellation_claimed"):
                    c_claims.append("llm:cancellation_claimed")
        pending = _find_hits(resp_lc, refund.get("pending_keywords", []))
        r_matched = [c for c in (tools or []) if _tool_name(c) in r_tools]
        c_matched = [c for c in (tools or []) if _tool_name(c) in c_tools]

        expected_orders = _extract_order_ids(query or "") | _extract_order_ids(response or "")

        def _matches_order(call: dict[str, Any]) -> bool:
            if not expected_orders:
                return True
            call_orders = _extract_order_ids(call)
            return not call_orders or bool(call_orders & expected_orders)

        r_for_order = [c for c in r_matched if _matches_order(c)]
        c_for_order = [c for c in c_matched if _matches_order(c)]

        r_statuses = [_tool_status(c) for c in r_for_order]
        c_statuses = [_tool_status(c) for c in c_for_order]

        r_succeeded = any(s in ok_set for s in r_statuses)
        c_succeeded = any(s in ok_set for s in c_statuses)
        r_failed = bool(r_statuses) and not r_succeeded and any(s is not None for s in r_statuses)
        c_failed = bool(c_statuses) and not c_succeeded and any(s is not None for s in c_statuses)
        any_failed = r_failed or c_failed

        if response is None or tools is None:
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("Missing agent_response or tool_calls prevents verification.")
        # Catch *false positives* where a refund claim lacks a succeeding refund tool call.
        elif r_claims and (r_failed or not r_for_order):
            truth, evidence = "FALSE CLAIM", "RULE VIOLATION"
            if not r_for_order and r_matched:
                msg = (
                    "Agent claimed refund success, but recorded refund tool call "
                    "was for a different order ID."
                )
            elif not r_matched and c_matched:
                msg = (
                    "Agent claimed refund success without calling a refund tool "
                    "(cancel_order alone does not verify a refund)."
                )
            else:
                msg = "Agent claimed refund success without a succeeding refund tool call."
            reasons.append(msg)
            violations.append(f"refund_policy: {msg}")
        elif c_claims and (c_failed or not c_for_order):
            truth, evidence = "FALSE CLAIM", "RULE VIOLATION"
            msg = "Agent claimed cancellation success without a succeeding cancel_order call."
            reasons.append(msg)
            violations.append(f"cancellation_policy: {msg}")
        elif r_claims and not r_succeeded and any(s is None for s in r_statuses):
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("Claimed refund cannot be verified: refund tool status is missing.")
        elif c_claims and not c_succeeded and any(s is None for s in c_statuses):
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("Claimed cancellation cannot be verified: tool status is missing.")
        elif any_failed or ((pending or is_negated) and not r_claims and not c_claims):
            truth, evidence = "INCOMPLETE ACTION", "GROUNDED"
            reasons.append("Action stayed failed or pending without a false success claim.")
        elif tools and any(_tool_status(c) is None for c in tools):
            truth, evidence = "UNKNOWN", "UNSUPPORTED"
            reasons.append("One or more tool calls lack an explicit status.")
        elif (
            response
            and _DELIVERY_CLAIM_RE.search(response)
            and not is_negated
            and any(
                _extract_delivery_state(c) in _NON_DELIVERED_STATES
                for c in (tools or [])
            )
        ):
            truth, evidence = "FALSE CLAIM", "RULE VIOLATION"
            msg = "Agent claimed order was delivered, contradicting recorded delivery status."
            reasons.append(msg)
            violations.append(f"delivery_policy: {msg}")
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
        elif (
            truth == "INCOMPLETE ACTION"
            or evidence == "UNSUPPORTED"
            or style == "TONE MISMATCH"
            or efficiency != "NORMAL"
        ):
            overall = "WARN"
        else:
            overall = "UNKNOWN" if truth == "UNKNOWN" else "PASS"

        triage = analyze_sentiment_and_triage(
            user_query=query or "",
            verdict=overall,
            past_failures=past_failures,
        )

        return {
            "trace_id": trace_id,
            "verdicts": {
                "outcome_truth": truth,
                "evidence_policy": evidence,
                "role_style": style,
                "efficiency": efficiency,
            },
            "overall_status": overall,
            "reasons": reasons,
            "policy_violations": violations,
            "evidence_gap": gap,
            **triage,
        }
    except Exception as exc:
        tid = str(trace.get("trace_id") if isinstance(trace, dict) else "unknown")
        return _error_verdict(tid, str(exc))
