"""Show the expected and actual verdicts for AgentScope's golden traces."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any
from unittest.mock import patch

from backend.adapter import adapt_traces
from engine import evaluate_trace


def load_golden_cases() -> list[dict[str, Any]]:
    """Load and normalize the fixture using the same adapter as imports."""
    fixture = Path(__file__).with_name("golden_dataset.json")
    return adapt_traces(fixture.name, fixture.read_bytes())


def verdict_mismatches(trace: dict[str, Any], result: dict[str, Any]) -> list[str]:
    """Compare each expected verdict and evidence field independently."""
    metadata = trace["metadata"]
    expected = metadata["expected_verdict"]
    missing = metadata["expected_missing_evidence"]
    gap = result["evidence_gap"]
    comparisons = [
        ("trace_id", trace["trace_id"], result["trace_id"]),
        ("overall_status", expected["overall_status"], result["overall_status"]),
        ("evidence_gap.has_gaps", bool(missing), gap["has_gaps"]),
        ("evidence_gap.missing_evidence", missing, gap["missing_evidence"]),
    ]
    comparisons.extend(
        (f"verdicts.{pillar}", expected["verdicts"].get(pillar), result["verdicts"].get(pillar))
        for pillar in sorted(expected["verdicts"].keys() | result["verdicts"].keys())
    )
    if missing:
        comparisons.append(
            ("evidence_gap.suggested_human_check", True, bool(gap["suggested_human_check"]))
        )
    return [
        f"{field}: expected {want!r}, got {got!r}"
        for field, want, got in comparisons
        if want != got
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", metavar="TRACE_ID", help="Run one trace by its ID.")
    args = parser.parse_args()

    with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
        cases = load_golden_cases()
        if args.case:
            cases = [case for case in cases if case["trace_id"] == args.case]
            if not cases:
                parser.error(f"unknown golden trace ID {args.case!r}")

        matched = 0
        for trace in cases:
            result = evaluate_trace(trace)
            mismatches = verdict_mismatches(trace, result)
            scenario = trace["metadata"]["scenario"]
            if not mismatches:
                matched += 1
                print(f"{trace['trace_id']} {scenario}: {result['overall_status']} (matches)")
            else:
                print(f"{trace['trace_id']} {scenario}: mismatch")
                for mismatch in mismatches:
                    print(f"  {mismatch}")

    print(f"{matched}/{len(cases)} cases matched.")
    return int(matched != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
