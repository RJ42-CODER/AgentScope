import { asText, fmt, formatDuration, pillarNames, requiresQA, type Trace } from '../api/client'
import { EvidenceGapCard } from './EvidenceGapCard'
import { Icon } from './Icons'
import { RootCauseCard } from './RootCauseCard'
import { StatusBadge } from './StatusBadge'
import { TriagePills } from './TriagePills'
import { TruthClaimDiffCard } from './TruthClaimDiffCard'

export type WaterfallStage = {
  key: string; label: string; status: 'pending' | 'running' | 'pass' | 'warn' | 'fail'
  timestamp?: string; durationMs?: number; detail?: string
}

export type SlackStatus = {
  state: 'idle' | 'sent' | 'simulated' | 'unavailable'
  category?: string; severity?: 'CRITICAL' | 'HIGH' | 'MEDIUM'; summary?: string; timestamp?: string
}

type Props = {
  traceId: string | null; trace: Trace | null; isSimulated: boolean; stages: WaterfallStage[]
  slack: SlackStatus; onMarkPass: (id: string) => void; onMarkFail: (id: string) => void
  onReplay: (id: string) => void; busyId: string | null
}

const STAGE_TONE: Record<WaterfallStage['status'], string> = {
  pending: 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]',
  running: 'border-cyan-400/50 bg-cyan-500/15 text-cyan-400 animate-pulse',
  pass: 'badge-pos',
  warn: 'badge-warn',
  fail: 'badge-neg',
}
const PILLAR_BORDER = ['border-l-cyan-400', 'border-l-emerald-400', 'border-l-violet-400', 'border-l-amber-400']
const STANDBY_CHECKS = [
  'Compares agent claims vs. real tool results.',
  'Flags missing telemetry without guessing.',
  'Detects unauthorized discounts & internal leaks.',
  'Tracks retry loops, latency & token budgets.',
]

