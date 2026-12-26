/** Canonical frontend types and API client aligned with engine/assessor.py and FastAPI routes. */
export type Dict = Record<string, unknown>
export type Pillar = { status: string; reason: string; details: Dict }
export type ToolCall = { name: string; input: unknown; output: unknown; status: string; latencyMs?: number }
export type EvidenceGap = { hasGaps: boolean; missing: string[]; causes: string[]; suggestedCheck: string }
export type TriageInfo = {
  sentiment: string; sentimentScore?: number; priority: string
  escalate: boolean; reason: string; hasCustomerMemory?: boolean
  historyTurns?: number; pastFailures?: number
}
export type RootCauseInfo = {
  prehookStatus?: string; draftResponse?: string; finalResponse?: string
  vulnerabilityType?: string; rootCauseType?: string; rootCause?: string
  evidence: string[]; recommendedFix?: string; severity?: string
  reasoningSummary?: string; executionStatus?: string
}
export type Trace = {
  id: string; sessionId?: string; orderId?: string
  agentVersion?: string; caseId?: string
  query: string; response: string; latency?: number
  tokens?: { prompt?: number; completion?: number; total?: number }
  cost: string; created: string; overall: string; pillars: Pillar[]; tools: ToolCall[]
  reasons: string[]; violations: string[]; gap: EvidenceGap; triage?: TriageInfo
  rca?: RootCauseInfo; qaOverride?: 'PASS' | 'FAIL'; raw: Dict
}

export const pillarNames = ['Outcome Truth', 'Evidence & Policy', 'Role & Style', 'Efficiency'] as const
// Ordered pillar keys allow flexible matching across engine and backend payload aliases.
const pillarKeys = [
  ['outcome_truth', 'truth', 'outcome'],
  ['evidence_policy', 'evidence_and_policy', 'policy', 'evidence'],
  ['role_style', 'role_and_style', 'role', 'style'],
  ['efficiency', 'performance'],
]
export const obj = (v: unknown): Dict => (v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Dict) : {})
const decode = (v: unknown): unknown => { if (typeof v !== 'string') return v; try { return JSON.parse(v) } catch { return v } }
export const pick = (r: Dict, ...keys: string[]) => keys.map(k => r[k]).find(v => v != null && v !== '')
export const asText = (v: unknown, fallback = 'Not recorded'): string =>
  v == null || v === '' ? fallback : typeof v === 'string' ? v : JSON.stringify(v, null, 2) ?? fallback
export const asNum = (v: unknown): number | undefined => (typeof v === 'number' && Number.isFinite(v) ? v : undefined)
const normStatus = (v: unknown) => (typeof v === 'string' ? v.trim().toUpperCase().replaceAll('_', ' ') : '')

export const positive = /^(PASS(?:ED)?|VERIFIED(?: PASS)?|GROUNDED|ON[ -]BRAND|NORMAL|SUCCESS|SUCCEEDED|COMPLETED|OK|APPROVED)$/
export const warning = /UNKNOWN|INCOMPLETE|MISSING|LATENCY|TONE MISMATCH|UNVERIFIED|UNSUPPORTED|NEEDS REVIEW|WARN/
export const negative = /FALSE CLAIM|FAIL|FLAG|VIOLATION|DRIFT|LOOP|SPIKE|BLOCK|ERROR/
export const hasStatus = (t: Trace, re: RegExp) => [t.overall, ...t.pillars.map(p => p.status)].some(v => re.test(v))
export const isUnknown = (t: Trace) => t.gap.hasGaps || hasStatus(t, /UNKNOWN|UNVERIFIED|MISSING/)
export const isVerified = (t: Trace) => t.qaOverride === 'PASS' || (!isUnknown(t) && !hasStatus(t, new RegExp(`${warning.source}|${negative.source}`)) && positive.test(t.overall))
export const requiresQA = (t: Trace) => !t.qaOverride && (isUnknown(t) || hasStatus(t, new RegExp(`${warning.source}|${negative.source}`)))

/** Parse both numeric token counts and structured { prompt, completion, total } payloads. */
function parseTokens(raw: unknown): Trace['tokens'] {
  if (typeof raw === 'number' && Number.isFinite(raw)) return { total: raw }
  const t = obj(raw)
  const total = asNum(t.total ?? t.total_tokens), prompt = asNum(t.prompt ?? t.prompt_tokens ?? t.input), completion = asNum(t.completion ?? t.completion_tokens ?? t.output)
  return total !== undefined || prompt !== undefined || completion !== undefined ? { prompt, completion, total: total ?? ((prompt ?? 0) + (completion ?? 0)) } : undefined
}

