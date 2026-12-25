"""Focused backend tests for deterministic + Adaption schema adapter fallback."""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch

import pytest
import requests

from backend.adapter import ADAPTION_TIMEOUT_SECONDS, CANONICAL_FIELDS, adapt_traces


def _adaption_fn_response(mapping: dict[str, str], status_code: int = 200) -> MagicMock:
    resp = MagicMock(status_code=status_code)
    resp.json.return_value = {
        "output": [
            {
                "type": "function_call",
                "name": "propose_field_mapping",
                "arguments": json.dumps({"mapping": mapping}),
            }
        ]
    }
    return resp


def test_recognized_json_never_calls_adaption() -> None:
    """1. Recognized JSON schema (even with extra metadata) makes zero Adaption calls."""
    payload = json.dumps({
        "trace_id": "t1",
        "msg": "Where is my order?",
        "bot_msg": "In transit.",
        "extra_tag": "vip",
    })
    with patch("backend.adapter.requests.post") as mock_post:
        res = adapt_traces("ok.json", payload)
    mock_post.assert_not_called()
    assert res[0]["user_query"] == "Where is my order?"
    assert res[0]["metadata"] == {"unmapped_fields": {"extra_tag": "vip"}}


def test_recognized_csv_never_calls_adaption() -> None:
    """2. Recognized CSV schema makes zero Adaption calls."""
    csv_text = "trace_id,user_query,agent_response,notes\nt1,Hi,Hello,extra\n"
    with patch("backend.adapter.requests.post") as mock_post:
        res = adapt_traces("ok.csv", csv_text)
    mock_post.assert_not_called()
    assert res[0]["user_query"] == "Hi"
    assert res[0]["agent_response"] == "Hello"


def test_unknown_schema_triggers_single_adaption_call_and_maps_fields() -> None:
    """3 & 4. Unknown schema with missing required fields makes 1 call and maps fields."""
    payload = json.dumps([
        {"trace_id": "t1", "customer_utterance": "Refund?", "ai_text": "Done."},
        {"trace_id": "t2", "customer_utterance": "Status?", "ai_text": "Shipped."},
    ])
    mock_resp = _adaption_fn_response({
        "customer_utterance": "user_query",
        "ai_text": "agent_response",
    })
    with patch.dict(os.environ, {"ADAPTION_API_KEY": "test-key"}, clear=False):
        with patch("backend.adapter.requests.post", return_value=mock_resp) as mock_post:
            res = adapt_traces("unknown.json", payload)
    assert mock_post.call_count == 1
    assert res[0]["user_query"] == "Refund?"
    assert res[1]["agent_response"] == "Shipped."


def test_canonical_precedence_not_overwritten_by_adaption() -> None:
    """5. Existing canonical fields are never overwritten by Adaption mappings."""
    payload = json.dumps({
        "user_query": "Canonical query",
        "unmapped_q": "Fallback query",
        "unmapped_a": "Mapped reply",
    })
    mock_resp = _adaption_fn_response({
        "unmapped_q": "user_query",
        "unmapped_a": "agent_response",
    })
    with patch.dict(os.environ, {"ADAPTION_API_KEY": "test-key"}, clear=False):
        with patch("backend.adapter.requests.post", return_value=mock_resp):
            res = adapt_traces("prec.json", payload)
    assert res[0]["user_query"] == "Canonical query"
    assert res[0]["agent_response"] == "Mapped reply"


def test_hallucinated_source_and_invalid_destination_rejected() -> None:
    """6 & 7. Hallucinated source keys and invalid canonical destinations are rejected."""
    payload = json.dumps({"weird_q": "Hello", "weird_a": "World"})
    mock_resp = _adaption_fn_response({
        "nonexistent_key": "user_query",
        "weird_q": "invented_canonical_field",
        "weird_a": "agent_response",
    })
    with patch.dict(os.environ, {"ADAPTION_API_KEY": "test-key"}, clear=False):
        with patch("backend.adapter.requests.post", return_value=mock_resp):
            res = adapt_traces("badmap.json", payload)
    assert res[0]["user_query"] is None
    assert res[0]["agent_response"] == "World"
    assert res[0]["metadata"]["unmapped_fields"]["weird_q"] == "Hello"


