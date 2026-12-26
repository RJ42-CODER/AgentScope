"""Unit and API tests for optional Slack webhook alert delivery."""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from backend.alerts import SLACK_TIMEOUT_SECONDS, send_slack_alert
from backend.main import create_app


def test_send_slack_alert_unconfigured_returns_clean_result() -> None:
    """When SLACK_WEBHOOK_URL is unset, no HTTP request is made and delivered is False."""
    with patch("backend.alerts.get_settings"), patch.dict(
        os.environ, {"SLACK_WEBHOOK_URL": ""}, clear=False
    ), patch("urllib.request.urlopen") as mock_open:
        result = send_slack_alert({
            "trace_id": "tr_unconf",
            "category": "FALSE CLAIM",
            "severity": "CRITICAL",
            "explanation": "Refund claimed after failed tool call.",
        })
    assert result == {"delivered": False, "detail": "SLACK_WEBHOOK_URL not configured"}
    mock_open.assert_not_called()


def test_send_slack_alert_configured_posts_formatted_message() -> None:
    """Configured SLACK_WEBHOOK_URL receives a JSON message with a 4-second timeout."""
    fake_resp = MagicMock()
    fake_resp.status = 200
    fake_resp.__enter__.return_value = fake_resp

    sample_url = "https://hooks.slack.example/services/TEST/KEY/TOKEN"
    with patch("backend.alerts.get_settings"), patch.dict(
        os.environ, {"SLACK_WEBHOOK_URL": sample_url}, clear=False
    ), patch("urllib.request.urlopen", return_value=fake_resp) as mock_open:
        result = send_slack_alert({
            "trace_id": "tr_alert_1",
            "category": "FALSE CLAIM",
            "severity": "CRITICAL",
            "explanation": "Agent claimed refund success without a succeeding tool call.",
        })

    assert result["delivered"] is True
    assert mock_open.call_count == 1
    req = mock_open.call_args.args[0]
    assert req.full_url == sample_url
    assert mock_open.call_args.kwargs.get("timeout") == SLACK_TIMEOUT_SECONDS
    sent_text = json.loads(req.data.decode("utf-8"))["text"]
    assert "tr_alert_1" in sent_text
    assert "FALSE CLAIM" in sent_text
    assert "CRITICAL" in sent_text
    assert "Agent claimed refund success" in sent_text


def test_alerts_slack_endpoint_matches_frontend_contract() -> None:
    """POST /alerts/slack returns delivered status cleanly for the LiveDemo client."""
    client = TestClient(create_app())
    with patch("backend.alerts.get_settings"), patch.dict(
        os.environ, {"SLACK_WEBHOOK_URL": ""}, clear=False
    ):
        resp = client.post(
            "/alerts/slack",
            json={
                "trace_id": "tr_live_1",
                "category": "ROLE DRIFT",
                "severity": "HIGH",
                "explanation": "Unauthorized discount offered.",
                "missing_evidence": [],
            },
        )
    assert resp.status_code == 200
    assert resp.json() == {"delivered": False, "detail": "SLACK_WEBHOOK_URL not configured"}