/** Extract missing evidence fields, unverified hypotheses, and suggested human check. */
function parseGap(v: Dict, rec: Dict): EvidenceGap {
  const g = obj(pick(v, 'evidence_gap', 'evidence_gap_diagnosis', 'diagnosis') ?? pick(rec, 'evidence_gap'))
  const missingRaw = pick(g, 'missing_evidence', 'missing_fields', 'missing_field', 'field')
  const causesRaw = pick(g, 'unverified_hypotheses', 'possible_causes', 'unverified_causes', 'hypotheses')
  const toList = (val: unknown): string[] => (Array.isArray(val) ? val.map(x => asText(x, '')).filter(Boolean) : val ? [asText(val)] : [])
  const missing = toList(missingRaw), causes = toList(causesRaw)
  const suggestedCheck = asText(pick(g, 'suggested_human_check', 'suggested_check', 'next_step'), '')
  return { hasGaps: Boolean(g.has_gaps ?? (missing.length || causes.length || suggestedCheck)), missing, causes, suggestedCheck }
}

/** Match a flat backend reason string to its pillar index, or null when ambiguous. */
function classifyReasonPillar(reason: string): number | null {
  try {
    const s = reason.toLowerCase()
    // Check Efficiency and Role & Style before Policy/Truth so specific keywords win.
    if (/\b(loop|tool loop|tokens?|latency|cost|spike|timeout)\b/.test(s)) return 3
    if (/\b(role[ _]drift|tone|dismissive|restricted|brand|unauthorized|leak)\b/.test(s)) return 2
    if (/\b(refund_policy|cancellation_policy|policy|violation|missing|unsupported)\b/.test(s)) return 1
    if (/\b(false claim|claimed|incomplete|failed or pending|action stayed)\b/.test(s)) return 0
    // Ambiguous strings stay in the shared Assessment Reasons list instead of guessing.
    return null
  } catch {
    return null
  }
}

/** Extract VADER sentiment, P0/P1/P2 escalation priority, and customer memory flags. */
function parseTriage(v: Dict, raw: Dict, meta: Dict): TriageInfo | undefined {
  try {
    const sentiment = asText(pick(v, 'sentiment') ?? pick(raw, 'sentiment'), '').toLowerCase()
    const priority = asText(pick(v, 'priority') ?? pick(raw, 'priority'), '').toUpperCase()
    const reason = asText(pick(v, 'triage_reason') ?? pick(raw, 'triage_reason'), '')
    const score = asNum(pick(v, 'sentiment_score') ?? pick(raw, 'sentiment_score'))
    const escalate = Boolean(pick(v, 'escalate_to_human') ?? pick(raw, 'escalate_to_human'))
    const hasMem = meta.has_customer_memory === true
    const turns = asNum(meta.history_turns)
    const pastFailures = asNum(pick(v, 'past_failures') ?? pick(raw, 'past_failures') ?? pick(meta, 'past_failures'))
    if (!sentiment && !priority && !reason && !hasMem && !pastFailures) return undefined
    return {
      sentiment, sentimentScore: score, priority, escalate, reason,
      hasCustomerMemory: hasMem, historyTurns: turns, pastFailures,
    }
  } catch {
    return undefined
  }
}

/** Extract LangGraph pre-hook blocking state and evidence-based root-cause analysis. */
function parseRCA(v: Dict, raw: Dict): RootCauseInfo | undefined {
  try {
    const prehookStatus = asText(pick(v, 'prehook_status') ?? pick(raw, 'prehook_status'), '').toUpperCase() || undefined
    const rootCauseType = asText(pick(v, 'root_cause_type') ?? pick(raw, 'root_cause_type'), '') || undefined
    const rootCause = asText(pick(v, 'root_cause') ?? pick(raw, 'root_cause'), '') || undefined
    const recommendedFix = asText(pick(v, 'recommended_fix') ?? pick(raw, 'recommended_fix'), '') || undefined
    const severity = asText(pick(v, 'severity') ?? pick(raw, 'severity'), '').toUpperCase() || undefined
    const vulnerabilityType = asText(pick(v, 'vulnerability_type') ?? pick(raw, 'vulnerability_type'), '') || undefined
    const draftResponse = asText(pick(v, 'draft_response') ?? pick(raw, 'draft_response'), '') || undefined
    const finalResponse = asText(pick(v, 'final_response') ?? pick(raw, 'final_response'), '') || undefined
    const reasoningSummary = asText(pick(v, 'reasoning_summary') ?? pick(raw, 'reasoning_summary'), '') || undefined
    const executionStatus = asText(pick(v, 'execution_status') ?? pick(raw, 'execution_status'), '') || undefined
    const rawEv = pick(v, 'evidence') ?? pick(raw, 'evidence')
    const evidence = Array.isArray(rawEv) ? rawEv.map(x => asText(x, '')).filter(Boolean) : rawEv ? [asText(rawEv)] : []
    if (!prehookStatus && !rootCauseType && !rootCause && !evidence.length) return undefined
    return {
      prehookStatus, draftResponse, finalResponse, vulnerabilityType,
      rootCauseType, rootCause, evidence, recommendedFix, severity,
      reasoningSummary, executionStatus,
    }
  } catch {
    return undefined
  }
}

