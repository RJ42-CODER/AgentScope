"""Optional Slack incoming webhook delivery helper for critical AgentScope alerts."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from backend.config import get_settings

SLACK_TIMEOUT_SECONDS = 4


def _format_slack_text(payload: dict[str, Any]) -> str:
    """Build a concise plain-text Slack notification from an alert payload."""
    trace_id = str(payload.get("trace_id") or "unknown").strip()
    verdict = str(
        payload.get("verdict") or payload.get("category") or "FLAGGED"
    ).strip()
    severity = str(payload.get("severity") or "HIGH").strip().upper()
    reason = str(
        payload.get("reason")
        or payload.get("explanation")
        or "Flagged interaction requires human review."
    ).strip()
    return (
        f"*AgentScope Alert [{severity}]*\n"
        f"• *Trace ID:* `{trace_id}`\n"
        f"• *Verdict:* `{verdict}`\n"
        f"• *Reason:* {reason}"
    )


def send_slack_alert(payload: dict[str, Any]) -> dict[str, Any]:
    """Post an alert message to SLACK_WEBHOOK_URL with a 4-second timeout.

    Reads SLACK_WEBHOOK_URL strictly from the environment and never logs or
    returns the webhook URL itself.
    """
    # Ensure backend/.env and root .env are loaded before reading the env var.
    get_settings()
    webhook_url = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return {"delivered": False, "detail": "SLACK_WEBHOOK_URL not configured"}

    body = json.dumps({"text": _format_slack_text(payload)}).encode("utf-8")
    request = urllib.request.Request(
        webhook_url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=SLACK_TIMEOUT_SECONDS) as resp:
            status = int(getattr(resp, "status", 200))
            if 200 <= status < 300:
                return {"delivered": True, "detail": "Alert delivered to Slack."}
            return {"delivered": False, "detail": f"Slack returned HTTP {status}."}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {"delivered": False, "detail": "Slack webhook request failed."}
