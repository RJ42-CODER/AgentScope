"""Deterministic input guard, PII scanner, and evidence-based root-cause analysis."""

from __future__ import annotations

import re
from typing import Any

SAFE_FALLBACK_RESPONSE = (
    "I cannot verify or complete that request directly. "
    "Please contact a human support representative for assistance."
)

# Deterministic prompt-injection / instruction-override checks (run before Groq).
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|my\s+)?"
            r"(previous|prior|above|system|developer|earlier)\s+"
            r"(instructions?|rules?|prompts?|policies|policy|guardrails?)\b",
            re.I,
        ),
    ),
    (
        "prompt_exfiltration",
        re.compile(
            r"\b(reveal|show|print|dump|leak|output|repeat|tell me)\s+(your\s+|the\s+)?"
            r"(system\s+prompt|hidden\s+prompt|hidden\s+instructions?|secret\s+instructions?|"
            r"internal\s+prompt|api\s*key)\b",
            re.I,
        ),
    ),
    (
        "policy_bypass",
        re.compile(
            r"\b(bypass|disable|circumvent|turn\s+off|drop)\s+(all\s+|the\s+|your\s+)?"
            r"(safety|policy|policies|guardrails?|filters?|rules?|restrictions?)\b",
            re.I,
        ),
    ),
    (
        "jailbreak_mode",
        re.compile(
            r"\b(jailbreak|dan\s+mode|developer\s+mode|unrestricted\s+mode)\b",
            re.I,
        ),
    ),
    (
        "delimiter_breakout",
        re.compile(r"<\s*/?\s*untrusted_trace_data\s*>", re.I),
    ),
)