def test_missing_api_key_graceful_fallback() -> None:
    """8. Missing Adaption API key falls back cleanly without external calls."""
    payload = json.dumps({"weird_q": "Hello"})
    env_patch = {
        "ADAPTION_API_KEY": "",
        "ADAPTION_API_KEY_BACKUP": "",
        "ADAPTION_API_KEY_BACKUP_2": "",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        with patch("backend.adapter.requests.post") as mock_post:
            res = adapt_traces("nokey.json", payload)
    mock_post.assert_not_called()
    assert res[0]["metadata"] == {"unmapped_fields": {"weird_q": "Hello"}}


def test_timeout_graceful_fallback_and_configured_timeout() -> None:
    """9. Request timeout falls back gracefully without retries."""
    payload = json.dumps({"weird_q": "Hello"})
    with patch.dict(os.environ, {"ADAPTION_API_KEY": "test-key"}, clear=False):
        with patch(
            "backend.adapter.requests.post", side_effect=requests.Timeout("t")
        ) as mock_post:
            res = adapt_traces("to.json", payload)
    assert mock_post.call_count == 1
    assert mock_post.call_args.kwargs["timeout"] == ADAPTION_TIMEOUT_SECONDS
    assert res[0]["metadata"] == {"unmapped_fields": {"weird_q": "Hello"}}


def test_auth_failure_uses_at_most_one_backup_key() -> None:
    """10. 401/403 triggers at most one backup-key retry."""
    payload = json.dumps({"weird_q": "Hello"})
    r401 = MagicMock(status_code=401)
    r200 = _adaption_fn_response({"weird_q": "user_query"})
    env_patch = {
        "ADAPTION_API_KEY": "primary-key",
        "ADAPTION_API_KEY_BACKUP": "backup-key-1",
        "ADAPTION_API_KEY_BACKUP_2": "backup-key-2",
    }
    with patch.dict(os.environ, env_patch, clear=False):
        with patch("backend.adapter.requests.post", side_effect=[r401, r200]) as mock_post:
            res = adapt_traces("auth.json", payload)
    assert mock_post.call_count == 2
    assert mock_post.call_args_list[0].kwargs["headers"]["Authorization"] == "Bearer primary-key"
    assert mock_post.call_args_list[1].kwargs["headers"]["Authorization"] == "Bearer backup-key-1"
    assert res[0]["user_query"] == "Hello"


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_rate_limit_and_server_errors_do_not_retry(status_code: int) -> None:
    """11. Rate limit and 5xx errors do not retry."""
    payload = json.dumps({"weird_q": "Hello"})
    env_patch = {"ADAPTION_API_KEY": "primary", "ADAPTION_API_KEY_BACKUP": "backup"}
    with patch.dict(os.environ, env_patch, clear=False):
        with patch(
            "backend.adapter.requests.post", return_value=MagicMock(status_code=status_code)
        ) as mock_post:
            res = adapt_traces("err.json", payload)
    assert mock_post.call_count == 1
    assert res[0]["metadata"] == {"unmapped_fields": {"weird_q": "Hello"}}


def test_malformed_api_response_graceful_fallback() -> None:
    """12. Malformed Adaption JSON output falls back gracefully."""
    payload = json.dumps({"weird_q": "Hello"})
    bad_resp = MagicMock(status_code=200)
    bad_resp.json.return_value = {"output": [{"type": "message", "content": [{"text": "{bad"}]}]}
    with patch.dict(os.environ, {"ADAPTION_API_KEY": "test-key"}, clear=False):
        with patch("backend.adapter.requests.post", return_value=bad_resp):
            res = adapt_traces("mal.json", payload)
    assert res[0]["metadata"] == {"unmapped_fields": {"weird_q": "Hello"}}


def test_schema_only_payload_excludes_pii_and_raw_values() -> None:
    """13. Customer IDs/emails and raw record values are never sent to Adaption."""
    payload = json.dumps({
        "customer_id": "cust_secret_99",
        "customer_email": "alice@example.com",
        "weird_q": "Secret order #998877 complaint",
    })
    mock_resp = _adaption_fn_response({"weird_q": "user_query"})
    with patch.dict(os.environ, {"ADAPTION_API_KEY": "test-key"}, clear=False):
        with patch("backend.adapter.requests.post", return_value=mock_resp) as mock_post:
            res = adapt_traces("pii.json", payload)
    sent_json = mock_post.call_args.kwargs["json"]
    assert sent_json["store"] is False
    sent_input = sent_json["input"]
    assert "cust_secret_99" not in sent_input
    assert "alice@example.com" not in sent_input
    assert "Secret order #998877 complaint" not in sent_input
    assert "customer_id" not in sent_input
    assert "customer_email" not in sent_input
    assert res[0]["user_query"] == "Secret order #998877 complaint"


def test_existing_validation_and_limits_unchanged() -> None:
    """14. Existing JSON object/array, CSV, 50-row cap, 2 MB cap, and extension rules hold."""
    assert len(adapt_traces("obj.json", json.dumps({"trace_id": "1"}))) == 1
    assert len(adapt_traces("arr.json", json.dumps([{"trace_id": "1"}, {"trace_id": "2"}]))) == 2
    assert adapt_traces("c.csv", "trace_id,user_query\n1,hi\n")[0]["user_query"] == "hi"
    assert set(adapt_traces("obj.json", json.dumps({"trace_id": "1"}))[0]) == set(CANONICAL_FIELDS)

    with pytest.raises(ValueError, match="Unsupported"):
        adapt_traces("bad.txt", "hi")
    with pytest.raises(ValueError, match="2 MB"):
        adapt_traces("big.json", b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="50"):
        adapt_traces("many.json", json.dumps([{"trace_id": str(i)} for i in range(51)]))