/** Real-time AgentScope console showing progressive waterfall, 4-pillar verdicts, and Slack alerts. */
export function LiveObservabilityConsole({ traceId, trace, isSimulated, stages, slack, onMarkPass, onMarkFail, onReplay, busyId }: Props) {
  // Derive retries strictly from duplicate tool invocations without fabricating unavailable metrics.
  const retryCount = (() => {
    try { return trace ? Math.max(0, trace.tools.length - new Set(trace.tools.map(t => t.name)).size) : undefined } catch { return undefined }
  })()

  return (
    <section className="metal-panel flex h-[700px] flex-col gap-4 overflow-y-auto rounded-[20px] p-5" aria-label="AgentScope Observability Console">
      {/* Header bar displaying live trace ID and simulated vs. live execution mode */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--metal-border)] pb-3.5">
        <div className="flex items-center gap-3">
          <span className="grid size-9 place-items-center rounded-xl border border-violet-500/35 bg-violet-500/10 text-[var(--accent-violet)]">
            <Icon name="focus" size={18} />
          </span>
          <div>
            <p className="font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-[var(--metal-muted)]">AgentScope Console</p>
            <div className="mt-0.5 flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-semibold">{traceId || 'Awaiting message'}</span>
              {traceId && (
                <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${isSimulated ? 'badge-warn' : 'badge-pos'}`}>
                  {isSimulated ? 'Simulated replay' : 'Live execution'}
                </span>
              )}
            </div>
          </div>
        </div>
        {trace && <StatusBadge value={trace.qaOverride ? `QA ${trace.qaOverride}` : trace.overall} />}
      </div>

      {/* Sentiment & escalation triage summary (P0/P1/P2 + customer memory) */}
      {trace?.triage && (
        <div className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3.5 py-2.5">
          <p className="mb-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">
            Sentiment &amp; Escalation Triage
          </p>
          <TriagePills triage={trace.triage} showReason />
        </div>
      )}

      {/* Slack notification status card (webhook credentials stay strictly on the backend) */}
      {/* Theme-aware alert card using badge-neg so contrast stays crisp in light and dark modes. */}
      {slack.state !== 'idle' && (
        <div className="badge-neg rounded-xl border p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 font-mono font-semibold uppercase">
              <Icon name="alert" size={14} /> Slack Alert · {slack.severity} · {slack.category}
            </span>
            <span className="font-mono text-[11px] text-[var(--metal-muted)]">
              {slack.state === 'sent' ? 'Delivered via backend' : slack.state === 'simulated' ? 'Simulated preview (offline)' : 'Backend webhook unavailable'}
            </span>
          </div>
          <p className="mt-1 text-[var(--metal-muted)]">{slack.summary} · {slack.timestamp}</p>
        </div>
      )}

      {/* 6-stage progressive Execution Waterfall */}
      <div className="rounded-2xl border border-[var(--metal-border)] bg-[var(--metal-chart-well)] p-3.5">
        <div className="mb-2.5 flex items-center justify-between font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">
          <span>Execution Waterfall</span>
          <span className="text-[var(--accent-cyan)]">6-stage pipeline</span>
        </div>
        <div className="space-y-1.5">
          {stages.map(s => (
            <div key={s.key} className="grid grid-cols-[1fr_auto_auto] items-center gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-2 text-xs">
              <div className="min-w-0">
                <p className="font-medium">{s.label}</p>
                {s.detail && <p className="truncate font-mono text-[11px] text-[var(--metal-muted)]">{s.detail}</p>}
              </div>
              <span className="font-mono text-[11px] text-[var(--metal-muted)]">
                {s.durationMs !== undefined ? formatDuration(s.durationMs) : s.timestamp || '—'}
              </span>
              <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${STAGE_TONE[s.status]}`}>
                {s.status}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Show armed 4-pillar monitor cards before first message, or live assessment once evaluated */}
      {!trace ? (
        <div className="space-y-2.5">
          <div className="flex items-center justify-between px-0.5">
            <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Armed Guardrail Pillars</span>
            <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[var(--accent-emerald)]">
              <span className="size-1.5 rounded-full bg-[var(--accent-emerald)]" /> Ready
            </span>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            {pillarNames.map((name, idx) => (
              <div key={name} className={`rounded-xl border border-[var(--metal-border)] border-l-2 ${PILLAR_BORDER[idx]} bg-[var(--metal-elevated)] p-3`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold">{name}</span>
                  <span className="rounded-full border border-[var(--metal-border)] bg-[var(--metal-chart-well)] px-2 py-0.5 font-mono text-[10px] text-[var(--metal-muted)]">ARMED</span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--metal-muted)]">{STANDBY_CHECKS[idx]}</p>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="grid gap-2.5 sm:grid-cols-2">
            {trace.pillars.map((p, idx) => (
              <div key={pillarNames[idx]} className={`rounded-xl border border-[var(--metal-border)] border-l-2 ${PILLAR_BORDER[idx]} bg-[var(--metal-elevated)] p-3`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold">{pillarNames[idx]}</span>
                  <StatusBadge value={p.status || 'UNKNOWN'} />
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-[var(--metal-muted)]">
                  {p.reason || 'Verified within deterministic policy thresholds.'}
                </p>
              </div>
            ))}
          </div>

          {/* Complete list of backend assessment reasons kept verbatim below the 4 cards */}
          {trace.reasons.length > 0 && (
            <section className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-3" aria-label="Assessment reasons">
              <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">
                Assessment Reasons ({trace.reasons.length})
              </p>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs leading-relaxed">
                {trace.reasons.map((r, i) => <li key={i} className="break-words">{r}</li>)}
              </ul>
            </section>
          )}

          <TruthClaimDiffCard trace={trace} />

          <RootCauseCard rca={trace.rca} violations={trace.violations} />

          {(requiresQA(trace) || trace.gap.hasGaps || trace.violations.length > 0) && (
            <EvidenceGapCard trace={trace} onMarkPass={onMarkPass} onMarkFail={onMarkFail} onReplay={onReplay} busy={busyId === trace.id} />
          )}

          {/* Efficiency card strictly renders real available values or '—' */}
          <div className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-3.5">
            <div className="mb-2 flex items-center justify-between">
              <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Efficiency &amp; Telemetry</span>
              <StatusBadge value={trace.pillars[3]?.status || 'NORMAL'} />
            </div>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
              {[
                ['Latency', formatDuration(trace.latency)],
                ['Prompt', trace.tokens?.prompt !== undefined ? fmt.format(trace.tokens.prompt) : '—'],
                ['Compl.', trace.tokens?.completion !== undefined ? fmt.format(trace.tokens.completion) : '—'],
                ['Total tok', trace.tokens?.total !== undefined ? fmt.format(trace.tokens.total) : '—'],
                ['Retries', retryCount !== undefined ? String(retryCount) : '—'],
                ['Cost', trace.cost || '—'],
              ].map(([k, v]) => (
                <div key={k} className="rounded-lg border border-[var(--metal-border)] bg-[var(--metal-chart-well)] p-2">
                  <p className="font-mono text-[10px] uppercase text-[var(--metal-muted)]">{k}</p>
                  <p className="mt-0.5 font-mono text-xs font-semibold tabular-nums">{v}</p>
                </div>
              ))}
            </div>
          </div>

          {trace.tools.length > 0 && (
            <details className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-3 text-xs">
              <summary className="cursor-pointer font-mono font-semibold uppercase tracking-wide text-[var(--metal-muted)]">
                Recorded tool payloads ({trace.tools.length})
              </summary>
              <pre className="mt-2 max-h-40 overflow-auto font-mono text-[11px] whitespace-pre-wrap break-all">{asText(trace.tools)}</pre>
            </details>
          )}
        </div>
      )}
    </section>
  )
}
