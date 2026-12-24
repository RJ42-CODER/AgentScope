import { type Trace } from '../api/client'
import { EvidenceGapCard } from '../components/EvidenceGapCard'
import { StatusBadge } from '../components/StatusBadge'
import { TraceTable, type TraceFilter } from '../components/TraceTable'

type Props = {
  qaTraces: Trace[]; filtered: Trace[]; filter: TraceFilter; onFilter: (f: TraceFilter) => void
  query: string; onQuery: (q: string) => void; onSelect: (id: string) => void
  onMarkPass: (id: string) => void; onMarkFail: (id: string) => void; onReplay: (id: string) => void
  busyId: string | null
}

/** Triage queue surfacing UNKNOWN, WARN, and FAIL traces with one-click QA overrides and replay. */
export function HumanQAQueue({ qaTraces, filtered, filter, onFilter, query, onQuery, onSelect, onMarkPass, onMarkFail, onReplay, busyId }: Props) {
  return (
    <div className="space-y-5">
      <section className="metal-panel rounded-[18px] px-6 py-6 sm:px-8">
        <p className="font-mono text-xs font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)]">Human-in-the-loop triage</p>
        <h1 className="mt-1 font-display text-3xl font-semibold tracking-[-0.035em] sm:text-4xl">Human QA queue</h1>
        <p className="mt-2 max-w-[600px] text-sm text-[var(--metal-muted)]">
          Inspect UNKNOWN telemetry gaps, FALSE CLAIM failures, and ROLE DRIFT violations—then mark a verdict or apply guardrails and replay.
        </p>
      </section>

      {qaTraces.length > 0 && (
        <section className="grid gap-4 lg:grid-cols-2" aria-label="Priority QA review cards">
          {qaTraces.slice(0, 4).map(t => (
            <div key={t.id} className="metal-panel space-y-3 rounded-[18px] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button type="button" onClick={() => onSelect(t.id)} className="font-mono text-xs font-semibold underline decoration-[var(--metal-border)] underline-offset-4">
                  {t.id} — Inspect waterfall
                </button>
                <StatusBadge value={t.overall} />
              </div>
              <p className="line-clamp-2 text-sm text-[var(--metal-muted)]">{t.query || 'Query not recorded'}</p>
              <EvidenceGapCard trace={t} onMarkPass={onMarkPass} onMarkFail={onMarkFail} onReplay={onReplay} busy={busyId === t.id} />
            </div>
          ))}
        </section>
      )}

      <TraceTable
        traces={filtered}
        filter={filter}
        onFilter={onFilter}
        query={query}
        onQuery={onQuery}
        onSelect={onSelect}
        hideVerifiedFilter
        heading="All flagged & unknown traces"
        subtitle="Filtered view of interactions requiring human review or guardrail replay."
      />
    </div>
  )
}
