import { formatDate, formatDuration, pillarNames, type Trace } from '../api/client'
import { Icon } from './Icons'
import { StatusBadge } from './StatusBadge'

export const TRACE_FILTERS = ['All traces', 'Verified', 'False claim', 'Role drift', 'Unknown'] as const
export type TraceFilter = (typeof TRACE_FILTERS)[number]

type Props = {
  traces: Trace[]; filter: TraceFilter; onFilter: (f: TraceFilter) => void
  query: string; onQuery: (q: string) => void; onSelect: (id: string) => void
  hideVerifiedFilter?: boolean; heading?: string; subtitle?: string
}

/** Filterable interaction trace table displaying 4-pillar verdict pills per row. */
export function TraceTable({ traces, filter, onFilter, query, onQuery, onSelect, hideVerifiedFilter, heading = 'Interaction traces', subtitle = 'Click any trace to inspect execution waterfall, tool evidence, and verdicts.' }: Props) {
  // Hide the Verified filter inside Human QA where only flagged/unknown cases appear.
  const filters = hideVerifiedFilter ? TRACE_FILTERS.filter(f => f !== 'Verified') : TRACE_FILTERS

  const safeSelect = (id: string) => {
    try {
      onSelect(id)
    } catch {
      // Prevent broken selection callbacks from crashing table navigation.
    }
  }

  return (
    <section className="metal-panel min-w-0 overflow-hidden rounded-[18px]" aria-label={heading}>
      <div className="flex flex-wrap items-start justify-between gap-2 px-5 pt-5 pb-4">
        <div>
          <h2 className="font-display text-xl font-semibold tracking-[-0.025em]">{heading}</h2>
          <p className="mt-1 text-sm text-[var(--metal-muted)]">{subtitle}</p>
        </div>
        <span className="rounded-full border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-1 font-mono text-xs font-medium tabular-nums">
          {traces.length} {traces.length === 1 ? 'trace' : 'traces'}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-[var(--metal-border)] px-5 py-2.5">
        <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter by verdict">
          {filters.map(item => (
            <button
              key={item}
              type="button"
              aria-pressed={filter === item}
              onClick={() => onFilter(item)}
              className={`min-h-9 rounded-lg px-3 text-xs font-semibold transition ${
                filter === item ? 'metal-chrome-btn' : 'text-[var(--metal-muted)] hover:bg-[var(--metal-elevated)]'
              }`}
            >
              {item}
            </button>
          ))}
        </div>
        <label className="flex min-h-9 min-w-0 flex-[1_1_170px] items-center gap-2 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-2.5 sm:ml-auto sm:max-w-[240px]">
          <Icon name="search" size={14} />
          <input value={query} onChange={e => onQuery(e.target.value)} aria-label="Search traces" placeholder="Search trace, session, order..." className="w-full bg-transparent text-sm outline-none placeholder:text-[var(--metal-muted)]" />
        </label>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full table-fixed text-left">
          <thead className="border-y border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]">
            <tr>
              <th className="w-[38%] py-2.5 pr-2 pl-5 font-mono text-[11px] font-medium uppercase">Trace</th>
              <th className="w-[36%] px-2 py-2.5 font-mono text-[11px] font-medium uppercase">4-Pillar Verdict Strip</th>
              <th className="w-[12%] px-2 py-2.5 font-mono text-[11px] font-medium uppercase">Latency</th>
              <th className="hidden w-[14%] px-3 py-2.5 font-mono text-[11px] font-medium uppercase sm:table-cell">Recorded</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--metal-border)]">
            {traces.map(t => (
              <tr key={t.id} onClick={() => safeSelect(t.id)} className="cursor-pointer align-top transition hover:bg-[var(--metal-elevated)]/75">
                <td className="py-3 pr-2 pl-5">
                  <button type="button" onClick={e => { e.stopPropagation(); safeSelect(t.id) }} className="flex w-full min-w-0 flex-col text-left">
                    <span className="flex flex-wrap items-center gap-1.5 font-mono text-xs font-semibold">
                      <span className="underline decoration-[var(--metal-border)] underline-offset-4">{t.id}</span>
                      {t.qaOverride && <StatusBadge value={`QA ${t.qaOverride}`} />}
                      {t.sessionId && (
                        <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 text-[10px] font-medium text-[var(--accent-cyan)]">
                          {t.sessionId}
                        </span>
                      )}
                      {t.orderId && (
                        <span className="rounded border border-violet-500/30 bg-violet-500/10 px-1.5 py-0.5 text-[10px] font-medium text-[var(--accent-violet)]">
                          #{t.orderId}
                        </span>
                      )}
                    </span>
                    <span className="mt-1 truncate text-sm text-[var(--metal-muted)]">{t.query || 'Not recorded'}</span>
                  </button>
                </td>
                <td className="px-2 py-3">
                  <div className="flex flex-wrap gap-1.5">
                    {t.pillars.some(p => p.status)
                      ? t.pillars.map((p, i) => p.status && <span key={pillarNames[i]} title={pillarNames[i]}><StatusBadge value={p.status} /></span>)
                      : <StatusBadge value={t.overall} />}
                  </div>
                </td>
                <td className="px-2 py-3 font-mono text-xs tabular-nums text-[var(--metal-muted)]">{formatDuration(t.latency)}</td>
                <td className="hidden px-3 py-3 text-xs text-[var(--metal-muted)] sm:table-cell">{formatDate(t.created)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {!traces.length && (
        <div className="flex min-h-[190px] flex-col items-center justify-center px-5 py-8 text-center">
          <div className="mb-3 grid size-11 place-items-center rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)]"><Icon name="box" size={20} /></div>
          <p className="font-display font-semibold">No matching traces</p>
          <p className="mt-1 max-w-[300px] text-sm text-[var(--metal-muted)]">Adjust the verdict filter or search query, or import new JSON/CSV logs.</p>
        </div>
      )}
    </section>
  )
}
