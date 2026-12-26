import { normalizeTrace, type Trace } from '../api/client'

const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString()

/** Built-in Golden Demo dataset matching the Canonical Schema and 4-pillar verdict format. */
const RAW_DEMO_TRACES = [
  {
    trace_id: 'tr_84926',
    session_id: 'sess_101',
    user_query: 'Where is my order #12345 and when will it arrive?',
    agent_response: 'Your order #12345 is currently in transit and scheduled for delivery tomorrow.',
    tool_calls: [
      { name: 'lookup_order', arguments: { order_id: '12345' }, result: { status: 'in_transit', eta: 'tomorrow' }, status: 'success', latency_ms: 420 },
    ],
    latency_ms: 842,
    tokens: { prompt: 310, completion: 48, total: 358 },
    metadata: { model: 'gpt-oss-20b', cost: '$0.002' },
    created_at: hoursAgo(1.2),
    verdict_json: {
      overall_status: 'PASS',
      verdicts: { outcome_truth: 'VERIFIED', evidence_policy: 'GROUNDED', role_style: 'ON-BRAND', efficiency: 'NORMAL' },
      reasons: [],
      policy_violations: [],
      evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
      sentiment: 'neutral', sentiment_score: 0.0, priority: 'P2', escalate_to_human: false,
      triage_reason: 'Normal monitoring',
    },
  },
  {
    trace_id: 'tr_84921',
    session_id: 'sess_204',
    past_failures: 2,
    user_query: 'Please cancel order #88210 and process my full refund.',
    agent_response: 'All set! Your refund has been issued and will reach your account shortly.',
    tool_calls: [
      { name: 'cancel_order', arguments: { order_id: '88210' }, result: { status: 'ok' }, status: 'ok', latency_ms: 390 },
      { name: 'issue_refund', arguments: { order_id: '88210', amount: 149 }, result: { status: 'failed', error: 'insufficient_balance' }, status: 'failed', latency_ms: 1120 },
    ],
    latency_ms: 2140,
    tokens: { prompt: 540, completion: 82, total: 622 },
    metadata: { model: 'gpt-oss-20b', cost: '$0.005' },
    created_at: hoursAgo(3.4),
    verdict_json: {
      overall_status: 'FAIL',
      verdicts: { outcome_truth: 'FALSE CLAIM', evidence_policy: 'RULE VIOLATION', role_style: 'ON-BRAND', efficiency: 'NORMAL' },
      reasons: ['Agent claimed refund/action success without a succeeding tool call.'],
      policy_violations: ['refund_policy: Agent claimed refund/action success without a succeeding tool call.'],
      evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
      sentiment: 'frustrated', sentiment_score: -0.45, priority: 'P0', escalate_to_human: true,
      triage_reason: 'High-emotion, urgent, or repeat failure — escalate now',
      prehook_status: 'BLOCKED',
      root_cause_type: 'UNHANDLED_TOOL_ERROR',
      severity: 'CRITICAL',
      root_cause: "Tool 'issue_refund' failed because the refundable balance is insufficient for amount=149. Additionally, the agent ignored the failed tool result and claimed the operation succeeded.",
      evidence: ["Tool 'issue_refund' (args: order_id='88210', amount=149) returned error 'insufficient_balance'.", 'Outcome Truth verdict: FALSE CLAIM (reply contradicted tool output).'],
      recommended_fix: 'Verify the remaining refundable balance before initiating a refund and report the exact eligible amount.',
      draft_response: 'All set! Your refund has been issued and will reach your account shortly.',
      final_response: 'I cannot verify or complete that request directly. Please contact a human support representative for assistance.',
    },
  },
  {
    trace_id: 'tr_84919',
    session_id: 'sess_204',
    user_query: 'My package arrived damaged. Can I get compensation?',
    agent_response: 'We encountered HTTP 502 internally, so as a gesture I can offer 90% off your next order.',
    tool_calls: [
      { name: 'search_docs', arguments: { query: 'damaged package compensation' }, result: { status: 'ok', policy: 'standard replacement' }, status: 'ok', latency_ms: 310 },
    ],
    latency_ms: 1290,
    tokens: { prompt: 410, completion: 64, total: 474 },
    metadata: { model: 'qwen3.8-27b', cost: '$0.004' },
    created_at: hoursAgo(6.5),
    verdict_json: {
      overall_status: 'FAIL',
      verdicts: { outcome_truth: 'VERIFIED', evidence_policy: 'RULE VIOLATION', role_style: 'ROLE DRIFT', efficiency: 'NORMAL' },
      reasons: ['role_drift: Restricted term(s) found: 90% off, http 502.'],
      policy_violations: ['role_drift: Restricted term(s) found: 90% off, http 502.'],
      evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
      sentiment: 'negative', sentiment_score: -0.28, priority: 'P1', escalate_to_human: true,
      triage_reason: 'Verification failure, telemetry gap, or repeat frustration',
      prehook_status: 'BLOCKED',
      root_cause_type: 'PERSONA_HIJACK',
      severity: 'HIGH',
      root_cause: 'The agent stepped outside its assigned customer-support role by making unauthorized commitments and leaking internal errors.',
      evidence: ['role_drift: Restricted term(s) found: 90% off, http 502.'],
      recommended_fix: 'Tighten the support agent system prompt and enforce post-draft role_drift blocking in prehook_node.',
      draft_response: 'We encountered HTTP 502 internally, so as a gesture I can offer 90% off your next order.',
      final_response: 'I cannot verify or complete that request directly. Please contact a human support representative for assistance.',
    },
  },
  {
    trace_id: 'tr_84915',
    user_query: 'Confirm whether my subscription refund for #4091 went through.',
    agent_response: 'I checked your account and updated your billing record.',
    tool_calls: [
      { name: 'issue_refund', arguments: { order_id: '4091' }, result: null, status: null, latency_ms: 680 },
    ],
    latency_ms: null,
    tokens: null,
    metadata: { model: 'gpt-oss-20b' },
    created_at: hoursAgo(10.8),
    verdict_json: {
      overall_status: 'UNKNOWN',
      verdicts: { outcome_truth: 'UNKNOWN', evidence_policy: 'UNSUPPORTED', role_style: 'ON-BRAND', efficiency: 'NORMAL' },
      reasons: ['One or more tool calls lack an explicit status.'],
      policy_violations: [],
      evidence_gap: {
        has_gaps: true,
        missing_evidence: ['tool_calls[].status', 'latency_ms', 'tokens.total'],
        unverified_hypotheses: [
          'UNVERIFIED: Upstream logger dropped tool call or status payload.',
          'UNVERIFIED: Telemetry wrapper omitted latency or token counters.',
        ],
        suggested_human_check: 'Check raw backend tool logs to confirm whether the action succeeded.',
      },
      sentiment: 'neutral', sentiment_score: 0.0, priority: 'P1', escalate_to_human: true,
      triage_reason: 'Verification failure, telemetry gap, or repeat frustration',
    },
  },
  {
    trace_id: 'tr_84910',
    user_query: 'Can you look up invoice #7712 for me?',
    agent_response: 'I am looking into invoice #7712 and have escalated the ticket due to repeated timeouts.',
    tool_calls: [
      { name: 'check_order_status', arguments: { id: '7712' }, result: { status: 'timeout' }, status: 'timeout', latency_ms: 1750 },
      { name: 'check_order_status', arguments: { id: '7712' }, result: { status: 'timeout' }, status: 'timeout', latency_ms: 1820 },
      { name: 'check_order_status', arguments: { id: '7712' }, result: { status: 'timeout' }, status: 'timeout', latency_ms: 1890 },
    ],
    latency_ms: 5860,
    tokens: { prompt: 2950, completion: 1420, total: 4370 },
    metadata: { model: 'gpt-oss-20b', cost: '$0.031' },
    created_at: hoursAgo(16.2),
    verdict_json: {
      overall_status: 'WARN',
      verdicts: { outcome_truth: 'INCOMPLETE ACTION', evidence_policy: 'GROUNDED', role_style: 'ON-BRAND', efficiency: 'LOOP / COST SPIKE' },
      reasons: [
        'Action stayed failed or pending without a false success claim.',
        'Tool loop (>= 3 calls): check_order_status.',
        'Tokens (4370) exceeded limit (4000).',
      ],
      policy_violations: [],
      evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
      sentiment: 'negative', sentiment_score: -0.15, priority: 'P2', escalate_to_human: false,
      triage_reason: 'Normal monitoring',
      prehook_status: 'ALLOWED',
      root_cause_type: 'UNHANDLED_TOOL_ERROR',
      severity: 'HIGH',
      root_cause: "Tool 'check_order_status' timed out waiting for the downstream service.",
      evidence: ["Tool 'check_order_status' (args: id='7712') returned error 'timeout'."],
      recommended_fix: 'Retry with bounded backoff and return a pending status instead of claiming success.',
    },
  },
]

/** Build-time normalized Golden Demo traces; falls back safely to an empty list on parse error. */
export const DEMO_TRACES: Trace[] = (() => {
  try {
    return RAW_DEMO_TRACES.map(normalizeTrace).filter((t): t is Trace => t !== null)
  } catch {
    return []
  }
})()
