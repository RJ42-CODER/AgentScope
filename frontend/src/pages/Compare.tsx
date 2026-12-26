import { useEffect, useState } from 'react'
import { fmt, formatDuration, getCompare, type CompareMetrics, type CompareResponse } from '../api/client'
import { Icon } from '../components/Icons'
import { StatusBadge } from '../components/StatusBadge'

type Props = {
  isLive: boolean
  refreshTick: number
  onSelectTrace: (id: string) => void
}

type MetricSpec = {
  key: keyof CompareMetrics
  label: string
  unit: 'count' | 'pct' | 'ms' | 'tokens' | 'usd'
  higherIsBetter?: boolean
  neutral?: boolean
}

// Explicit polarity ensures improvements render green and regressions render red.
const METRIC_SPECS: MetricSpec[] = [
  { key: 'total_sessions', label: 'Total sessions', unit: 'count', neutral: true },
  { key: 'task_completion_rate', label: 'Task completion rate', unit: 'pct', higherIsBetter: true },
  { key: 'escalation_rate', label: 'Escalation rate', unit: 'pct', higherIsBetter: false },
  { key: 'tool_failure_rate', label: 'Tool failure rate', unit: 'pct', higherIsBetter: false },
  { key: 'avg_latency_ms', label: 'Avg latency', unit: 'ms', higherIsBetter: false },
  { key: 'avg_tokens', label: 'Avg tokens', unit: 'tokens', higherIsBetter: false },
  { key: 'total_tokens', label: 'Total tokens', unit: 'tokens', neutral: true },
  { key: 'estimated_cost_usd', label: 'Estimated cost', unit: 'usd', higherIsBetter: false },
]

const PAIR_BADGE: Record<string, string> = {
  IMPROVEMENT: 'badge-pos',
  REGRESSION: 'badge-neg',
  UNCHANGED: 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]',
}

/** Format a metric value, displaying an em dash instead of fabricating zeros for unknowns. */
function formatMetric(value: number | null | undefined, unit: MetricSpec['unit']): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  if (unit === 'pct') return `${fmt.format(value)}%`
  if (unit === 'ms') return formatDuration(value)
  if (unit === 'usd') return `$${value.toFixed(4)}`
  return fmt.format(value)
}

/** Format a (v2 - v1) delta with explicit sign; returns null when either side is unknown. */
function formatDelta(delta: number | null | undefined, unit: MetricSpec['unit']): string | null {
  if (delta === null || delta === undefined || !Number.isFinite(delta)) return null
  const sign = delta > 0 ? '+' : ''
  if (unit === 'pct') return `${sign}${fmt.format(delta)} pp`
  if (unit === 'ms') return `${sign}${formatDuration(Math.abs(delta)).replace(/^/, delta < 0 ? '-' : '')}`
  if (unit === 'usd') return `${delta < 0 ? '-' : sign}$${Math.abs(delta).toFixed(4)}`
  return `${sign}${fmt.format(delta)}`
}