/** Extract optional session_id and order_id metadata without requiring user logins. */
function extractJourneyIds(rec: Dict, raw: Dict, meta: Dict, tools: ToolCall[]) {
  try {
    const sid = pick(rec, 'session_id', 'customer_key') ?? pick(raw, 'session_id', 'customer_key') ?? pick(meta, 'session_id', 'customer_id')
    let oid = pick(rec, 'order_id') ?? pick(raw, 'order_id') ?? pick(meta, 'order_id')
    if (!oid) {
      for (const tool of tools) {
        const found = pick(obj(tool.input), 'order_id') ?? pick(obj(tool.output), 'order_id')
        if (found) { oid = found; break }
      }
    }
    return {
      sessionId: sid != null && String(sid).trim() ? String(sid).trim() : undefined,
      orderId: oid != null && String(oid).trim() ? String(oid).trim() : undefined,
    }
  } catch {
    return { sessionId: undefined, orderId: undefined }
  }
}

/** Normalize any raw, nested, or backend-wrapped trace object into the UI Trace contract. */
export function normalizeTrace(input: unknown): Trace | null {
  const raw = obj(input)
  const rec = { ...raw, ...obj(decode(pick(raw, 'normalized_json', 'normalized', 'trace'))) }
  const v = obj(decode(pick(raw, 'verdict_json', 'verdict', 'evaluation', 'assessment', 'verdicts') ?? pick(rec, 'verdict', 'verdict_json')))
  const id = pick(rec, 'trace_id', 'id')
  if (typeof id !== 'string' && typeof id !== 'number') return null
  const map = obj(pick(v, 'verdicts', 'pillars') ?? pick(rec, 'verdicts', 'pillars') ?? v)
  const reasons = Array.isArray(v.reasons) ? v.reasons.map(x => asText(x, '')).filter(Boolean) : []
  const violations = Array.isArray(v.policy_violations) ? v.policy_violations.map(x => asText(x, '')).filter(Boolean) : []

  // Group flat reasons by semantic pillar instead of array index so warnings never misalign.
  const bucketed: string[][] = [[], [], [], []]
  for (const r of reasons) {
    const idx = classifyReasonPillar(r)
    if (idx !== null) bucketed[idx].push(r)
  }

  const pillars = pillarKeys.map((keys, i) => {
    const val = pick(map, ...keys, pillarNames[i])
    const d = obj(val)
    const explicit = asText(pick(d, 'reason', 'explanation', 'message'), '')
    const fallback = bucketed[i].join(' ')
    return {
      status: normStatus(typeof val === 'string' ? val : pick(d, 'status', 'verdict', 'badge')),
      reason: explicit || fallback,
      details: d,
    }
  })
  const rawTools = pick(rec, 'tool_calls')
  const tools: ToolCall[] = Array.isArray(rawTools) ? rawTools.map(item => {
    const c = obj(item), res = obj(c.result ?? c.output)
    return { name: asText(pick(c, 'name', 'tool_name', 'tool', 'function'), 'unnamed_tool'), input: c.arguments ?? c.input ?? null, output: c.result ?? c.output ?? null, status: normStatus(c.status ?? res.status) || 'UNKNOWN', latencyMs: asNum(c.latency_ms) }
  }) : []
  const meta = obj(rec.metadata)
  const { sessionId, orderId } = extractJourneyIds(rec, raw, meta, tools)
  const rawVersion = pick(rec, 'agent_version') ?? pick(raw, 'agent_version') ?? pick(v, 'agent_version') ?? pick(meta, 'agent_version')
  const rawCase = pick(rec, 'case_id') ?? pick(raw, 'case_id') ?? pick(v, 'case_id') ?? pick(meta, 'case_id')
  const agentVersion = rawVersion != null && String(rawVersion).trim() ? String(rawVersion).trim() : undefined
  const caseId = rawCase != null && String(rawCase).trim() ? String(rawCase).trim() : undefined
  return {
    id: String(id), sessionId, orderId, agentVersion, caseId,
    query: asText(rec.user_query, ''), response: asText(rec.agent_response, ''),
    latency: asNum(rec.latency_ms), tokens: parseTokens(rec.tokens), cost: asText(pick(rec, 'cost', 'cost_usd') ?? pick(meta, 'cost', 'cost_usd'), '—'),
    created: asText(pick(rec, 'created_at', 'timestamp'), ''), overall: normStatus(pick(v, 'overall_status', 'overall_verdict', 'overall', 'status') ?? pick(rec, 'overall_status')),
    pillars, tools, reasons, violations, gap: parseGap(v, rec), triage: parseTriage(v, raw, meta),
    rca: parseRCA(v, raw), raw,
  }
}

