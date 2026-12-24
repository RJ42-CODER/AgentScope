import { asNum, fmt, formatDate, formatDuration, hasStatus, isUnknown, isVerified, pick, requiresQA, type Dict, type Trace } from '../api/client'
import { HeroBanner } from '../components/HeroBanner'
import { Icon } from '../components/Icons'
import { OverviewCards, type MetricCard } from '../components/OverviewCards'
import { OverviewCharts } from '../components/OverviewCharts'
import { StatusBadge } from '../components/StatusBadge'

type Props = {
  traces: Trace[]; metrics: Dict; isLive: boolean; replayedCount: number
  onSelect: (id: string) => void; onOpenQA: () => void; onOpenTraces: () => void; onOpenLiveDemo: () => void
}

/** Main observability overview combining KPIs, cohesive metallic charts, and incident triage shortcuts. */
export function Dashboard({ traces, metrics, isLive, replayedCount, onSelect, onOpenQA, onOpenTraces, onOpenLiveDemo }: Props) {
  // Derive fallback KPIs safely from local traces when backend /metrics is unavailable.
  let qaList: Trace[] = []
  let avgLat: number | undefined
  try {
    qaList = traces.filter(requiresQA)
    const latencies = traces.flatMap(t => (t.latency === undefined ? [] : [t.latency]))
    avgLat = latencies.length ? latencies.reduce((a, b) => a + b, 0) / latencies.length : undefined
  } catch {
    qaList = []
    avgLat = undefined
  }
  const stat = (keys: string[], fallback: number) => fmt.format(asNum(pick(isLive ? metrics : {}, ...keys)) ?? fallback)

  // Derive KPI card definitions combining backend metrics with local trace fallbacks.
  const cards: MetricCard[] = [
    { name: 'Total traces', icon: 'trace', accent: 'cyan', value: stat(['total_traces', 'total', 'count'], traces.length), note: 'Recorded interactions' },
    { name: 'Verified passes', icon: 'check', accent: 'emerald', value: stat(['verified_passes', 'verified'], traces.filter(isVerified).length), note: 'Supported by evidence' },
    { name: 'False claims', icon: 'alert', accent: 'rose', value: stat(['false_claims', 'false_claim'], traces.filter(t => hasStatus(t, /FALSE CLAIM/)).length), note: 'Reply contradicts tools' },
    { name: 'Unknown gaps', icon: 'circle', accent: 'amber', value: stat(['unknown_gaps', 'unknown'], traces.filter(isUnknown).length), note: 'Missing telemetry fields' },
    { name: 'Avg latency', icon: 'clock', accent: 'violet', value: formatDuration(asNum(pick(isLive ? metrics : {}, 'avg_latency_ms', 'average_latency_ms')) ?? avgLat), note: 'Mean execution time' },
  ]

  return (
    <div className="space-y-5">
      <HeroBanner modeLabel={isLive ? 'Live FastAPI feed' : 'Golden demo dataset'} />
      <OverviewCards cards={cards} />
      {/* Cohesive 3-chart analytics suite (Activity, Fingerprint, Latency) */}
      <OverviewCharts traces={traces} metrics={metrics} />

      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_290px]">
        {/* Compact priority feed (full trace explorer lives cleanly in the Traces tab) */}
        <section className="metal-panel rounded-[18px] p-5" aria-label="Priority diagnostic summary">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--metal-border)] pb-3.5">
            <div>
              <h2 className="font-display text-lg font-semibold">Latest Diagnostic Signals</h2>
              <p className="mt-0.5 text-xs text-[var(--metal-muted)]">High-signal interactions surfaced by the 4-pillar assessor.</p>
            </div>
            <div className="flex items-center gap-2">
              <button type="button" onClick={onOpenLiveDemo} className="rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-1.5 text-xs font-semibold hover:brightness-110">
                Test in Live Demo
              </button>
              <button type="button" onClick={onOpenTraces} className="metal-chrome-btn inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold">
                All traces ({traces.length}) <Icon name="arrow" size={13} />
              </button>
            </div>
          </div>

          <div className="mt-3 divide-y divide-[var(--metal-border)]">
            {traces.slice(0, 4).map(t => (
              <button key={t.id} type="button" onClick={() => onSelect(t.id)} className="flex w-full flex-wrap items-center justify-between gap-3 py-3 text-left transition hover:opacity-85">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-cyan-400">{t.id}</span>
                    <span className="font-mono text-[11px] text-[var(--metal-muted)]">{formatDuration(t.latency)}</span>
                  </div>
                  <p className="mt-0.5 truncate text-sm text-[var(--metal-muted)]">{t.reasons[0] || t.query || 'Verified interaction'}</p>
                </div>
                <StatusBadge value={t.qaOverride ? `QA ${t.qaOverride}` : t.overall} />
              </button>
            ))}
          </div>
        </section>

        {/* Right rail: Incident Timeline + Guardrail Impact summary */}
        <aside className="space-y-4" aria-label="Incident timeline and QA insights">
          <div className="metal-panel rounded-[18px] p-5">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Incident timeline</h2>
              <span className="font-mono text-xs font-semibold text-amber-400">{qaList.length} open</span>
            </div>
            <div className="mt-3.5 space-y-3 border-l border-[var(--metal-border)] pl-3.5">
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
            <h2 className="font-display text-xs font-semibold uppercase tracking-wider text-[var(--metal-muted)]">Guardrail impact</h2>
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
