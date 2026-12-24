import { useState } from 'react'
import { fmt, type Trace } from '../api/client'
import { activityCurve, buildActivitySlots, PERIOD_OPTIONS } from '../utils/chartMetrics'
import { Icon } from './Icons'

const ACTIVITY_SERIES = [
  { title: 'All traces', stroke: '#f3f5f9', dash: undefined, swatch: 'border-[#f3f5f9]' },
  { title: 'Verified', stroke: '#b3bfd1', dash: '6 4', swatch: 'border-dashed border-[#b3bfd1]' },
  { title: 'Needs QA', stroke: '#a2a9b7', dash: '1 5', swatch: 'border-dotted border-[#a2a9b7]' },
]

/** Smooth cubic-bezier time-series chart tracking trace volume, passes, and QA items. */
/** Sub-component rendering the 24h/7d time-series trace activity curves. */
/** Smooth cubic-bezier time-series chart tracking trace volume, passes, and QA items. */
export function ActivityChart({ rows, now }: { rows: Trace[] | null; now: number }) {
  const [period, setPeriod] = useState<(typeof PERIOD_OPTIONS)[number]>(PERIOD_OPTIONS[0])
  const [selection, setSelection] = useState<number | null>(null)
  const [hover, setHover] = useState<number | null>(null)

  // Group traces into 24h or 7d slots and compute dynamic Y-axis scale ceiling.
  const { slots, undated, start, step } = buildActivitySlots(rows, now, period)
  const total = slots.reduce((sum, s) => sum + s.sum, 0)
  const peak = slots.reduce((best, s, i) => (s.sum >= slots[best].sum ? i : best), 0)
  const tick = Math.max(1, Math.ceil(slots[peak].sum / 4))
  const ceiling = 4 * tick
  const selectedIndex = selection ?? peak
  const activeIndex = hover ?? selectedIndex
  const current = slots[activeIndex]
  // Build SVG bezier paths for All, Verified, and Needs QA series.
  const curves = [slots.map(s => s.sum), slots.map(s => s.values[0]), slots.map(s => s.values[1])].map(v => activityCurve(v, ceiling))
  const main = curves[0]
  const activePoint = main.points[activeIndex]

  // Format bucket ranges safely across environments with partial Intl.DateTimeFormat support.
  const axis = new Intl.DateTimeFormat(undefined, period.label === '24h' ? { hour: 'numeric', minute: '2-digit' } : { month: 'short', day: 'numeric' })
  const exact = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
  const bucketText = (idx: number) => {
    try { return exact.formatRange(slots[idx].start, slots[idx].start + step) } catch { return 'Active window' }
  }
  const bucketIndex = (clientX: number, rect: DOMRect) => Math.min(slots.length - 1, Math.max(0, Math.floor(((clientX - rect.left) / rect.width) * slots.length)))

  return (
    <figure className="metal-panel min-w-0 rounded-[18px] p-4 sm:p-5" aria-labelledby="activity-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="flex items-center gap-2 font-mono text-[12px] font-medium tracking-[.105em] uppercase text-[var(--metal-muted)]">
            <Icon name="activity" size={15} /> Time series
          </p>
          <h2 id="activity-title" className="mt-1 font-display text-[24px] leading-tight font-semibold tracking-[-.05em]">Trace activity</h2>
        </div>
        <div className="flex gap-0.5 rounded-[10px] border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-0.5" role="group" aria-label="Activity time range">
          {PERIOD_OPTIONS.map(opt => (
            <button
              key={opt.label}
              type="button"
              onClick={() => { setPeriod(opt); setHover(null); setSelection(null) }}
              aria-pressed={period === opt}
              aria-label={opt.label === '24h' ? '24h, last 24 hours' : '7d, last 7 days'}
              className={`min-h-10 min-w-10 rounded-lg px-2.5 font-mono text-xs font-medium ${
                period === opt ? 'metal-chrome-btn' : 'text-[var(--metal-muted)] hover:text-[var(--metal-ink)]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-mono text-[32px] leading-none font-medium tracking-[-.07em] tabular-nums">{rows ? fmt.format(total) : '—'}</span>
        <span className="text-[var(--metal-muted)]">{period.label === '24h' ? 'Traces in the last 24 hours' : 'Traces in the last 7 days'}</span>
      </div>

      {/* Dark metallic chart well with radial steel gradient and glowing active crosshair */}
      <div className="mt-4 rounded-[14px] border border-[#3a3e48] bg-[radial-gradient(ellipse_at_top_right,#373e4e_0%,#262b35_38%,#191c22_87%)] p-3 text-[#dae0e9] shadow-[inset_0_1px_0_#ffffff28] sm:px-4">
        <div className="grid grid-cols-[auto_minmax(0,1fr)] items-stretch gap-x-2.5" aria-hidden="true">
          <div className="relative min-w-5 text-right font-mono text-[12px] tabular-nums">
            <span className="invisible">{fmt.format(ceiling)}</span>
            {[4, 3, 2, 1, 0].map((v, i) => (
              <span key={v} className="absolute right-0 -translate-y-1/2" style={{ top: `${i * 25}%` }}>{total ? fmt.format(v * tick) : '—'}</span>
            ))}
          </div>
          <div
            className={`relative h-36 min-w-0 sm:h-40 ${total ? 'cursor-crosshair' : ''}`}
            onPointerMove={e => { if (total && e.pointerType === 'mouse') setHover(bucketIndex(e.clientX, e.currentTarget.getBoundingClientRect())) }}
            onPointerLeave={() => setHover(null)}
            onClick={e => { if (total) setSelection(bucketIndex(e.clientX, e.currentTarget.getBoundingClientRect())) }}
          >
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 size-full overflow-visible" fill="none">
              <defs>
                <linearGradient id="activity-silver" x1="0" x2="0" y1="0" y2="1">
                  <stop stopColor="#e5ebf7" stopOpacity=".42" />
                  <stop offset=".65" stopColor="#98aac6" stopOpacity=".13" />
                  <stop offset="1" stopColor="#98aac6" stopOpacity=".03" />
                </linearGradient>
              </defs>
              {[0, 25, 50, 75, 100].map(y => <path key={y} d={`M0 ${y}H100`} stroke={y === 100 ? '#767f91' : '#4a5261'} strokeDasharray={y === 100 ? undefined : '2 4'} vectorEffect="non-scaling-stroke" />)}
              {main.points.map(({ x }, i) => <path key={i} d={`M${x} 0V100`} stroke="#424a58" vectorEffect="non-scaling-stroke" />)}
              {/* Bottom bucket inspector and previous/next slot controls */}
      {total > 0 && (
                <>
                  <path d={`${main.line} L${main.points[main.points.length - 1].x},100 L${main.points[0].x},100 Z`} fill="url(#activity-silver)" />
                  <path d={`M${activePoint.x} 0V100`} stroke="#d7deeb" strokeOpacity=".72" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
                  {[2, 1, 0].map(i => <path key={i} d={curves[i].line} stroke={ACTIVITY_SERIES[i].stroke} strokeDasharray={ACTIVITY_SERIES[i].dash} strokeWidth={i === 0 ? 2.25 : 1.5} strokeLinecap="round" vectorEffect="non-scaling-stroke" />)}
                </>
              )}
            </svg>
            {total > 0 && main.points.map(({ x, y }, i) => (
              <span key={i} className={`pointer-events-none absolute -translate-x-1/2 -translate-y-1/2 rounded-full border border-[#e7edf7] ${i === activeIndex ? 'size-3 bg-white shadow-[0_0_0_4px_#d9e4fb38,0_0_16px_#f4f7ff85]' : 'size-1.5 bg-[#525d71]'}`} style={{ left: `${x}%`, top: `${y}%` }} />
            ))}
            {!total && <div className="pointer-events-none absolute inset-0 grid place-items-center p-2"><span className="flex items-center gap-2 rounded-lg border border-[#636d81] bg-[#272d38] px-3 py-2 font-medium text-white"><Icon name="activity" size={16} />{rows ? 'No dated traces in this range' : 'Waiting for trace data'}</span></div>}
          </div>
          <div className="col-start-2 mt-2 flex justify-between gap-1 font-mono text-[12px]">
            <span>{axis.format(start)}</span>
            <span className="hidden sm:block">{axis.format(start + (period.length * step) / 2)}</span>
            <span>{axis.format(now)}</span>
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 border-t border-[#51596a] pt-2.5 text-xs text-[#e6ebf4]">
          {ACTIVITY_SERIES.map(item => <span key={item.title} className="flex items-center gap-1.5"><span aria-hidden="true" className={`w-4 border-t-2 ${item.swatch}`} />{item.title}</span>)}
        </div>
      </div>

      {undated > 0 && <p className="mt-2 text-xs text-[var(--metal-muted)]">{fmt.format(undated)} without a usable timestamp, excluded.</p>}
      {/* Bottom bucket inspector and previous/next slot controls */}
      {total > 0 && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-2">
          <div className="min-w-0 px-2" aria-hidden="true">
            <p className="text-xs font-semibold">{bucketText(activeIndex)}</p>
            <p className="mt-0.5 text-xs text-[var(--metal-muted)]">
              {fmt.format(current.sum)} total · {fmt.format(current.values[0])} verified · {fmt.format(current.values[1])} need QA{current.values[2] > 0 ? ` · ${fmt.format(current.values[2])} other` : ''}
            </p>
          </div>
          <div className="ml-auto flex gap-1.5" role="group" aria-label="Inspect time buckets">
            {[{ shift: -1, title: 'Previous time bucket' }, { shift: 1, title: 'Next time bucket' }].map(({ shift, title }) => (
              <button key={title} type="button" aria-label={title} disabled={!slots[selectedIndex + shift]} onClick={() => { setHover(null); setSelection(selectedIndex + shift) }} className="grid size-9 place-items-center rounded-lg border border-[var(--metal-border)] bg-[var(--metal-chart-well)] disabled:opacity-40">
                <span className={shift < 0 ? 'rotate-180' : ''}><Icon name="arrow" size={15} /></span>
              </button>
            ))}
          </div>
        </div>
      )}
    </figure>
  )
}
