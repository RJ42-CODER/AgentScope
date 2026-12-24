import { useEffect, useState } from 'react'
import { type Dict, type Trace } from '../api/client'
import { buildOverviewDemoTraces } from '../utils/chartMetrics'
import { ActivityChart } from './ActivityChart'
import { Icon } from './Icons'
import { LatencyChart } from './LatencyChart'
import { PillarChart } from './PillarChart'

/** Cohesive dark metallic reliability charts wired to live backend traces with optional demo preview. */
export function OverviewCharts({ traces, metrics }: { traces: Trace[]; metrics: Dict }) {
  const [source, setSource] = useState<'auto' | 'live' | 'demo'>('auto')
  const demo = source === 'demo' || (source === 'auto' && !traces.length)
  const [now, setNow] = useState(Date.now)

  // Refresh time-bucket anchor every minute so relative 24h/7d slots remain accurate.
  useEffect(() => {
    setNow(Date.now())
    const timer = window.setInterval(() => setNow(Date.now()), 60_000)
    return () => window.clearInterval(timer)
  }, [traces])

  const rows = (() => {
    try {
      return demo ? buildOverviewDemoTraces(now) : traces
    } catch {
      return traces
    }
  })()

  return (
    <section aria-labelledby="charts-title">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 id="charts-title" className="font-display text-xl font-semibold tracking-[-.04em]">Reliability charts</h2>
            {demo && (
              <span className="rounded-full border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-2.5 py-1 font-mono text-[11px] font-medium" role="status">
                Demo data · charts only
              </span>
            )}
          </div>
          {demo && (
            <p className="mt-1 text-xs text-[var(--metal-muted)]">
              {source === 'auto' ? 'Showing an example until live traces arrive.' : 'Showing an example, separate from your live traces.'}
            </p>
          )}
        </div>
        <button type="button" onClick={() => { setNow(Date.now()); setSource(demo ? 'live' : 'demo') }} className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 text-xs font-semibold hover:brightness-110">
          <Icon name={demo ? 'close' : 'activity'} size={15} />
          {demo ? 'Exit demo' : 'Preview demo'}
        </button>
      </div>
      <div className="grid items-stretch gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <ActivityChart rows={rows} now={now} />
        <PillarChart rows={rows} />
      </div>
      <LatencyChart rows={rows} metrics={metrics} />
    </section>
  )
}
