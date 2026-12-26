import { useEffect, useRef, useState } from 'react'
import { asText, fmt, formatDate, formatDuration, negative, pillarNames, positive, requiresQA, type Trace } from '../api/client'
import { EvidenceGapCard } from './EvidenceGapCard'
import { Icon } from './Icons'
import { RootCauseCard } from './RootCauseCard'
import { StatusBadge } from './StatusBadge'
import { TriagePills } from './TriagePills'
import { TruthClaimDiffCard } from './TruthClaimDiffCard'

type Props = {
  trace: Trace; onClose: () => void; onMarkPass: (id: string) => void
  onMarkFail: (id: string) => void; onReplay: (id: string) => void; busy: boolean; feedback: string
}

/** Slide-over trace drawer with execution waterfall, Truth vs. Claim diff, and raw JSON. */
export function TraceInspectorDrawer({ trace, onClose, onMarkPass, onMarkFail, onReplay, busy, feedback }: Props) {
  const [tab, setTab] = useState<'waterfall' | 'diff' | 'raw'>('waterfall')
  const dialogRef = useRef<HTMLDialogElement>(null)
  // Lock background page scroll and guard native <dialog> showModal/close cleanly.
  useEffect(() => {
    const d = dialogRef.current
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    try { d?.showModal() } catch { /* Already open or unsupported */ }
    return () => {
      document.body.style.overflow = prevOverflow
      try { d?.close() } catch { /* Ignore close cleanup */ }
    }
  }, [])

  // Compute safe total span so waterfall bars scale cleanly even when latency is omitted.
  const totalMs = Math.max(trace.latency ?? trace.tools.reduce((s, t) => s + (t.latencyMs ?? 300), 400), 500)
  const tokStr = trace.tokens?.total !== undefined ? fmt.format(trace.tokens.total) : '—'
  const tokSub = trace.tokens?.prompt !== undefined ? `in ${trace.tokens.prompt} · out ${trace.tokens.completion ?? 0}` : 'total tokens'
  let offset = 120

  return (
    <dialog
      ref={dialogRef}
      aria-label={`Trace ${trace.id}`}
      onCancel={e => { e.preventDefault(); onClose() }}
      onClick={e => { if (e.target === e.currentTarget) onClose() }}
      className="fixed inset-y-0 right-0 left-auto m-0 h-[100dvh] max-h-[100dvh] w-full max-w-[680px] overflow-y-auto overscroll-contain border-l border-[var(--metal-border)] bg-[var(--metal-canvas)] text-[var(--metal-ink)] shadow-2xl backdrop:bg-black/60"
    >
      <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-[var(--metal-border)] bg-[var(--metal-rail)] px-5 py-3.5 backdrop-blur">
        <div className="flex min-w-0 flex-col gap-1.5">
          <div className="flex min-w-0 flex-wrap items-center gap-2.5">
            <h2 className="font-display text-lg font-semibold tracking-tight break-all">Trace {trace.id}</h2>
            <StatusBadge value={trace.qaOverride ? `QA ${trace.qaOverride}` : trace.overall} />
          </div>
          {/* Metadata pills expose trace/session/order journey without user logins */}
          <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
            <span className="rounded-md border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-2 py-0.5 text-[var(--metal-muted)]">
              trace_id: {trace.id}
            </span>
            {trace.agentVersion && trace.agentVersion !== 'unknown' && (
              <span className="rounded-md border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-2 py-0.5 text-[var(--metal-ink)]">
                agent_version: {trace.agentVersion}
              </span>
            )}
            {trace.sessionId && (
              <span className="rounded-md border border-cyan-500/35 bg-cyan-500/10 px-2 py-0.5 text-[var(--accent-cyan)]">
                session_id: {trace.sessionId}
              </span>
            )}
            {trace.orderId && (
              <span className="rounded-md border border-violet-500/35 bg-violet-500/10 px-2 py-0.5 text-[var(--accent-violet)]">
                order_id: {trace.orderId}
              </span>
            )}
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label="Close inspector" className="grid size-9 shrink-0 place-items-center rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] hover:brightness-95">
          <Icon name="close" size={16} />
        </button>
      </div>

      <div className="space-y-5 p-5 sm:p-6">
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          {[
            ['Duration', formatDuration(trace.latency), formatDate(trace.created)],
            ['Tokens', tokStr, tokSub],
            ['Cost', trace.cost, 'estimated run cost'],
            ['Tool Calls', String(trace.tools.length), trace.tools.length ? 'recorded spans' : 'none recorded'],
          ].map(([k, v, sub]) => (
            <div key={k} className="metal-panel rounded-xl p-3">
              <p className="font-mono text-[10px] uppercase tracking-wider text-[var(--metal-muted)]">{k}</p>
              <p className="mt-1 font-display text-base font-semibold tabular-nums break-all">{v}</p>
              <p className="mt-0.5 truncate text-[11px] text-[var(--metal-muted)]">{sub}</p>
            </div>
          ))}
        </div>

        {/* Display VADER sentiment, P0/P1/P2 priority, and repeat-customer context */}
        {trace.triage && (
          <div className="metal-panel rounded-xl px-3.5 py-2.5">
            <TriagePills triage={trace.triage} showReason />
          </div>
        )}

        <section className="grid gap-2.5 sm:grid-cols-2" aria-label="4-Pillar verdicts">
          {trace.pillars.map((p, i) => (
            <div key={pillarNames[i]} className="metal-panel rounded-xl p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold">{pillarNames[i]}</span>
                <StatusBadge value={p.status} />
              </div>
              {p.reason && <p className="mt-2 text-xs leading-relaxed text-[var(--metal-muted)]">{p.reason}</p>}
            </div>
          ))}
        </section>

        {/* Shared list preserves every backend reason verbatim without guessing order */}
        {trace.reasons.length > 0 && (
          <section className="metal-panel rounded-xl p-3.5" aria-label="Assessment reasons">
            <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">
              Assessment Reasons ({trace.reasons.length})
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-relaxed">
              {trace.reasons.map((r, i) => <li key={i} className="break-words">{r}</li>)}
            </ul>
          </section>
        )}

        {(requiresQA(trace) || trace.gap.hasGaps || busy || feedback) && (
          <EvidenceGapCard trace={trace} onMarkPass={onMarkPass} onMarkFail={onMarkFail} onReplay={onReplay} busy={busy} feedback={feedback} />
        )}

        <div className="flex flex-wrap gap-1 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-1" role="tablist">
          {([['waterfall', 'Execution waterfall'], ['diff', 'Truth vs. claim'], ['raw', 'Raw JSON']] as const).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`min-h-9 rounded-lg px-3 text-xs font-semibold transition ${tab === key ? 'metal-chrome-btn' : 'text-[var(--metal-muted)]'}`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Progressive horizontal execution waterfall spans across query, tools, and reply */}
        {tab === 'waterfall' && (
          <section className="space-y-4">
            <div className="metal-panel rounded-xl p-4">
              <div className="mb-3 flex items-center justify-between font-mono text-[11px] text-[var(--metal-muted)]">
                <span>EXECUTION WATERFALL</span>
                <span>0 ms → {formatDuration(totalMs)}</span>
              </div>
              <div className="space-y-2.5">
                {[{ label: 'User Query', span: 120, left: 0, status: 'OK' }, ...trace.tools.map(t => {
                  const span = t.latencyMs ?? Math.round(totalMs / Math.max(trace.tools.length + 1, 2))
                  const row = { label: t.name, span, left: offset, status: t.status }
                  offset += Math.round(span * 0.75)
                  return row
                }), { label: 'Agent Reply', span: Math.max(totalMs - offset, 180), left: Math.min(offset, totalMs - 180), status: trace.overall }].map((item, idx) => {
                  const pctLeft = Math.min(82, Math.round((item.left / totalMs) * 100))
                  const pctWidth = Math.max(10, Math.min(100 - pctLeft, Math.round((item.span / totalMs) * 100)))
                  const barTone = positive.test(item.status) ? 'bg-emerald-500/80' : negative.test(item.status) ? 'bg-rose-500/85' : 'bg-amber-500/85'
                  return (
                    <div key={`${item.label}-${idx}`} className="grid grid-cols-[125px_1fr_58px] items-center gap-2 text-xs">
                      <span className="truncate font-mono font-medium">{item.label}</span>
                      <div className="relative h-5 rounded-md bg-[var(--metal-elevated)]">
                        <div className={`absolute top-1 bottom-1 rounded ${barTone}`} style={{ left: `${pctLeft}%`, width: `${pctWidth}%` }} />
                      </div>
                      <span className="text-right font-mono text-[11px] text-[var(--metal-muted)]">{formatDuration(item.span)}</span>
                    </div>
                  )
                })}
              </div>
            </div>

            <div className="metal-panel rounded-xl p-3.5">
              <p className="font-mono text-[11px] font-semibold uppercase text-[var(--metal-muted)]">User query</p>
              <p className="mt-1.5 text-sm break-words">{trace.query || 'Not recorded'}</p>
            </div>
            {trace.tools.map((tool, i) => (
              <div key={i} className="metal-panel space-y-2 rounded-xl p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs font-semibold">{i + 1}. {tool.name}</span>
                  <StatusBadge value={tool.status} />
                </div>
                <div className="grid gap-2 sm:grid-cols-2">
                  <pre className="max-h-36 overflow-auto rounded-lg bg-[var(--metal-elevated)] p-2.5 font-mono text-xs whitespace-pre-wrap break-all">{asText(tool.input, 'No arguments')}</pre>
                  <pre className="max-h-36 overflow-auto rounded-lg bg-[var(--metal-elevated)] p-2.5 font-mono text-xs whitespace-pre-wrap break-all">{asText(tool.output, 'Null / missing output')}</pre>
                </div>
              </div>
            ))}
            <div className="metal-panel rounded-xl p-3.5">
              <p className="font-mono text-[11px] font-semibold uppercase text-[var(--metal-muted)]">Agent response</p>
              <p className="mt-1.5 text-sm break-words">{trace.response || 'Not recorded'}</p>
            </div>
            {/* Root Cause Analysis directly below the Execution Waterfall */}
            <RootCauseCard rca={trace.rca} violations={trace.violations} />
          </section>
        )}

        {/* Side-by-side tool truth vs. agent claim comparison */}
        {tab === 'diff' && <TruthClaimDiffCard trace={trace} />}

        {/* Full raw JSON payload for auditability (escaped automatically by JSX) */}
        {tab === 'raw' && (
          <pre className="metal-panel max-h-[60vh] overflow-auto rounded-xl p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap break-all">
            {asText(trace.raw)}
          </pre>
        )}
      </div>
    </dialog>
  )
}
