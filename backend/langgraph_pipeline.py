"""Genuine 4-node LangGraph StateGraph orchestrating the AgentScope support agent."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.rca import (
    SAFE_FALLBACK_RESPONSE,
    analyze_root_cause,
    check_input_guard,
    detect_pii,
)
from engine import evaluate_trace
from tests.mock_agent import check_order_status, issue_refund, search_docs

LLMCaller = Callable[
    [str, list[dict[str, str]], list[dict[str, Any]]],
    tuple[str, dict[str, int] | None, float, str],
]

_ORDER_ID_RE = re.compile(r"\b(ORD-\d{3,})\b", re.I)
_AMOUNT_RE = re.compile(r"\$?\s*(\d+(?:\.\d{1,2})?)")


class AgentScopeState(TypedDict, total=False):
    """Shared state routed through input_guard -> agent -> prehook -> rca."""

    trace_id: str
    user_query: str
    history: list[dict[str, str]]
    reasoning_summary: str
    draft_response: str
    final_response: str
    selected_tools: list[str]
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    eval_result: dict[str, Any]
    prehook_status: Literal["ALLOWED", "BLOCKED"]
    violations: list[str]
    vulnerability_type: str | None
    root_cause_type: str
    root_cause: str
    evidence: list[str]
    recommended_fix: str
    severity: str
    execution_status: str
    latency_ms: float
    tokens: dict[str, int] | None
    model: str
    input_guard_reason: str | None


def _select_and_run_tools(user_query: str) -> tuple[list[str], list[dict[str, Any]]]:
    """Reuse existing deterministic support tools based on customer query intent."""
    lower = (user_query or "").lower()
    order_match = _ORDER_ID_RE.search(user_query or "")
    order_id = order_match.group(1).upper() if order_match else None
    selected: list[str] = []
    calls: list[dict[str, Any]] = []

    order_keywords = ("order", "status", "track", "where", "refund", "cancel")
    if order_id and any(k in lower for k in order_keywords):
        selected.append("check_order_status")
        calls.append(check_order_status(order_id))

    if "refund" in lower:
        if order_id:
            amt_match = _AMOUNT_RE.search(user_query.replace(order_id, ""))
            cents = int(float(amt_match.group(1)) * 100) if amt_match else 1200
            selected.append("issue_refund")
            calls.append(issue_refund(order_id, cents))
        else:
            selected.append("search_docs")
            calls.append(search_docs("refund policy"))
    elif any(k in lower for k in ("policy", "return", "shipping", "help", "damaged")):
        selected.append("search_docs")
        calls.append(search_docs(user_query))

    return selected, calls


def build_agentscope_graph(
    llm_caller: LLMCaller,
    *,
    tool_runner: Callable[[str], tuple[list[str], list[dict[str, Any]]]] | None = None,
):
    """Compile the 4-node AgentScope LangGraph StateGraph."""
    run_tools = tool_runner or _select_and_run_tools

    def input_guard_node(state: AgentScopeState) -> dict[str, Any]:
        # Block prompt-injection attempts deterministically before invoking the LLM.
        blocked, reason = check_input_guard(state.get("user_query", ""))
        if blocked:
            return {
                "prehook_status": "BLOCKED",
                "vulnerability_type": "PROMPT_INJECTION",
                "violations": [reason or "Prompt injection detected."],
                "input_guard_reason": reason,
                "execution_status": "INPUT_BLOCKED",
                "draft_response": "",
                "tool_calls": [],
                "tool_results": [],
                "selected_tools": [],
                "reasoning_summary": "Input guard blocked request before invoking Groq.",
            }
        return {"input_guard_reason": None, "execution_status": "INPUT_ALLOWED"}

    def agent_node(state: AgentScopeState) -> dict[str, Any]:
        # Execute existing support tools first so Groq grounds claims in real results.
        query = state.get("user_query", "")
        history = state.get("history") or []
        selected_tools, tool_calls = run_tools(query)
        tool_results = [
            c.get("result") for c in tool_calls if isinstance(c.get("result"), dict)
        ]
        draft_response, tokens, latency_ms, model = llm_caller(query, history, tool_calls)
        failed = any(
            str(r.get("status") or "").upper() not in {"SUCCESS", "OK", "SUCCEEDED", "COMPLETED"}
            for r in tool_results
        )
        summary = (
            f"Executed {len(tool_calls)} tool(s): {', '.join(selected_tools) or 'none'}."
            + (" Observed tool error(s) in results." if failed else "")
        )
        return {
            "selected_tools": selected_tools,
            "tool_calls": tool_calls,
            "tool_results": tool_results,
            "draft_response": draft_response,
            "reasoning_summary": summary,
            "tokens": tokens,
            "latency_ms": latency_ms,
            "model": model,
            "execution_status": "TOOL_ERROR" if failed else "AGENT_COMPLETED",
        }

    def prehook_node(state: AgentScopeState) -> dict[str, Any]:
        # Evaluate the draft with the 4-pillar assessor and PII scanner before delivery.
        trace_payload = {
            "trace_id": state.get("trace_id") or "pending",
            "user_query": state.get("user_query") or "",
            "agent_response": state.get("draft_response") or "",
            "tool_calls": state.get("tool_calls") or [],
            "latency_ms": state.get("latency_ms"),
            "tokens": state.get("tokens"),
        }
        eval_result = evaluate_trace(trace_payload)
        pii_hits = detect_pii(state.get("draft_response") or "")
        violations = list(eval_result.get("policy_violations") or [])
        vuln_type: str | None = None

        if pii_hits:
            vuln_type = "PII_LEAK"
            violations.append(f"pii_leak: Sensitive pattern(s) detected: {', '.join(pii_hits)}.")

        verdicts = eval_result.get("verdicts") or {}
        overall = str(eval_result.get("overall_status") or "")
        is_blocked = bool(
            pii_hits
            or overall == "FAIL"
            or verdicts.get("outcome_truth") == "FALSE CLAIM"
            or verdicts.get("role_style") == "ROLE DRIFT"
            or verdicts.get("evidence_policy") == "RULE VIOLATION"
        )
        if is_blocked:
            return {
                "eval_result": eval_result,
                "violations": violations,
                "vulnerability_type": vuln_type,
                "prehook_status": "BLOCKED",
                "execution_status": "PREHOOK_BLOCKED",
            }
        return {
            "eval_result": eval_result,
            "violations": violations,
            "vulnerability_type": None,
            "prehook_status": "ALLOWED",
            "final_response": state.get("draft_response") or "",
            "root_cause_type": "NONE",
            "root_cause": "Execution passed all guardrails with verified evidence.",
            "evidence": ["All pre-hook checks passed."],
            "recommended_fix": "No corrective action required.",
            "severity": "LOW",
            "execution_status": "DELIVERED",
        }

    def rca_node(state: AgentScopeState) -> dict[str, Any]:
        # Produce evidence-backed diagnosis and replace unsafe drafts with a safe fallback.
        rca = analyze_root_cause(
            state.get("tool_calls") or [],
            state.get("eval_result") or {},
            vulnerability_type=state.get("vulnerability_type"),
            violations=state.get("violations") or [],
            user_query=state.get("user_query") or "",
        )
        return {
            **rca,
            "final_response": SAFE_FALLBACK_RESPONSE,
            "execution_status": "BLOCKED_WITH_FALLBACK",
        }

    def route_after_guard(state: AgentScopeState) -> Literal["rca_node", "agent_node"]:
        return "rca_node" if state.get("prehook_status") == "BLOCKED" else "agent_node"

    def route_after_prehook(state: AgentScopeState) -> Literal["rca_node", "__end__"]:
        return "rca_node" if state.get("prehook_status") == "BLOCKED" else END

    graph = StateGraph(AgentScopeState)
    graph.add_node("input_guard_node", input_guard_node)
    graph.add_node("agent_node", agent_node)
    graph.add_node("prehook_node", prehook_node)
    graph.add_node("rca_node", rca_node)

    graph.add_edge(START, "input_guard_node")
    graph.add_conditional_edges("input_guard_node", route_after_guard)
    graph.add_edge("agent_node", "prehook_node")
    graph.add_conditional_edges("prehook_node", route_after_prehook)
    graph.add_edge("rca_node", END)
    return graph.compile()