/** Side-by-side agent version comparator displaying KPI deltas and matched-case diffs. */
export function Compare({ isLive, refreshTick, onSelectTrace }: Props) {
  const [v1, setV1] = useState<string>('')
  const [v2, setV2] = useState<string>('')
  const [data, setData] = useState<CompareResponse | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  // Fetch comparison data from FastAPI /compare whenever selections or traces change.
  useEffect(() => {
    if (!isLive) { setData(null); setError(''); return }
    const controller = new AbortController()
    setLoading(true); setError('')
    void getCompare(v1 || undefined, v2 || undefined, controller.signal)
      .then(res => {
        if (controller.signal.aborted) return
        setData(res)
        // Sync dropdown controls to backend auto-selection on initial load.
        if (!v1 && res.v1) setV1(res.v1)
        if (!v2 && res.v2) setV2(res.v2)
      })
      .catch(() => {
        if (!controller.signal.aborted) setError('Could not load version comparison from /compare.')
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [isLive, v1, v2, refreshTick])

  const versions = data?.versions ?? []
  const hasTwoVersions = versions.length >= 2 && Boolean(data?.metrics)

  return (
    <div className="space-y-5">
      <section className="metal-panel rounded-[18px] px-6 py-5 sm:px-7">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="font-mono text-xs font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)]">
              Version regression suite
            </p>
            <h1 className="mt-1 font-display text-3xl font-semibold tracking-[-0.03em]">
              Compare agent versions
            </h1>
            <p className="mt-1.5 text-sm text-[var(--metal-muted)]">
              Side-by-side KPI deltas and matched-case transitions across baseline and candidate releases.
            </p>
          </div>
          {versions.length >= 2 && (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1 font-mono text-[11px] uppercase tracking-wider text-[var(--metal-muted)]">
                Baseline Version
                <select
                  value={v1}
                  onChange={e => setV1(e.target.value)}
                  className="min-h-10 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 font-sans text-sm font-medium text-[var(--metal-ink)] outline-none focus:ring-2 focus:ring-zinc-500"
                >
                  {versions.map(ver => <option key={ver} value={ver}>{ver}</option>)}
                </select>
              </label>
              <label className="flex flex-col gap-1 font-mono text-[11px] uppercase tracking-wider text-[var(--metal-muted)]">
                Candidate Version
                <select
                  value={v2}
                  onChange={e => setV2(e.target.value)}
                  className="min-h-10 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 font-sans text-sm font-medium text-[var(--metal-ink)] outline-none focus:ring-2 focus:ring-zinc-500"
                >
                  {versions.map(ver => <option key={ver} value={ver}>{ver}</option>)}
                </select>
              </label>
            </div>
          )}
        </div>
      </section>

      {error && (
        <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-400">
          {error}
        </p>
      )}

      {!isLive && (
        <section className="metal-panel flex min-h-[220px] flex-col items-center justify-center rounded-[18px] px-6 py-10 text-center">
          <div className="mb-3 grid size-12 place-items-center rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)]">
            <Icon name="focus" size={22} />
          </div>
          <h2 className="font-display text-lg font-semibold">Connect the FastAPI backend to compare versions</h2>
          <p className="mt-1.5 max-w-md text-sm text-[var(--metal-muted)]">
            Start FastAPI on port 8000 and upload traces containing at least two distinct <code className="font-mono text-xs">agent_version</code> values.
          </p>
        </section>
      )}

      {isLive && !loading && !hasTwoVersions && (
        <section className="metal-panel flex min-h-[220px] flex-col items-center justify-center rounded-[18px] px-6 py-10 text-center">
          <div className="mb-3 grid size-12 place-items-center rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)]">
            <Icon name="box" size={22} />
          </div>
          <h2 className="font-display text-lg font-semibold">Need at least two agent versions</h2>
          <p className="mt-1.5 max-w-md text-sm text-[var(--metal-muted)]">
            Uploading traces with two distinct <code className="font-mono text-xs">agent_version</code> values enables side-by-side comparison.
            {versions.length === 1 ? ` Currently found only: ${versions[0]}.` : ' No versions recorded yet.'}
          </p>
        </section>
      )}

      {isLive && hasTwoVersions && data?.metrics && data.deltas && (
        <>
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Version metric deltas">
            {METRIC_SPECS.map(spec => {
              const m1Val = data.metrics!.v1[spec.key]
              const m2Val = data.metrics!.v2[spec.key]
              const delta = data.deltas![spec.key]
              const deltaText = formatDelta(delta, spec.unit)
              const tone = (() => {
                if (delta === null || delta === 0 || spec.neutral) return 'text-[var(--metal-muted)] border-[var(--metal-border)] bg-[var(--metal-elevated)]'
                const improved = spec.higherIsBetter ? delta > 0 : delta < 0
                return improved ? 'badge-pos' : 'badge-neg'
              })()
              return (
                <article key={spec.key} className="metal-panel rounded-2xl p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--metal-muted)]">{spec.label}</p>
                    {deltaText && (
                      <span className={`rounded-full border px-2 py-0.5 font-mono text-[11px] font-semibold ${tone}`}>
                        {deltaText}
                      </span>
                    )}
                  </div>
                  <div className="mt-3 flex items-baseline justify-between gap-3">
                    <div>
                      <p className="font-mono text-[10px] uppercase text-[var(--metal-muted)]">{data.v1}</p>
                      <p className="font-display text-lg font-semibold tabular-nums text-[var(--metal-muted)]">{formatMetric(m1Val, spec.unit)}</p>
                    </div>
                    <Icon name="arrow" size={14} />
                    <div className="text-right">
                      <p className="font-mono text-[10px] uppercase text-[var(--metal-muted)]">{data.v2}</p>
                      <p className="font-display text-lg font-semibold tabular-nums">{formatMetric(m2Val, spec.unit)}</p>
                    </div>
                  </div>
                </article>
              )
            })}
          </section>

          <section className="metal-panel overflow-hidden rounded-[18px]" aria-label="Matched cases">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--metal-border)] px-5 py-4">
              <div>
                <h2 className="font-display text-xl font-semibold tracking-[-0.025em]">Matched cases</h2>
                <p className="mt-0.5 text-sm text-[var(--metal-muted)]">
                  Aligned by <code className="font-mono text-xs">case_id</code> (or normalized <code className="font-mono text-xs">user_query</code> fallback).
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                <span className="badge-pos rounded-full border px-2.5 py-0.5">Improved: {data.summary.improvements}</span>
                <span className="badge-neg rounded-full border px-2.5 py-0.5">Regressed: {data.summary.regressions}</span>
                <span className="rounded-full border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-2.5 py-0.5 text-[var(--metal-muted)]">Unchanged: {data.summary.unchanged}</span>
              </div>
            </div>

            {data.matched_cases.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="border-b border-[var(--metal-border)] bg-[var(--metal-elevated)] font-mono text-[11px] uppercase text-[var(--metal-muted)]">
                    <tr>
                      <th className="py-2.5 pr-3 pl-5">Case ID</th>
                      <th className="px-3 py-2.5">{data.v1} Verdict</th>
                      <th className="px-3 py-2.5">{data.v2} Verdict</th>
                      <th className="px-5 py-2.5 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--metal-border)] text-sm">
                    {data.matched_cases.map(row => (
                      <tr key={row.case_id} className="hover:bg-[var(--metal-elevated)]/70">
                        <td className="py-3 pr-3 pl-5">
                          <span className="font-mono text-xs font-semibold">{row.case_id}</span>
                          {row.match_source === 'user_query' && (
                            <span className="ml-2 rounded border border-[var(--metal-border)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--metal-muted)]">query match</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <button type="button" onClick={() => onSelectTrace(row.v1_trace_id)} className="inline-flex items-center gap-2 hover:underline">
                            <StatusBadge value={row.v1_verdict} />
                            <span className="font-mono text-[11px] text-[var(--metal-muted)]">{row.v1_trace_id}</span>
                          </button>
                        </td>
                        <td className="px-3 py-3">
                          <button type="button" onClick={() => onSelectTrace(row.v2_trace_id)} className="inline-flex items-center gap-2 hover:underline">
                            <StatusBadge value={row.v2_verdict} />
                            <span className="font-mono text-[11px] text-[var(--metal-muted)]">{row.v2_trace_id}</span>
                          </button>
                        </td>
                        <td className="px-5 py-3 text-right">
                          <span className={`inline-flex rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold uppercase ${PAIR_BADGE[row.status] ?? PAIR_BADGE.UNCHANGED}`}>
                            {row.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="px-5 py-8 text-center text-sm text-[var(--metal-muted)]">
                No overlapping <code className="font-mono text-xs">case_id</code> or <code className="font-mono text-xs">user_query</code> pairs between {data.v1} and {data.v2}.
              </p>
            )}
          </section>
        </>
      )}
    </div>
  )
}
