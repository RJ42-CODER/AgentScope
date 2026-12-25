from engine.sentiment import analyze_sentiment_and_triage


def test_p0_on_frustrated_failure():
    res = analyze_sentiment_and_triage(
        "This is terrible!! Where is my refund?!",
        verdict="FAIL",
        past_failures=0,
    )
    assert res["sentiment"] == "frustrated"
    assert res["priority"] == "P0"
    assert res["escalate_to_human"] is True


def test_p0_on_repeat_failure():
    res = analyze_sentiment_and_triage(
        "Please check my order again.",
        verdict="FAIL",
        past_failures=2,
    )
    assert res["priority"] == "P0"
    assert res["escalate_to_human"] is True


def test_p2_on_clean_pass():
    res = analyze_sentiment_and_triage(
        "Thanks, that worked!",
        verdict="PASS",
        past_failures=0,
    )
    assert res["sentiment"] == "positive"
    assert res["priority"] == "P2"
    assert res["escalate_to_human"] is False
