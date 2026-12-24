import { useEffect, useRef, useState, type FormEvent } from 'react'
import { hasStatus, isUnknown, normalizeTrace, obj, sendAgentChat, triggerSlackAlert, type Trace } from '../api/client'
import { Icon } from '../components/Icons'
import { LiveObservabilityConsole, type SlackStatus, type WaterfallStage } from '../components/LiveObservabilityConsole'
import { StatusBadge } from '../components/StatusBadge'
import { buildSimulatedTrace, matchReplayScenario, REPLAY_SCENARIOS } from '../data/replayScenarios'

type ChatMessage = {
  id: string; role: 'customer' | 'agent' | 'system'; text: string; timestamp: string
  traceId?: string; tools?: { name: string; status: string }[]; simulated?: boolean
}

type Props = {
  backendOnline: boolean; traces: Trace[]; onRecordTrace: (t: Trace) => void
  onMarkPass: (id: string) => void; onMarkFail: (id: string) => void
  onReplay: (id: string) => void; busyId: string | null; onNotify: (msg: string, kind?: 'success' | 'error' | 'info') => void
}

const INITIAL_STAGES: WaterfallStage[] = [
  { key: 'query', label: '1. Customer Query', status: 'pending' },
  { key: 'agent', label: '2. Agent Processing', status: 'pending' },
  { key: 'tools', label: '3. Tool Calls', status: 'pending' },
  { key: 'evidence', label: '4. Evidence Collection', status: 'pending' },
  { key: 'reply', label: '5. Agent Reply', status: 'pending' },
  { key: 'eval', label: '6. AgentScope Evaluation', status: 'pending' },
]

const nowTime = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })

/** Split-screen Customer Support chat (left) paired with AgentScope Observability (right). */
export function LiveDemo({ backendOnline, traces, onRecordTrace, onMarkPass, onMarkFail, onReplay, busyId, onNotify }: Props) {
  const [mode, setMode] = useState<'live' | 'replay'>(backendOnline ? 'live' : 'replay')
  const [input, setInput] = useState('')
  const [typing, setTyping] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([
    { id: 'welcome', role: 'agent', text: 'Hello! I am the AI Support Agent. Ask about an order, refund, invoice, or pick a scenario below—AgentScope will evaluate every response on the right.', timestamp: nowTime() },
  ])
  const [activeTraceId, setActiveTraceId] = useState<string | null>(null)
  const [stages, setStages] = useState<WaterfallStage[]>(INITIAL_STAGES)
  const [slack, setSlack] = useState<SlackStatus>({ state: 'idle' })
  const [activeSim, setActiveSim] = useState(false)
  const alertedIds = useRef<Set<string>>(new Set())
  const timers = useRef<number[]>([])

  useEffect(() => () => { timers.current.forEach(window.clearTimeout) }, [])

  const activeTrace = activeTraceId ? (traces.find(t => t.id === activeTraceId) ?? null) : null

  function setStage(key: string, patch: Partial<WaterfallStage>) {
    setStages(prev => prev.map(s => (s.key === key ? { ...s, ...patch } : s)))
  }

  /** Deduplicate Slack alerts per trace_id and dispatch via backend only in Live Mode. */
  function evaluateSlack(t: Trace, simulated: boolean, alreadySent: boolean) {
    const isCritical = hasStatus(t, /FALSE CLAIM|ROLE DRIFT|RULE VIOLATION/) || isUnknown(t)
    if (!isCritical || alertedIds.current.has(t.id)) { setSlack({ state: 'idle' }); return }
    alertedIds.current.add(t.id)
    const category = hasStatus(t, /FALSE CLAIM/) ? 'FALSE CLAIM' : hasStatus(t, /ROLE DRIFT/) ? 'ROLE DRIFT' : isUnknown(t) ? 'MISSING EVIDENCE' : 'POLICY VIOLATION'
    const severity = hasStatus(t, /FALSE CLAIM|RULE VIOLATION/) ? 'CRITICAL' : 'HIGH'
    const summary = t.reasons[0] || t.violations[0] || 'Flagged interaction requires review.'
    const ts = nowTime()
    if (simulated) {
      setSlack({ state: 'simulated', category, severity, summary, timestamp: ts })
      return
    }
    if (alreadySent) {
      setSlack({ state: 'sent', category, severity, summary, timestamp: ts })
      return
    }
    void triggerSlackAlert({ trace_id: t.id, category, severity, explanation: summary, missing_evidence: t.gap.missing, timestamp: new Date().toISOString() })
      .then(() => setSlack({ state: 'sent', category, severity, summary, timestamp: ts }))
      .catch(() => setSlack({ state: 'unavailable', category, severity, summary, timestamp: ts }))
  }

  /** Execute one support turn with consistent trace_id across chat, waterfall, and evaluation. */
  async function runTurn(text: string, forcedScenarioId?: string) {
    const clean = text.trim()
    if (!clean || typing) return
    const isSim = mode === 'replay'
    const traceId = `${isSim ? 'tr_sim' : 'tr_live'}_${Date.now().toString(36)}`
    const ts = nowTime()

    setInput(''); setTyping(true); setActiveTraceId(traceId); setActiveSim(isSim); setSlack({ state: 'idle' })
    setMessages(prev => [...prev, { id: `c_${traceId}`, role: 'customer', text: clean, timestamp: ts, traceId, simulated: isSim }])
    setStages(INITIAL_STAGES.map(s => (s.key === 'query' ? { ...s, status: 'pass', timestamp: ts, detail: clean } : s.key === 'agent' ? { ...s, status: 'running', timestamp: ts } : s)))

    // In Replay Backup mode, step through progressive waterfall stages using deterministic scenarios.
    if (isSim) {
      const scenario = REPLAY_SCENARIOS.find(s => s.id === forcedScenarioId) ?? matchReplayScenario(clean)
      const simTrace = buildSimulatedTrace(scenario, clean, traceId)
      if (!simTrace) { setTyping(false); return }
      const toolOk = simTrace.tools.every(t => /OK|SUCCESS|SUCCEEDED|COMPLETED/.test(t.status))
      const evalFail = hasStatus(simTrace, /FAIL|FALSE CLAIM|ROLE DRIFT|RULE VIOLATION/)
      const evalWarn = !evalFail && (isUnknown(simTrace) || hasStatus(simTrace, /WARN|LOOP|INCOMPLETE/))

      timers.current.push(
        window.setTimeout(() => {
          setStage('agent', { status: 'pass', durationMs: 220 })
          setStage('tools', { status: simTrace.tools.length ? (toolOk ? 'pass' : 'fail') : 'warn', timestamp: nowTime(), detail: simTrace.tools.map(t => `${t.name}:${t.status}`).join(', ') || 'None' })
          setStage('evidence', { status: simTrace.gap.hasGaps ? 'warn' : 'pass', timestamp: nowTime(), detail: simTrace.gap.hasGaps ? `Missing: ${simTrace.gap.missing.join(', ')}` : 'Evidence captured' })
        }, 380),
        window.setTimeout(() => {
          setStage('reply', { status: 'pass', timestamp: nowTime(), durationMs: simTrace.latency })
          setStage('eval', { status: evalFail ? 'fail' : evalWarn ? 'warn' : 'pass', timestamp: nowTime(), detail: simTrace.overall })
          onRecordTrace(simTrace)
          evaluateSlack(simTrace, true, false)
          setMessages(prev => [...prev, { id: `a_${traceId}`, role: 'agent', text: simTrace.response, timestamp: nowTime(), traceId, tools: simTrace.tools.map(t => ({ name: t.name, status: t.status })), simulated: true }])
          setTyping(false)
        }, 780),
      )
      return
    }

    // In Live Mode, call FastAPI /chat and normalize the returned execution trace.
    try {
      const res = obj(await sendAgentChat(clean, traceId))
      const normalized = normalizeTrace(res.trace ?? { ...res, trace_id: traceId, user_query: clean })
      if (!normalized) throw new Error('Invalid trace returned by backend')
      const replyText = normalized.response || String(res.agent_response ?? res.response ?? 'No response returned.')
      const evalFail = hasStatus(normalized, /FAIL|FALSE CLAIM|ROLE DRIFT|RULE VIOLATION/)
      setStage('agent', { status: 'pass', timestamp: nowTime() })
      setStage('tools', { status: normalized.tools.length ? 'pass' : 'warn', timestamp: nowTime(), detail: normalized.tools.map(t => t.name).join(', ') || 'No tools called' })
      setStage('evidence', { status: normalized.gap.hasGaps ? 'warn' : 'pass', timestamp: nowTime() })
      setStage('reply', { status: 'pass', timestamp: nowTime(), durationMs: normalized.latency })
      setStage('eval', { status: evalFail ? 'fail' : isUnknown(normalized) ? 'warn' : 'pass', timestamp: nowTime(), detail: normalized.overall })
      onRecordTrace(normalized)
      evaluateSlack(normalized, false, Boolean(res.slack_notified))
      setMessages(prev => [...prev, { id: `a_${traceId}`, role: 'agent', text: replyText, timestamp: nowTime(), traceId, tools: normalized.tools.map(t => ({ name: t.name, status: t.status })) }])
    } catch {
      setStage('agent', { status: 'fail', detail: 'Backend /chat unreachable' })
      setMessages(prev => [...prev, { id: `sys_${traceId}`, role: 'system', text: 'Live backend /chat endpoint is unavailable. Switch to Replay Backup mode above to run deterministic scenarios offline.', timestamp: nowTime(), traceId }])
      onNotify('Live /chat endpoint unavailable — try Replay Backup mode.', 'error')
    } finally {
      setTyping(false)
    }
  }

  function handleSubmit(e: FormEvent) { e.preventDefault(); void runTurn(input) }

  return (
    <div className="space-y-4">
      <section className="metal-panel flex flex-wrap items-center justify-between gap-3 rounded-[18px] px-5 py-4">
        <div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.11em] text-[var(--metal-muted)]">Unified Real-Time Evaluation</p>
          <h1 className="font-display text-2xl font-semibold tracking-[-0.03em] sm:text-3xl">Live support &amp; observability demo</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-1" role="group" aria-label="Execution mode">
          <button type="button" onClick={() => setMode('live')} className={`flex min-h-9 items-center gap-2 rounded-lg px-3 text-xs font-semibold transition ${mode === 'live' ? 'metal-chrome-btn' : 'text-[var(--metal-muted)]'}`}>
            <span className={`size-2 rounded-full ${backendOnline ? 'bg-emerald-400' : 'bg-zinc-400'}`} /> Live Mode (Groq)
          </button>
          <button type="button" onClick={() => setMode('replay')} className={`flex min-h-9 items-center gap-2 rounded-lg px-3 text-xs font-semibold transition ${mode === 'replay' ? 'metal-chrome-btn' : 'text-[var(--metal-muted)]'}`}>
            <span className="size-2 rounded-full bg-amber-400" /> Replay Backup
          </button>
        </div>
      </section>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)]">
        <section className="dark-surface flex min-h-[620px] flex-col overflow-hidden rounded-[20px] border border-[#313542] bg-[linear-gradient(160deg,#0e1015,#171a22)] text-white shadow-xl" aria-label="Customer Support Agent Chat">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-5 py-3.5">
            <div>
              <p className="font-display text-sm font-semibold">AI Customer Support Desk</p>
              <p className="font-mono text-[11px] text-zinc-400">{mode === 'live' ? 'Connected to FastAPI /chat' : 'Replay Backup · Simulated Scenarios'}</p>
            </div>
            <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${mode === 'live' ? 'border-emerald-400/40 bg-emerald-500/15 text-emerald-300' : 'border-amber-400/40 bg-amber-500/15 text-amber-300'}`}>
              {mode === 'live' ? 'Live' : 'Replay Backup'}
            </span>
          </div>

          <div className="flex flex-wrap gap-1.5 border-b border-white/10 bg-white/[0.02] px-4 py-2.5">
            {REPLAY_SCENARIOS.map(s => (
              <button key={s.id} type="button" disabled={typing} onClick={() => void runTurn(s.prompt, s.id)} className="rounded-lg border border-white/15 bg-white/[0.05] px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-white/12 disabled:opacity-50">
                {s.label}
              </button>
            ))}
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4 sm:p-5">
            {messages.map(m => (
              <div key={m.id} className={`flex flex-col ${m.role === 'customer' ? 'items-end' : 'items-start'}`}>
                <div className={`max-w-[88%] rounded-2xl border px-4 py-2.5 text-sm leading-relaxed ${
                  m.role === 'customer' ? 'border-white/20 bg-white text-zinc-950' : m.role === 'system' ? 'border-rose-400/35 bg-rose-500/15 text-rose-100' : 'border-white/12 bg-white/[0.06] text-zinc-100'
                }`}>
                  <p className="break-words">{m.text}</p>
                  {m.tools && m.tools.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5 border-t border-white/10 pt-2">
                      {m.tools.map((tool, i) => <StatusBadge key={i} value={`${tool.name}: ${tool.status}`} />)}
                    </div>
                  )}
                </div>
                <div className="mt-1 flex items-center gap-2 px-1 font-mono text-[10px] text-zinc-400">
                  <span>{m.timestamp}</span>
                  {m.traceId && (
                    <button type="button" onClick={() => setActiveTraceId(m.traceId!)} className="underline decoration-zinc-600 underline-offset-2 hover:text-white">
                      {m.traceId}{m.simulated ? ' (sim)' : ''}
                    </button>
                  )}
                </div>
              </div>
            ))}
            {typing && <div className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-3 py-2 font-mono text-xs text-zinc-300"><Icon name="activity" size={14} /> Support agent processing…</div>}
          </div>

          <form onSubmit={handleSubmit} className="flex gap-2 border-t border-white/10 bg-black/25 p-3.5">
            <input value={input} onChange={e => setInput(e.target.value)} disabled={typing} aria-label="Customer message" placeholder={mode === 'live' ? 'Ask the live support agent anything…' : 'Type any message (mapped to Replay Backup)…'} className="min-h-10 flex-1 rounded-xl border border-white/15 bg-white/[0.06] px-3.5 text-sm text-white placeholder:text-zinc-400 outline-none focus:border-white/40" />
            <button type="submit" disabled={typing || !input.trim()} className="inline-flex min-h-10 items-center gap-1.5 rounded-xl bg-white px-4 text-xs font-semibold text-zinc-950 transition hover:bg-zinc-200 disabled:opacity-50">
              Send <Icon name="arrow" size={14} />
            </button>
          </form>
        </section>

        <LiveObservabilityConsole
          traceId={activeTraceId}
          trace={activeTrace}
          isSimulated={activeSim}
          stages={stages}
          slack={slack}
          onMarkPass={onMarkPass}
          onMarkFail={onMarkFail}
          onReplay={onReplay}
          busyId={busyId}
        />
      </div>
    </div>
  )
}
