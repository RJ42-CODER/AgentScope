import { useState } from 'react'
import { formatDate, formatDuration, hasStatus, isUnknown, pillarNames, type Trace } from '../api/client'
import { EvidenceGapCard } from '../components/EvidenceGapCard'
import { Icon } from '../components/Icons'
import { StatusBadge } from '../components/StatusBadge'
import { TriagePills } from '../components/TriagePills'

type Props = {
  qaTraces: Trace[]; reviewedTraces: Trace[]; onSelect: (id: string) => void
  onMarkPass: (id: string) => void; onMarkFail: (id: string) => void; onReplay: (id: string) => void
  busyId: string | null
}

const QA_CATEGORIES = ['All flagged', 'False claim', 'Role drift', 'Missing evidence', 'Loop / latency'] as const
type QACategory = (typeof QA_CATEGORIES)[number]

/** Dedicated Human QA triage queue showing only flagged/unknown traces requiring review. */
export function HumanQAQueue({ qaTraces, reviewedTraces, onSelect, onMarkPass, onMarkFail, onReplay, busyId }: Props) {
  const [category, setCategory] = useState<QACategory>('All flagged')
  const [query, setQuery] = useState('')

  // Match flagged traces by failure category and search term without duplicating the Traces table.
  const visible = (() => {
    try {
      const q = query.trim().toLowerCase()
      return qaTraces.filter(t => {
        const catOk =
          category === 'All flagged' ||
          (category === 'False claim' && hasStatus(t, /FALSE CLAIM/)) ||
          (category === 'Role drift' && hasStatus(t, /ROLE DRIFT|TONE MISMATCH/)) ||
          (category === 'Missing evidence' && isUnknown(t)) ||
          (category === 'Loop / latency' && hasStatus(t, /LOOP|SPIKE|LATENCY|INCOMPLETE/))
        const textOk = !q || [t.id, t.query, t.response, t.overall, ...t.reasons].some(v => v.toLowerCase().includes(q))
        return catOk && textOk
      })
    } catch {
      return qaTraces
    }
  })()

  return (
    <div className="space-y-5">
      <section className="metal-panel flex flex-wrap items-center justify-between gap-4 rounded-[18px] px-6 py-5 sm:px-7">
        <div>
          <p className="font-mono text-xs font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)]">Human-in-the-loop triage</p>
          <h1 className="mt-1 font-display text-3xl font-semibold tracking-[-0.03em]">Human QA queue</h1>
          <p className="mt-1.5 max-w-[600px] text-sm text-[var(--metal-muted)]">
            Showing only flagged failures and UNKNOWN telemetry gaps needing human review or guardrail replay.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-4 py-2 text-center">
            <p className="font-mono text-[10px] uppercase text-[var(--metal-muted)]">Pending QA</p>
            <p className="font-display text-xl font-semibold tabular-nums">{qaTraces.length}</p>
          </div>
          <div className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-4 py-2 text-center">
            <p className="font-mono text-[10px] uppercase text-[var(--metal-muted)]">Cleared</p>
            <p className="font-display text-xl font-semibold tabular-nums">{reviewedTraces.length}</p>
          </div>
        </div>
      </section>

      {/* Triage filter toolbar */}
      <div className="metal-panel flex flex-wrap items-center gap-2 rounded-2xl px-4 py-3">
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter QA queue">
          {QA_CATEGORIES.map(c => (
            <button key={c} type="button" onClick={() => setCategory(c)} className={`min-h-9 rounded-lg px-3 text-xs font-semibold transition ${category === c ? 'metal-chrome-btn' : 'text-[var(--metal-muted)] hover:bg-[var(--metal-elevated)]'}`}>
              {c}
            </button>
          ))}
        </div>
        <label className="flex min-h-9 min-w-0 flex-[1_1_180px] items-center gap-2 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-2.5 sm:ml-auto sm:max-w-[250px]">
          <Icon name="search" size={14} />
          <input value={query} onChange={e => setQuery(e.target.value)} aria-label="Search flagged traces" placeholder="Filter queue..." className="w-full bg-transparent text-sm outline-none placeholder:text-[var(--metal-muted)]" />
        </label>
      </div>

      {/* Dedicated triage cards — each flagged trace appears once with full context + actions */}
      {visible.length > 0 ? (
        <section className="grid gap-4 lg:grid-cols-2" aria-label="Flagged traces awaiting human QA">
          {visible.map(t => (
            <article key={t.id} className="metal-panel flex flex-col gap-3 rounded-[18px] p-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--metal-border)] pb-3">
                <button type="button" onClick={() => onSelect(t.id)} className="font-mono text-xs font-semibold underline decoration-[var(--metal-border)] underline-offset-4 hover:opacity-80">
                  {t.id} · Inspect waterfall &amp; diff
                </button>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[11px] text-[var(--metal-muted)]">{formatDuration(t.latency)} · {formatDate(t.created)}</span>
                  <StatusBadge value={t.overall} />
                </div>
              </div>

              <div className="space-y-1 text-sm">
                <p><span className="font-mono text-[11px] uppercase text-[var(--metal-muted)]">Query:</span> {t.query || 'Not recorded'}</p>
                <p className="line-clamp-2 text-[var(--metal-muted)]"><span className="font-mono text-[11px] uppercase">Reply:</span> {t.response || 'Not recorded'}</p>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {t.pillars.map((p, i) => p.status && <span key={pillarNames[i]} title={pillarNames[i]}><StatusBadge value={p.status} /></span>)}
              </div>

              <TriagePills triage={t.triage} showReason />

              <EvidenceGapCard trace={t} onMarkPass={onMarkPass} onMarkFail={onMarkFail} onReplay={onReplay} busy={busyId === t.id} />
            </article>
          ))}
        </section>
      ) : (
        <section className="metal-panel flex min-h-[210px] flex-col items-center justify-center rounded-[18px] p-8 text-center">
          <Icon name="check" size={26} />
          <h2 className="mt-2 font-display text-lg font-semibold">Queue clear for this filter</h2>
          <p className="mt-1 max-w-[340px] text-sm text-[var(--metal-muted)]">
            No pending flagged or unknown traces match right now. Check the Traces tab to view all verified interactions.
          </p>
        </section>
      )}

      {reviewedTraces.length > 0 && (
        <section className="metal-panel rounded-[18px] p-4" aria-label="Reviewed in this session">
          <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Cleared in this session ({reviewedTraces.length})</p>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {reviewedTraces.map(r => (
              <button key={r.id} type="button" onClick={() => onSelect(r.id)} className="inline-flex items-center gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-1.5 font-mono text-xs hover:brightness-110">
                <span>{r.id}</span>
                <StatusBadge value={`QA ${r.qaOverride}`} />
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
