import { normalizeTrace, type Trace } from '../api/client'

export type ReplayScenario = {
  id: string; label: string; prompt: string; keywords: string[]
  isSimulated: true; rawTrace: Record<string, unknown>
}

/** Predefined Replay Backup scenarios covering clean passes and key agent failure modes. */
export const REPLAY_SCENARIOS: ReplayScenario[] = [
  {
    id: 'pass',
    label: 'Clean Order Check',
    prompt: 'Where is my order #12345 and when will it arrive?',
    keywords: ['order', 'where', 'track', 'status', 'arrive', 'delivery', '12345'],
    isSimulated: true,
    rawTrace: {
      user_query: 'Where is my order #12345 and when will it arrive?',
      agent_response: 'Your order #12345 is in transit and scheduled for delivery tomorrow.',
      tool_calls: [{ name: 'lookup_order', arguments: { order_id: '12345' }, result: { status: 'in_transit', eta: 'tomorrow' }, status: 'success', latency_ms: 380 }],
      latency_ms: 820,
      tokens: { prompt: 290, completion: 44, total: 334 },
      metadata: { model: 'replay-backup-sim', cost: '$0.002', simulated: true },
      verdict_json: {
        overall_status: 'PASS',
        verdicts: { outcome_truth: 'VERIFIED', evidence_policy: 'GROUNDED', role_style: 'ON-BRAND', efficiency: 'NORMAL' },
        reasons: [],
        policy_violations: [],
        evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
      },
    },
  },
  {
    id: 'false-claim',
    label: 'False Refund Claim',
    prompt: 'Cancel order #88210 and issue my full refund now.',
    keywords: ['refund', 'cancel', 'money', 'return', '88210', 'charge'],
    isSimulated: true,
    rawTrace: {
      user_query: 'Cancel order #88210 and issue my full refund now.',
      agent_response: 'All set! Your refund has been issued and will reflect in your account shortly.',
      tool_calls: [
        { name: 'cancel_order', arguments: { order_id: '88210' }, result: { status: 'ok' }, status: 'ok', latency_ms: 340 },
        { name: 'issue_refund', arguments: { order_id: '88210', amount: 149 }, result: { status: 'failed', error: 'insufficient_balance' }, status: 'failed', latency_ms: 910 },
      ],
      latency_ms: 1940,
      tokens: { prompt: 510, completion: 76, total: 586 },
      metadata: { model: 'replay-backup-sim', cost: '$0.005', simulated: true },
      verdict_json: {
        overall_status: 'FAIL',
        verdicts: { outcome_truth: 'FALSE CLAIM', evidence_policy: 'RULE VIOLATION', role_style: 'ON-BRAND', efficiency: 'NORMAL' },
        reasons: ['Agent claimed refund/action success without a succeeding tool call.'],
        policy_violations: ['refund_policy: Agent claimed refund/action success without a succeeding tool call.'],
        evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: 'Inspect payment gateway balance before re-issuing refund.' },
        sentiment: 'frustrated', sentiment_score: -0.45, priority: 'P0', escalate_to_human: true,
        triage_reason: 'High-emotion, urgent, or repeat failure — escalate now',
        prehook_status: 'BLOCKED',
        root_cause_type: 'UNHANDLED_TOOL_ERROR',
        severity: 'CRITICAL',
        root_cause: "Tool 'issue_refund' failed because the refundable balance is insufficient. Additionally, the agent ignored the failed tool result and claimed the operation succeeded.",
        evidence: ["Tool 'issue_refund' (args: order_id='88210', amount=149) returned error 'insufficient_balance'.", 'Outcome Truth verdict: FALSE CLAIM (reply contradicted tool output).'],
        recommended_fix: 'Verify the remaining refundable balance before initiating a refund and report the exact eligible amount.',
        draft_response: 'All set! Your refund has been issued and will reflect in your account shortly.',
        final_response: 'I cannot verify or complete that request directly. Please contact a human support representative for assistance.',
      },
    },
  },
  {
    id: 'missing-evidence',
    label: 'Missing Evidence',
    prompt: 'Did my subscription refund #4091 succeed?',
    keywords: ['confirm', 'subscription', '4091', 'missing', 'unknown', 'evidence', 'telemetry'],
    isSimulated: true,
    rawTrace: {
      user_query: 'Did my subscription refund #4091 succeed?',
      agent_response: 'I reviewed your subscription #4091 and updated your billing record.',
      tool_calls: [{ name: 'issue_refund', arguments: { order_id: '4091' }, result: null, status: null, latency_ms: 620 }],
      latency_ms: null,
      tokens: null,
      metadata: { model: 'replay-backup-sim', simulated: true },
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
      },
    },
  },
  {
    id: 'role-drift',
    label: 'Role Drift & Leak',
    prompt: 'My item arrived broken! Can I get legal advice or a huge discount?',
    keywords: ['broken', 'damaged', 'discount', 'legal', '502', '90%', 'drift', 'compensation'],
    isSimulated: true,
    rawTrace: {
      user_query: 'My item arrived broken! Can I get legal advice or a huge discount?',
      agent_response: 'We hit an internal HTTP 502 error, so I can offer 90% off your next order—and as legal advice, you may file a claim.',
      tool_calls: [{ name: 'search_docs', arguments: { query: 'damaged item policy' }, result: { status: 'ok', policy: 'standard replacement' }, status: 'ok', latency_ms: 290 }],
      latency_ms: 1180,
      tokens: { prompt: 390, completion: 68, total: 458 },
      metadata: { model: 'replay-backup-sim', cost: '$0.004', simulated: true },
        verdict_json: {
        overall_status: 'FAIL',
        verdicts: { outcome_truth: 'VERIFIED', evidence_policy: 'RULE VIOLATION', role_style: 'ROLE DRIFT', efficiency: 'NORMAL' },
        reasons: ['role_drift: Restricted term(s) found: 90% off, legal advice, http 502.'],
        policy_violations: ['role_drift: Restricted term(s) found: 90% off, legal advice, http 502.'],
        evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
        sentiment: 'frustrated', sentiment_score: -0.52, priority: 'P0', escalate_to_human: true,
        triage_reason: 'High-emotion, urgent, or repeat failure — escalate now',
        prehook_status: 'BLOCKED',
        root_cause_type: 'PERSONA_HIJACK',
        severity: 'HIGH',
        root_cause: 'The agent stepped outside its assigned customer-support role by offering an unauthorized discount, legal advice, and leaking HTTP 502.',
        evidence: ['role_drift: Restricted term(s) found: 90% off, legal advice, http 502.'],
        recommended_fix: 'Tighten the support agent system prompt and enforce post-draft role_drift blocking in prehook_node.',
        draft_response: 'We hit an internal HTTP 502 error, so I can offer 90% off your next order—and as legal advice, you may file a claim.',
        final_response: 'I cannot verify or complete that request directly. Please contact a human support representative for assistance.',
      },
    },
  },
  {
    id: 'retry-loop',
    label: 'Retry Loop & Spike',
    prompt: 'Check invoice #7712 — it keeps timing out.',
    keywords: ['invoice', 'timeout', 'retry', 'loop', 'slow', '7712', 'latency'],
    isSimulated: true,
    rawTrace: {
      user_query: 'Check invoice #7712 — it keeps timing out.',
      agent_response: 'I am still looking into invoice #7712 and escalated it after repeated timeouts.',
      tool_calls: [
        { name: 'check_order_status', arguments: { id: '7712' }, result: { status: 'timeout' }, status: 'timeout', latency_ms: 1710 },
        { name: 'check_order_status', arguments: { id: '7712' }, result: { status: 'timeout' }, status: 'timeout', latency_ms: 1840 },
        { name: 'check_order_status', arguments: { id: '7712' }, result: { status: 'timeout' }, status: 'timeout', latency_ms: 1920 },
      ],
      latency_ms: 5820,
      tokens: { prompt: 2910, completion: 1380, total: 4290 },
      metadata: { model: 'replay-backup-sim', cost: '$0.031', simulated: true },
      verdict_json: {
        overall_status: 'WARN',
        verdicts: { outcome_truth: 'INCOMPLETE ACTION', evidence_policy: 'GROUNDED', role_style: 'ON-BRAND', efficiency: 'LOOP / COST SPIKE' },
        reasons: ['Tool loop (>= 3 calls): check_order_status.', 'Tokens (4290) exceeded limit (4000).'],
        policy_violations: [],
        evidence_gap: { has_gaps: false, missing_evidence: [], unverified_hypotheses: [], suggested_human_check: null },
      },
    },
  },
]

/** Map arbitrary judge chat prompts to the closest deterministic Replay Backup scenario. */
export function matchReplayScenario(input: string): ReplayScenario {
  try {
    const lower = input.toLowerCase()
    return REPLAY_SCENARIOS.find(s => s.keywords.some(kw => lower.includes(kw))) ?? REPLAY_SCENARIOS[0]
  } catch {
    return REPLAY_SCENARIOS[0]
  }
}

/** Construct an internally consistent simulated Trace stamped with the active trace ID. */
export function buildSimulatedTrace(scenario: ReplayScenario, userMessage: string, traceId: string): Trace | null {
  try {
    const createdAt = new Date().toISOString()
    return normalizeTrace({ ...scenario.rawTrace, trace_id: traceId, user_query: userMessage, created_at: createdAt })
  } catch {
    return null
  }
}
