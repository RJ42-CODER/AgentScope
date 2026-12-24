import { useEffect, useRef, useState } from 'react'
import { hasStatus, isUnknown, normalizeTrace, obj, sendAgentChat, triggerSlackAlert, type Trace } from '../api/client'
import { ChatPanel, type ChatMessage } from '../components/ChatPanel'
import { LiveObservabilityConsole, type SlackStatus, type WaterfallStage } from '../components/LiveObservabilityConsole'
import { buildSimulatedTrace, matchReplayScenario, REPLAY_SCENARIOS } from '../data/replayScenarios'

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

  // Keep timer refs cleanly cleared on unmount to avoid stray updates.
  useEffect(() => () => { timers.current.forEach(window.clearTimeout) }, [])
  const activeTrace = activeTraceId ? (traces.find(t => t.id === activeTraceId) ?? null) : null
  const setStage = (key: string, patch: Partial<WaterfallStage>) => setStages(prev => prev.map(s => (s.key === key ? { ...s, ...patch } : s)))

  /** Deduplicate Slack alerts per trace_id and dispatch via backend only in Live Mode. */
  function evaluateSlack(t: Trace, simulated: boolean, alreadySent: boolean) {
    const isCritical = hasStatus(t, /FALSE CLAIM|ROLE DRIFT|RULE VIOLATION/) || isUnknown(t)
    if (!isCritical || alertedIds.current.has(t.id)) { setSlack({ state: 'idle' }); return }
    alertedIds.current.add(t.id)
    const category = hasStatus(t, /FALSE CLAIM/) ? 'FALSE CLAIM' : hasStatus(t, /ROLE DRIFT/) ? 'ROLE DRIFT' : isUnknown(t) ? 'MISSING EVIDENCE' : 'POLICY VIOLATION'
    const severity = hasStatus(t, /FALSE CLAIM|RULE VIOLATION/) ? 'CRITICAL' : 'HIGH'
    const summary = t.reasons[0] || t.violations[0] || 'Flagged interaction requires review.'
    const ts = nowTime()
    if (simulated || alreadySent) { setSlack({ state: simulated ? 'simulated' : 'sent', category, severity, summary, timestamp: ts }); return }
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

    // Initialize consistent trace_id and mark query/agent stages active immediately.
    setInput(''); setTyping(true); setActiveTraceId(traceId); setActiveSim(isSim); setSlack({ state: 'idle' })
    setMessages(prev => [...prev, { id: `c_${traceId}`, role: 'customer', text: clean, timestamp: ts, traceId, simulated: isSim }])
    setStages(INITIAL_STAGES.map(s => (s.key === 'query' ? { ...s, status: 'pass', timestamp: ts, detail: clean } : s.key === 'agent' ? { ...s, status: 'running', timestamp: ts } : s)))

    // Replay Backup mode steps progressively through realistic stages using deterministic scenarios.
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
          onRecordTrace(simTrace); evaluateSlack(simTrace, true, false)
          setMessages(prev => [...prev, { id: `a_${traceId}`, role: 'agent', text: simTrace.response, timestamp: nowTime(), traceId, tools: simTrace.tools.map(t => ({ name: t.name, status: t.status })), simulated: true }])
          setTyping(false)
        }, 780),
      )
      return
    }

    // Live Mode calls FastAPI /chat and updates the observability console from actual response data.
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
      onRecordTrace(normalized); evaluateSlack(normalized, false, Boolean(res.slack_notified))
      setMessages(prev => [...prev, { id: `a_${traceId}`, role: 'agent', text: replyText, timestamp: nowTime(), traceId, tools: normalized.tools.map(t => ({ name: t.name, status: t.status })) }])
    } catch {
      setStage('agent', { status: 'fail', detail: 'Backend /chat unreachable' })
      setMessages(prev => [...prev, { id: `sys_${traceId}`, role: 'system', text: 'Live backend /chat endpoint is unavailable. Switch to Replay Backup mode above to run deterministic scenarios offline.', timestamp: nowTime(), traceId }])
      onNotify('Live /chat endpoint unavailable — try Replay Backup mode.', 'error')
    } finally {
      setTyping(false)
    }
  }

  return (
    <div className="space-y-4">
      <section className="relative overflow-hidden rounded-[20px] border border-[#313644] bg-[radial-gradient(ellipse_at_top_right,#252b3b_0%,#151821_55%,#0e1015_100%)] px-5 py-5 text-white shadow-[0_8px_24px_rgba(0,0,0,0.35),inset_0_1px_0_rgba(255,255,255,0.1)]">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-400/30 bg-cyan-500/10 px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-cyan-300">
              <span className="size-1.5 rounded-full bg-cyan-400" /> Unified Real-Time Evaluation
            </div>
            <h1 className="mt-2 font-display text-2xl font-semibold tracking-[-0.03em] sm:text-3xl">Live support &amp; observability demo</h1>
            <p className="mt-1 text-xs text-zinc-300">Chat with the support agent on the left while AgentScope audits truth, policy, role, and latency on the right.</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-white/15 bg-black/35 p-1" role="group" aria-label="Execution mode">
            <button type="button" onClick={() => setMode('live')} className={`flex min-h-9 items-center gap-2 rounded-lg px-3.5 text-xs font-semibold transition ${mode === 'live' ? 'metal-chrome-btn' : 'text-zinc-400 hover:text-white'}`}>
              <span className={`size-2 rounded-full ${backendOnline ? 'bg-emerald-400' : 'bg-zinc-500'}`} /> Live Mode (Groq)
            </button>
            <button type="button" onClick={() => setMode('replay')} className={`flex min-h-9 items-center gap-2 rounded-lg px-3.5 text-xs font-semibold transition ${mode === 'replay' ? 'metal-chrome-btn' : 'text-zinc-400 hover:text-white'}`}>
              <span className="size-2 rounded-full bg-amber-400" /> Replay Backup
            </button>
          </div>
        </div>
      </section>

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)]">
        <ChatPanel mode={mode} messages={messages} input={input} typing={typing} onInput={setInput} onSend={(t, id) => { void runTurn(t, id) }} onSelectTrace={setActiveTraceId} />
        <LiveObservabilityConsole traceId={activeTraceId} trace={activeTrace} isSimulated={activeSim} stages={stages} slack={slack} onMarkPass={onMarkPass} onMarkFail={onMarkFail} onReplay={onReplay} busyId={busyId} />
      </div>
    </div>
  )
}
