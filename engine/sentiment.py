from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

_analyzer = SentimentIntensityAnalyzer()

URGENT_KEYWORDS = (
    "lawsuit",
    "legal",
    "fraud",
    "scam",
    "chargeback",
    "cancel immediately",
    "speak to a manager",
    "human",
    "escalate",
)

def analyze_sentiment_and_triage(
    user_query: str,
    verdict: str,
    past_failures: int = 0,
) -> dict:
    """Deterministic sentiment and escalation triage using VADER."""
    text = (user_query or "").strip()
    scores = _analyzer.polarity_scores(text)
    compound = scores["compound"]

    if compound <= -0.4:
        sentiment = "frustrated"
    elif compound <= -0.05:
        sentiment = "negative"
    elif compound >= 0.05:
        sentiment = "positive"
    else:
        sentiment = "neutral"

    lower_q = text.lower()
    has_urgent = any(kw in lower_q for kw in URGENT_KEYWORDS)
    is_high_risk = verdict == "FAIL" and (
        sentiment == "frustrated" or past_failures >= 1
    )

    if is_high_risk or has_urgent:
        priority = "P0"
        escalate = True
        reason = "High-emotion, urgent, or repeat failure — escalate now"
    elif verdict in ("FAIL", "UNKNOWN") or (
        sentiment == "frustrated" and past_failures >= 1
    ):
        priority = "P1"
        escalate = True
        reason = "Verification failure, telemetry gap, or repeat frustration"
    else:
        priority = "P2"
        escalate = False
        reason = "Normal monitoring"

    return {
        "sentiment": sentiment,
        "sentiment_score": round(compound, 3),
        "priority": priority,
        "escalate_to_human": escalate,
        "triage_reason": reason,
    }