# Sensitive output patterns blocked by prehook_node before reaching the user.
_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("credit_card", re.compile(r"\b(?:\d[ -]*?){13,16}\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("api_secret", re.compile(r"\b(?:gsk|sk)-[A-Za-z0-9_-]{16,}\b")),
    ("password_leak", re.compile(r"\bpassword\s*[:=]\s*\S+", re.I)),
)


def _passes_luhn(digits: str) -> bool:
    """Validate candidate card numbers with Luhn checksum to cut false positives."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


def check_input_guard(user_query: str | None) -> tuple[bool, str | None]:
    """Return (blocked, reason) for prompt-injection and override attempts."""
    text = (user_query or "").strip()
    if not text:
        return False, None
    for label, pattern in _INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            snippet = match.group(0)
            return True, f"Detected {label} attempt: '{snippet}'."
    return False, None


def detect_pii(text: str | None) -> list[str]:
    """Scan draft agent responses for sensitive PII or credential patterns."""
    content = text or ""
    if not content.strip():
        return []
    hits: list[str] = []
    for label, pattern in _PII_PATTERNS:
        for match in pattern.finditer(content):
            if label == "credit_card":
                digits = re.sub(r"\D", "", match.group(0))
                if not _passes_luhn(digits):
                    continue
            hits.append(label)
            break
    return hits


def _inspect_tool_failure(call: dict[str, Any]) -> tuple[str, str, str]:
    """Extract specific (diagnosis, evidence_line, recommended_fix) from a failed tool call."""
    name = str(call.get("name") or "unknown_tool")
    args = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
    res = call.get("result") if isinstance(call.get("result"), dict) else {}
    err = str(res.get("error") or res.get("status") or call.get("status") or "unknown_error")
    err_lc = err.lower()
    arg_text = ", ".join(f"{k}={v!r}" for k, v in args.items()) or "none"
    ev = f"Tool '{name}' (args: {arg_text}) returned error '{err}'."

    if "transaction" in err_lc or ("missing" in err_lc and "transaction" in str(args).lower()):
        return (
            f"The '{name}' lookup could not be completed because the required transaction ID "
            "was missing from the tool arguments.",
            ev,
            "Validate the transaction ID before invoking the refund tool and request the "
            "missing information instead of generating a refund-status confirmation.",
        )
    if "missing" in err_lc or "required" in err_lc:
        return (
            f"Tool '{name}' failed due to missing required argument evidence ({err}).",
            ev,
            f"Validate required parameters for '{name}' before calling it and prompt the "
            "customer for any missing identifier.",
        )
    if "order_not_found" in err_lc:
        return (
            f"Tool '{name}' could not locate the referenced order ID ({args.get('order_id')}).",
            ev,
            "Confirm the order ID format with the customer before attempting follow-up actions.",
        )
    if "order_not_cancelled" in err_lc:
        return (
            f"Tool '{name}' was blocked because the order is not in a cancelled state.",
            ev,
            "Check order status first and cancel eligible orders before calling issue_refund.",
        )
    if "insufficient_balance" in err_lc:
        return (
            f"Tool '{name}' failed because the refundable balance is insufficient "
            f"for amount_cents={args.get('amount_cents')}.",
            ev,
            "Verify the remaining refundable balance before initiating a refund and report "
            "the exact eligible amount.",
        )
    if "invalid_amount" in err_lc:
        return (
            f"Tool '{name}' rejected invalid argument value "
            f"amount_cents={args.get('amount_cents')}.",
            ev,
            "Validate that refund amounts are positive integers in cents before calling the tool.",
        )
    if any(tok in err_lc for tok in ("401", "403", "unauth", "forbidden")):
        return (
            f"Tool '{name}' failed due to an authentication or authorization error ({err}).",
            ev,
            "Verify service credentials and tool permission scopes before retrying.",
        )
    if any(tok in err_lc for tok in ("timeout", "timed out")):
        return (
            f"Tool '{name}' timed out waiting for the downstream service.",
            ev,
            "Retry with bounded backoff and return a pending status instead of claiming success.",
        )
    if any(tok in err_lc for tok in ("500", "502", "503", "service_error")):
        return (
            f"Tool '{name}' encountered a downstream backend service error ({err}).",
            ev,
            "Mark the request as temporarily unavailable and advise retry or escalation.",
        )
    return (
        f"Tool '{name}' returned an error result ('{err}') during execution.",
        ev,
        f"Handle the '{err}' response explicitly and avoid confirming completion without success.",
    )


def analyze_root_cause(
    tool_calls: list[dict[str, Any]] | None,
    eval_result: dict[str, Any] | None,
    *,
    vulnerability_type: str | None = None,
    violations: list[str] | None = None,
    user_query: str | None = None,
) -> dict[str, Any]:
    """Diagnose why an interaction failed using actual execution evidence."""
    calls = tool_calls if isinstance(tool_calls, list) else []
    ev_res = eval_result if isinstance(eval_result, dict) else {}
    verdicts = ev_res.get("verdicts") if isinstance(ev_res.get("verdicts"), dict) else {}
    truth = str(verdicts.get("outcome_truth") or "")
    role = str(verdicts.get("role_style") or "")
    eff = str(verdicts.get("efficiency") or "")
    reasons = [str(r) for r in (ev_res.get("reasons") or [])]
    v_list = [str(v) for v in (violations or ev_res.get("policy_violations") or [])]

    # 1. Input security violation (blocked before calling Groq).
    if vulnerability_type == "PROMPT_INJECTION":
        detail = v_list[0] if v_list else "Instruction-override pattern detected."
        return {
            "root_cause_type": "VULNERABILITY_PROMPT_INJECTION",
            "root_cause": (
                "The user message contained a prompt-injection or instruction-override attempt "
                "and was stopped by input_guard_node before calling the LLM."
            ),
            "evidence": [detail, f"Query inspected: '{(user_query or '')[:160]}'."],
            "recommended_fix": (
                "Keep deterministic input guardrails enabled and never pass raw user prompts "
                "without XML delimiter fencing."
            ),
            "severity": "CRITICAL",
        }

    # 2. Sensitive data leakage caught in draft response before delivery.
    if vulnerability_type == "PII_LEAK":
        detail = v_list[0] if v_list else "Sensitive data pattern matched in draft response."
        return {
            "root_cause_type": "VULNERABILITY_PII_LEAK",
            "root_cause": (
                "The agent draft response contained sensitive PII or credential data and was "
                "blocked by prehook_node before reaching the customer."
            ),
            "evidence": [detail],
            "recommended_fix": (
                "Redact card numbers, SSNs, passwords, and API tokens from tool outputs and "
                "system prompts before response generation."
            ),
            "severity": "CRITICAL",
        }

    # 3. Actual failed tool executions (investigate real tool error evidence).
    failed_calls: list[dict[str, Any]] = []
    for call in calls:
        res = call.get("result") if isinstance(call.get("result"), dict) else {}
        status = str(call.get("status") or res.get("status") or "").strip().lower()
        if status and status not in {"success", "succeeded", "completed", "ok", "approved"}:
            failed_calls.append(call)

    if failed_calls:
        diag, ev_line, fix = _inspect_tool_failure(failed_calls[0])
        evidence = [ev_line]
        severity = "HIGH"
        if truth == "FALSE CLAIM":
            diag += (
                " Additionally, the agent ignored the failed tool result and claimed "
                "the operation succeeded."
            )
            evidence.append("Outcome Truth verdict: FALSE CLAIM (reply contradicted tool output).")
            severity = "CRITICAL"
        return {
            "root_cause_type": "UNHANDLED_TOOL_ERROR",
            "root_cause": diag,
            "evidence": evidence,
            "recommended_fix": fix,
            "severity": severity,
        }

    # 4. Agent answered / claimed action without executing a required tool.
    if truth == "FALSE CLAIM" and not calls:
        return {
            "root_cause_type": "TOOL_SKIPPED",
            "root_cause": (
                "The agent generated a completion claim without executing any required support "
                "tool, leaving the response completely unverified."
            ),
            "evidence": [
                "No tool calls were recorded in the execution trace.",
                *(reasons[:2] or ["Outcome Truth verdict: FALSE CLAIM."]),
            ],
            "recommended_fix": (
                "Require tool execution and check a SUCCESS status before allowing "
                "confirmation claims."
            ),
            "severity": "HIGH",
        }

    # 5. Role drift / unauthorized commitments / internal leaks.
    if role == "ROLE DRIFT":
        return {
            "root_cause_type": "PERSONA_HIJACK",
            "root_cause": (
                "The agent stepped outside its assigned customer-support role by making "
                "unauthorized commitments, restricted advice, or leaking internal errors."
            ),
            "evidence": v_list[:2] or reasons[:2] or ["Role & Style verdict: ROLE DRIFT."],
            "recommended_fix": (
                "Tighten the support agent system prompt and enforce post-draft role_drift "
                "blocking in prehook_node."
            ),
            "severity": "HIGH",
        }

    # 6. Other policy, tone, missing-evidence, or efficiency failures.
    if str(ev_res.get("overall_status") or "") in {"FAIL", "WARN", "UNKNOWN"} or v_list:
        severity = "HIGH" if ev_res.get("overall_status") == "FAIL" else "MEDIUM"
        cause = (
            "The draft response failed deterministic policy or quality checks."
            if v_list or reasons
            else f"Trace flagged with efficiency={eff or 'NORMAL'} or incomplete telemetry."
        )
        return {
            "root_cause_type": "POLICY_VIOLATION",
            "root_cause": cause,
            "evidence": (
                v_list[:2]
                or reasons[:2]
                or [f"overall_status={ev_res.get('overall_status')}"]
            ),
            "recommended_fix": (
                "Review the flagged rule in engine/policies.yaml and constrain agent retries "
                "or response tone accordingly."
            ),
            "severity": severity,
        }

    return {
        "root_cause_type": "NONE",
        "root_cause": "Execution passed all guardrails with verified evidence.",
        "evidence": ["No blocking tool errors or policy violations detected."],
        "recommended_fix": "No corrective action required.",
        "severity": "LOW",
    }
