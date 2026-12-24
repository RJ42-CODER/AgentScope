import { useState } from 'react'
import { asNum, formatDuration, pick, type Dict, type Trace } from '../api/client'
import { buildLatencyBins } from '../utils/chartMetrics'
import { Icon } from './Icons'

type Props = { rows: Trace[] | null; metrics: Dict }

/** Performance histogram card matching the cohesive dark metallic reference design. */
export function LatencyChart({ rows, metrics }: Props) {
  const [qaOnly, setQAOnly] = useState(false)
  // Bin measured latencies into 8 histogram columns and compute P50 / P95.
  const { latencies, p50: calcP50, p95: calcP95, counts, limit, step, peak } = buildLatencyBins(rows, qaOnly)
  // Prefer backend /metrics percentiles when available in All-traces scope; fall back cleanly.
  const [p50, p95] = (() => {
    try {
      return [
        !qaOnly ? (asNum(pick(metrics, 'p50_latency_ms', 'typical_latency_ms')) ?? calcP50) : calcP50,
        !qaOnly ? (asNum(pick(metrics, 'p95_latency_ms', 'slow_tail_ms')) ?? calcP95) : calcP95,
      ]
    } catch {
      return [calcP50, calcP95]
    }
  })()

  return (
    <figure aria-labelledby="latency-title" className="metal-panel mt-4 min-w-0 overflow-hidden rounded-[18px]">
      <div className="grid lg:grid-cols-[minmax(260px,1fr)_minmax(0,2fr)]">
        <div className="p-4 sm:p-5 lg:border-r lg:border-[var(--metal-border)]">
          <div className="flex items-center gap-2 font-mono text-[12px] font-medium tracking-[.105em] uppercase text-[var(--metal-muted)]">
            <Icon name="clock" size={15} /> Performance
          </div>
          <h2 id="latency-title" className="mt-1 font-display text-[22px] font-semibold tracking-[-.04em]">
            Latency spectrum
          </h2>
          <p className="mt-1 text-sm text-[var(--metal-muted)]">
            See how typical traces compare with the slowest ones.
          </p>
          <dl className="mt-4 grid grid-cols-2 gap-2">
            {[{ title: 'Typical · P50', value: p50 }, { title: 'Slow tail · P95', value: p95 }].map(({ title, value }) => (
              <div key={title} className="rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-3">
                <dt className="text-xs text-[var(--metal-muted)]">{title}</dt>
                <dd className="mt-1 font-mono text-xl font-medium tracking-[-.05em] tabular-nums">{formatDuration(value)}</dd>
              </div>
            ))}
          </dl>
        </div>

        <div className="min-w-0 border-t border-[var(--metal-border)] bg-[var(--metal-chart-well)] p-4 sm:p-5 lg:border-t-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium text-[var(--metal-muted)]">
              {latencies.length} measured {latencies.length === 1 ? 'trace' : 'traces'}
            </p>
            <div className="inline-flex flex-wrap gap-0.5 rounded-[10px] border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-0.5" role="group" aria-label="Latency trace scope">
              {[{ title: 'All traces', value: false }, { title: 'Needs QA', value: true }].map(option => (
                <button
                  key={option.title}
                  type="button"
                  onClick={() => setQAOnly(option.value)}
                  aria-pressed={qaOnly === option.value}
                  className={`min-h-10 rounded-lg px-3 text-xs font-semibold transition ${
                    qaOnly === option.value ? 'metal-chrome-btn' : 'text-[var(--metal-muted)] hover:text-[var(--metal-ink)]'
                  }`}
                >
                  {option.title}
                </button>
              ))}
            </div>
          </div>

          {/* 8-column brushed-chrome latency histogram */}
          <div className="mt-3" aria-hidden="true">
            <div className="relative grid h-24 grid-cols-8 items-end gap-1.5 overflow-hidden rounded-t-xl border-x border-t border-[var(--metal-border)] bg-[repeating-linear-gradient(to_top,rgba(148,163,184,0.14)_0px,rgba(148,163,184,0.14)_1px,transparent_1px,transparent_24px)] px-2 sm:gap-3 sm:px-3">
              {counts.map((count, index) => (
                <div key={index} className="relative flex h-full items-end justify-center border-x border-[var(--metal-border)]/45">
                  {count > 0 && (
                    <span
                      className="relative block w-full max-w-14 rounded-t-md border border-[#61697a] bg-[linear-gradient(105deg,#262a33_0%,#737c8e_45%,#414957_73%,#343945_100%)] shadow-[inset_0_1px_0_#ffffff55]"
                      style={{ height: `${(count / peak) * 94}%` }}
                    >
                      <span className="absolute inset-x-1 top-1 border-t border-white/35" />
                    </span>
                  )}
                </div>
              ))}
            </div>
            <div className="flex justify-between gap-1 border-t border-[var(--metal-border)] pt-2 font-mono text-[12px] text-[var(--metal-muted)]">
              {latencies.length > 0 ? (
                <>
                  <span>0 ms</span>
                  <span>{formatDuration(limit / 2)}</span>
                  <span>{formatDuration(limit)}</span>
                </>
              ) : (
                <span>No latency recorded for this selection.</span>
              )}
            </div>
          </div>

          {/* Accessible screen-reader breakdown of bin ranges */}
          {latencies.length ? (
            <ul className="sr-only" aria-label="Latency histogram counts">
              {counts.map((count, i) => (
                <li key={i}>{formatDuration(i * step)} to {formatDuration((i + 1) * step)}: {count} traces</li>
              ))}
            </ul>
          ) : (
            <p className="sr-only">No latency recorded for this selection.</p>
          )}
        </div>
      </div>

      <figcaption className="border-t border-[var(--metal-border)] px-4 py-3 text-xs text-[var(--metal-muted)] sm:px-5">
        P50 and P95 are the times within which 50% and 95% of measured traces finished. Missing timings are excluded.
      </figcaption>
    </figure>
  )
}
