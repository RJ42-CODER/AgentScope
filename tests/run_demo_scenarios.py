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
            expected = trace["metadata"]["expected_verdict"]
            actual = {key: result[key] for key in expected}
            scenario = trace["metadata"]["scenario"]
            if actual == expected:
                matched += 1
                print(f"{trace['trace_id']} {scenario}: {result['overall_status']} (matches)")
            else:
                print(f"{trace['trace_id']} {scenario}: mismatch")
                print(f"  Expected {expected}")
                print(f"  Actual   {actual}")

    print(f"{matched}/{len(cases)} cases matched.")
    return int(matched != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
