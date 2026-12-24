import { hasStatus, isUnknown, type Trace } from '../api/client'
import { buildPillarRings } from '../utils/chartMetrics'
import { Icon } from './Icons'

const RING_COLORS = ['#f1f3f8', '#c2c9d5', '#a4aebf', '#8794ab']

/** Concentric orbital assessment rings paired with composite reliability and active policy triggers. */
export function PillarChart({ rows }: { rows: Trace[] | null }) {
  const values = buildPillarRings(rows)
  const hasVerdicts = values.some(v => v.recorded > 0)

  // Compute aggregate pass rate and active policy triggers to surface actionable governance context.
  const summary = (() => {
    try {
      const totalChecks = values.reduce((s, v) => s + v.recorded, 0)
      const totalPassed = values.reduce((s, v) => s + v.passes, 0)
      const compositePct = totalChecks ? Math.round((100 * totalPassed) / totalChecks) : 0
      const list = rows ?? []
      const triggers = [
        { label: 'refund_policy', count: list.filter(t => hasStatus(t, /FALSE CLAIM/)).length },
        { label: 'role_drift', count: list.filter(t => hasStatus(t, /ROLE DRIFT|TONE MISMATCH/)).length },
        { label: 'evidence_gap', count: list.filter(isUnknown).length },
        { label: 'efficiency_cap', count: list.filter(t => hasStatus(t, /LOOP|SPIKE|HIGH LATENCY/)).length },
      ].filter(x => x.count > 0)
      return { totalChecks, totalPassed, compositePct, triggers }
    } catch {
      return { totalChecks: 0, totalPassed: 0, compositePct: 0, triggers: [] as { label: string; count: number }[] }
    }
  })()

  return (
    <figure aria-labelledby="pillar-title" className="relative isolate flex min-w-0 flex-col justify-between overflow-hidden rounded-[18px] border border-[#383c46] bg-[radial-gradient(ellipse_at_7%_100%,#363b49_0%,#242730_38%,#1a1c22_80%)] p-4 text-white shadow-[0_4px_9px_#16182016,inset_0_1px_0_#ffffff20] sm:p-5">
      <div>
        <p className="font-mono text-[12px] font-medium tracking-[.105em] uppercase text-[#cbd0db]">Four-pillar assessment</p>
        <h2 id="pillar-title" className="mt-1 font-display text-[22px] leading-tight font-semibold tracking-[-.04em]">Verdict fingerprint</h2>
        <p className="mt-2 text-sm text-[#d8dce5]">Pass share for each recorded pillar verdict.</p>

        <div className="mt-4 grid items-center gap-x-4 gap-y-1 sm:grid-cols-[153px_minmax(0,1fr)]">
          <div className="relative mx-auto size-[153px]">
            <svg aria-hidden="true" className="size-full" viewBox="0 0 154 154" fill="none">
              <circle cx="77" cy="77" r="75" stroke="#555c6b" strokeDasharray="1 4" />
              <path d="M77 0v154M0 77h154" stroke="#424855" strokeDasharray="2 5" />
              {values.map(({ name, radius, rate, passes, recorded }, i) => (
                <g key={name}>
                  <circle cx="77" cy="77" r={radius} stroke="#4c5362" strokeWidth="6" />
                  {rate !== null && passes > 0 && (
                    <circle cx="77" cy="77" r={radius} pathLength="100" stroke={RING_COLORS[i]} strokeWidth="6" strokeDasharray={`${(passes / recorded) * 100} 100`} strokeLinecap="round" transform="rotate(-90 77 77)" />
                  )}
                </g>
              ))}
              <circle cx="77" cy="77" r="19" fill="#282c36" stroke="#616a7a" />
              <path d="M77 65 87.4 71v12L77 89l-10.4-6V71L77 65Zm-10.4 6L77 77l10.4-6M77 77v12" stroke="#d9dfec" strokeLinejoin="round" />
            </svg>
          </div>
          <ul className="min-w-0 divide-y divide-[#454b58]">
            {values.map(({ name, rate, recorded, passes }, i) => (
              <li key={name} className="flex min-h-10 items-center justify-between gap-2 py-2 text-sm">
                <span className="flex items-center gap-2"><span aria-hidden="true" style={{ backgroundColor: RING_COLORS[i] }} className="size-2 shrink-0 rounded-full" />{name}</span>
                <span title={recorded ? `${passes} of ${recorded} recorded verdicts passed` : 'No verdicts recorded'} className="shrink-0 font-mono font-medium tabular-nums text-[#e4e8f0]">
                  {rate === null ? '—' : `${rate}%`}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Composite reliability index + active YAML policy trigger breakdown */}
      <div className="mt-4 space-y-3 rounded-xl border border-[#434957] bg-[#1e222b]/85 p-3.5">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="font-mono uppercase tracking-wider text-[#cbd0db]">Composite reliability</span>
          <span className="font-mono font-semibold tabular-nums text-white">
            {summary.totalPassed}/{summary.totalChecks} checks ({summary.compositePct}%)
          </span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-[#323744]">
          <div className="h-full rounded-full bg-[linear-gradient(90deg,#94a3b8,#f8fafc)] transition-all" style={{ width: `${summary.compositePct}%` }} />
        </div>
        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
          <span className="font-mono text-[10px] uppercase tracking-wider text-[#9ba3b4]">Active triggers:</span>
          {summary.triggers.length ? (
            summary.triggers.map(t => (
              <span key={t.label} className="rounded-md border border-[#525969] bg-[#282d38] px-2 py-0.5 font-mono text-[11px] text-[#e4e8f0]">
                {t.label} · {t.count}
              </span>
            ))
          ) : (
            <span className="font-mono text-[11px] text-emerald-300">All policies clear</span>
          )}
        </div>
      </div>

      <figcaption className="mt-3.5 flex items-center gap-2 border-t border-[#4b515e] pt-3 text-xs text-[#d8dce5]">
        <Icon name="focus" size={15} />{hasVerdicts ? 'Missing verdicts are excluded.' : 'No pillar verdicts to chart yet.'}
      </figcaption>
    </figure>
  )
}