// Always wrap fetch in try/catch and abort stale polling requests after 10 seconds.
const API_BASE = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '')
async function request(path: string, init: RequestInit = {}, signal?: AbortSignal) {
  try {
    const res = await fetch(`${API_BASE}${path}`, { ...init, cache: 'no-store', signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(25000) })
    if (!res.ok) throw new Error(String(res.status))
    return res.status === 204 ? null : await res.json()
  } catch (err) {
    throw err instanceof Error ? err : new Error('Request failed')
  }
}

export async function getTraces(signal?: AbortSignal): Promise<Trace[]> {
  const data: unknown = await request('/traces', {}, signal)
  const rows = Array.isArray(data) ? data : pick(obj(data), 'traces', 'items', 'data', 'results')
  if (!Array.isArray(rows)) throw new Error('Invalid trace payload')
  return rows.map(normalizeTrace).filter((t): t is Trace => t !== null)
}
export async function getMetrics(signal?: AbortSignal): Promise<Dict> {
  const res = obj(await request('/metrics', {}, signal))
  return obj(pick(res, 'metrics', 'data') ?? res)
}
export type IngestSummary = {
  total_received?: number; ingested?: number; duplicates?: number; malformed?: number
  duplicate_ids?: string[]; malformed_details?: Dict[]
}
export type CompareMetrics = {
  total_sessions: number
  task_completion_rate: number | null
  escalation_rate: number | null
  tool_failure_rate: number | null
  avg_latency_ms: number | null
  total_tokens: number | null
  avg_tokens: number | null
  estimated_cost_usd: number | null
}
export type MatchedCase = {
  case_id: string; match_source: 'case_id' | 'user_query'
  v1_trace_id: string; v2_trace_id: string
  v1_verdict: string; v2_verdict: string
  status: 'IMPROVEMENT' | 'REGRESSION' | 'UNCHANGED'
}
export type CompareResponse = {
  versions: string[]; v1: string | null; v2: string | null
  metrics: { v1: CompareMetrics; v2: CompareMetrics } | null
  deltas: Record<keyof CompareMetrics, number | null> | null
  matched_cases: MatchedCase[]
  summary: { total_matched: number; improvements: number; regressions: number; unchanged: number }
}
/** Fetch side-by-side agent version comparison metrics and matched cases from /compare. */
export function getCompare(v1?: string, v2?: string, signal?: AbortSignal): Promise<CompareResponse> {
  const params = new URLSearchParams()
  if (v1) params.set('v1', v1)
  if (v2) params.set('v2', v2)
  const qs = params.toString()
  return request(`/compare${qs ? `?${qs}` : ''}`, {}, signal)
}
/** Download the session-level assessment export JSON from GET /export. */
export async function exportAssessments(): Promise<Blob> {
  try {
    const res = await fetch(`${API_BASE}/export`, { cache: 'no-store', signal: AbortSignal.timeout(25000) })
    if (!res.ok) throw new Error(String(res.status))
    return await res.blob()
  } catch (err) {
    throw err instanceof Error ? err : new Error('Export failed')
  }
}
export function ingest(file: File): Promise<IngestSummary> { const body = new FormData(); body.append('file', file); return request('/ingest', { method: 'POST', body }) }
export function replay(traceId: string) { return request('/replay', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ trace_id: traceId }) }) }
export function sendAgentChat(
  message: string, traceId: string, customerId?: string, customerEmail?: string, signal?: AbortSignal,
) {
  const payload: Dict = { message, trace_id: traceId }
  if (customerId?.trim()) payload.customer_id = customerId.trim()
  if (customerEmail?.trim()) payload.customer_email = customerEmail.trim()
  return request('/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }, signal)
}
export function triggerSlackAlert(payload: Dict) {
  return request('/alerts/slack', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
}
export const fmt = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 })
export const formatDuration = (n?: number) => (n === undefined ? '—' : n >= 1000 ? `${fmt.format(n / 1000)} s` : `${fmt.format(n)} ms`)
export const formatDate = (s: string) => { const t = Date.parse(s); return Number.isFinite(t) ? new Intl.DateTimeFormat(undefined, { dateStyle: 'short', timeStyle: 'short' }).format(t) : '—' }
