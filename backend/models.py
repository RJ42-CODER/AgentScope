"""Pydantic schemas matching the AgentScope canonical trace and engine contract."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

OutcomeTruth = Literal["VERIFIED", "FALSE CLAIM", "INCOMPLETE ACTION", "UNKNOWN"]
EvidencePolicy = Literal["GROUNDED", "RULE VIOLATION", "UNSUPPORTED"]
RoleStyle = Literal["ON-BRAND", "ROLE DRIFT", "TONE MISMATCH"]
Efficiency = Literal["NORMAL", "HIGH LATENCY", "LOOP / COST SPIKE"]
OverallStatus = Literal["PASS", "WARN", "FAIL", "UNKNOWN"]


class CanonicalTrace(BaseModel):
    """Canonical internal trace schema shared across ingestion, engine, and storage."""

    trace_id: str | None = None
    user_query: str | None = None
    agent_response: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    latency_ms: int | float | None = None
    tokens: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    agent_version: str = "unknown"
    case_id: str | None = None


class VerdictPillars(BaseModel):
    """Four deterministic governance verdict pillars produced by the engine."""

    outcome_truth: OutcomeTruth
    evidence_policy: EvidencePolicy
    role_style: RoleStyle
    efficiency: Efficiency


class EvidenceGap(BaseModel):
    """Missing telemetry diagnosis returned by the assessment engine."""

    has_gaps: bool
    missing_evidence: list[str]
    unverified_hypotheses: list[str]
    suggested_human_check: str | None = None


class EvaluationResult(BaseModel):
    """Full assessment output returned by engine.assessor.evaluate_trace."""

    trace_id: str
    verdicts: VerdictPillars
    overall_status: OverallStatus
    reasons: list[str]
    policy_violations: list[str]
    evidence_gap: EvidenceGap
    agent_version: str | None = None
    case_id: str | None = None
