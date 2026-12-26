"""Non-blocking Slack webhook notifier with per-trace deduplication."""

from __future__ import annotations

import os
from typing import Any

import requests

# Track trace IDs already alerted in this process to avoid duplicate Slack pings.
_SENT_TRACE_IDS: set[str] = set()
SLACK_TIMEOUT_SECONDS = 5.0


def reset_alert_cache() -> None:
    """Clear the deduplication cache (used by automated tests)."""
    _SENT_TRACE_IDS.clear()


def send_slack_alert(payload: dict[str, Any]) -> dict[str, Any]:
    """Post a concise alert to SLACK_WEBHOOK_URL without exposing credentials or blocking flow."""
    trace_id = str(payload.get("trace_id") or "").strip()
    if trace_id and trace_id in _SENT_TRACE_IDS:
        return {"sent": False, "reason": "duplicate", "trace_id": trace_id}

    webhook_url = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return {"sent": False, "reason": "not_configured", "trace_id": trace_id}

    category = str(payload.get("category") or payload.get("root_cause_type") or "POLICY_VIOLATION")
    severity = str(payload.get("severity") or "HIGH")
    explanation = str(payload.get("explanation") or payload.get("root_cause") or "Flagged trace.")
    evidence = payload.get("evidence") or payload.get("missing_evidence") or []
    ts = str(payload.get("timestamp") or "")

    text = (
        f"*AgentScope Alert* | `{severity}` | `{category}`\n"
        f"Trace: `{trace_id or 'unknown'}`\n"
        f"Reason: {explanation}\n"
        f"Evidence: {evidence}\n"
        f"Time: {ts}"
    )

    try:
        resp = requests.post(
            webhook_url,
            json={"text": text},
            timeout=SLACK_TIMEOUT_SECONDS,
        )
        if 200 <= resp.status_code < 300:
            if trace_id:
                _SENT_TRACE_IDS.add(trace_id)
            return {"sent": True, "trace_id": trace_id}
        return {"sent": False, "reason": f"http_{resp.status_code}", "trace_id": trace_id}
    except requests.RequestException:
        return {"sent": False, "reason": "request_failed", "trace_id": trace_id}
