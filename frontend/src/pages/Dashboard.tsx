import { asNum, fmt, formatDate, formatDuration, hasStatus, isUnknown, isVerified, pick, requiresQA, type Dict, type Trace } from '../api/client'
import { HeroBanner } from '../components/HeroBanner'
import { Icon } from '../components/Icons'
import { OverviewCards, type MetricCard } from '../components/OverviewCards'
import { StatusBadge } from '../components/StatusBadge'
import { TraceTable, type TraceFilter } from '../components/TraceTable'

type Props = {
  traces: Trace[]; filtered: Trace[]; metrics: Dict; isLive: boolean; replayedCount: number
  filter: TraceFilter; onFilter: (f: TraceFilter) => void; query: string; onQuery: (q: string) => void
  onSelect: (id: string) => void; onOpenQA: () => void
}

/** Main observability overview combining KPI cards, trace explorer, and incident timeline. */
export function Dashboard({ traces, filtered, metrics, isLive, replayedCount, filter, onFilter, query, onQuery, onSelect, onOpenQA }: Props) {
  const qaList = traces.filter(requiresQA)
  const latencies = traces.flatMap(t => (t.latency === undefined ? [] : [t.latency]))
  const avgLat = latencies.length ? latencies.reduce((a, b) => a + b, 0) / latencies.length : undefined
  const stat = (keys: string[], fallback: number) => fmt.format(asNum(pick(isLive ? metrics : {}, ...keys)) ?? fallback)

  const cards: MetricCard[] = [
    { name: 'Total traces', icon: 'trace', value: stat(['total_traces', 'total', 'count'], traces.length), note: 'Recorded interactions' },
    { name: 'Verified passes', icon: 'check', value: stat(['verified_passes', 'verified'], traces.filter(isVerified).length), note: 'Supported by evidence' },
    { name: 'False claims', icon: 'alert', value: stat(['false_claims', 'false_claim'], traces.filter(t => hasStatus(t, /FALSE CLAIM/)).length), note: 'Reply contradicts tools' },
    { name: 'Unknown gaps', icon: 'circle', value: stat(['unknown_gaps', 'unknown'], traces.filter(isUnknown).length), note: 'Missing telemetry fields' },
    { name: 'Avg latency', icon: 'clock', value: formatDuration(asNum(pick(isLive ? metrics : {}, 'avg_latency_ms', 'average_latency_ms')) ?? avgLat), note: 'Mean execution time' },
  ]

  return (
    <div className="space-y-5">
      <HeroBanner modeLabel={isLive ? 'Live FastAPI feed' : 'Golden demo dataset'} />
      <OverviewCards cards={cards} />

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_310px]">
        <TraceTable traces={filtered} filter={filter} onFilter={onFilter} query={query} onQuery={onQuery} onSelect={onSelect} />

        <aside className="space-y-4" aria-label="Incident timeline and QA insights">
          <div className="metal-panel rounded-[18px] p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Incident timeline</h2>
              <span className="font-mono text-xs font-semibold">{qaList.length} open</span>
            </div>
            <div className="mt-4 space-y-3 border-l border-[var(--metal-border)] pl-3.5">
              {qaList.slice(0, 4).map(item => (
                <button key={item.id} type="button" onClick={() => onSelect(item.id)} className="block w-full text-left transition hover:opacity-80">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold">{item.id}</span>
                    <span className="text-[11px] text-[var(--metal-muted)]">{formatDate(item.created)}</span>
                  </div>
                  <p className="mt-1 truncate text-xs text-[var(--metal-muted)]">{item.reasons[0] || item.query}</p>
                  <div className="mt-1.5"><StatusBadge value={item.overall} /></div>
                </button>
              ))}
              {!qaList.length && <p className="text-xs text-[var(--metal-muted)]">All monitored traces passed verification.</p>}
            </div>
          </div>

          <div className="metal-panel rounded-[18px] p-5">
            <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Guardrail impact</h2>
            <p className="mt-2 font-display text-2xl font-semibold tabular-nums">{replayedCount} replayed</p>
            <p className="mt-1 text-xs text-[var(--metal-muted)]">Traces re-evaluated with deterministic policy guardrails in this session.</p>
            <button type="button" onClick={onOpenQA} className="metal-chrome-btn mt-4 flex min-h-10 w-full items-center justify-between rounded-xl px-4 text-xs font-semibold">
              <span className="flex items-center gap-2"><Icon name="shield" size={15} /> Open Human QA Queue</span>
              <Icon name="arrow" size={15} />
            </button>
          </div>
        </aside>
      </div>
    </div>
  )
}
