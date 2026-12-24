import { isVerified, pillarNames, positive, requiresQA, type Trace } from '../api/client'
import overviewDemo from '../data/overviewDemo.json'

export const HOUR_MS = 3_600_000
export const PERIOD_OPTIONS = [{ label: '24h', length: 6, hours: 4 }, { label: '7d', length: 7, hours: 24 }] as const
export type ActivitySlot = { start: number; values: [number, number, number]; sum: number }

/** Parse ISO timestamps or epoch milliseconds/seconds into numeric epoch ms. */
export function chartTime(value: unknown): number {
  try {
    if (typeof value === 'string' && value.trim()) return Date.parse(value)
    if (typeof value === 'number' && Number.isFinite(value)) return value < 1e12 ? value * 1000 : value
    return NaN
  } catch {
    return NaN
  }
}

/** Generate smooth cubic-bezier curve points and SVG path matching the reference design. */
export function activityCurve(values: number[], ceiling: number) {
  try {
    const points = values.map((value, i) => ({ x: ((i + 0.5) * 100) / values.length, y: 100 - (100 * value) / ceiling }))
    const line = points
      .map(({ x, y }, i) => {
        if (!i) return `M${x},${y}`
        const prev = points[i - 1]
        const offset = (x - prev.x) * 0.42
        return `C${prev.x + offset},${prev.y} ${x - offset},${y} ${x},${y}`
      })
      .join(' ')
    return { points, line }
  } catch {
    return { points: [], line: '' }
  }
}

/** Bucket traces into chronological slots across 24h (6x4h) or 7d (7x24h) windows. */
export function buildActivitySlots(rows: Trace[] | null, now: number, period: (typeof PERIOD_OPTIONS)[number]) {
  const step = period.hours * HOUR_MS
  const start = now - period.length * step
  const slots: ActivitySlot[] = Array.from({ length: period.length }, (_, i) => ({
    start: start + i * step,
    values: [0, 0, 0],
    sum: 0,
  }))
  let undated = 0
  try {
    for (const trace of rows ?? []) {
      const time = chartTime(trace.created)
      if (!Number.isFinite(time)) { undated++; continue }
      if (time < start || time > now) continue
      const slot = slots[Math.min(slots.length - 1, Math.floor((time - start) / step))]
      slot.values[isVerified(trace) ? 0 : requiresQA(trace) ? 1 : 2]++
      slot.sum++
    }
  } catch {
    return { slots, undated, start, step }
  }
  return { slots, undated, start, step }
}

/** Compute pass share (%) for each of the 4 pillars, excluding unrecorded verdicts. */
export function buildPillarRings(rows: Trace[] | null) {
  try {
    return pillarNames.map((name, i) => {
      let recorded = 0
      let passes = 0
      for (const trace of rows ?? []) {
        const status = trace.pillars[i]?.status
        if (status) {
          recorded++
          if (positive.test(status)) passes++
        }
      }
      return { name, recorded, passes, rate: recorded ? Math.round((100 * passes) / recorded) : null, radius: 66 - 12 * i }
    })
  } catch {
    return pillarNames.map((name, i) => ({ name, recorded: 0, passes: 0, rate: null, radius: 66 - 12 * i }))
  }
}

/** Compute P50, P95, and 8 stepped histogram bins matching the reference Latency spectrum. */
export function buildLatencyBins(rows: Trace[] | null, qaOnly: boolean) {
  try {
    const latencies = (rows ?? [])
      .flatMap(t => (t.latency !== undefined && t.latency >= 0 && (!qaOnly || requiresQA(t)) ? [t.latency] : []))
      .sort((a, b) => a - b)
    const percentile = (p: number) => latencies[Math.ceil(latencies.length * p) - 1]
    const max = latencies[latencies.length - 1] ?? 0
    const bins = 8
    const rawStep = (max || 1000) / bins
    const magnitude = 10 ** Math.floor(Math.log10(rawStep))
    const step = Math.ceil(rawStep / magnitude) * magnitude
    const counts = Array.from({ length: bins }, () => 0)
    for (const latency of latencies) counts[Math.min(bins - 1, Math.floor(latency / step))]++
    return { latencies, p50: percentile(0.5), p95: percentile(0.95), counts, limit: bins * step, step, peak: Math.max(1, ...counts) }
  } catch {
    return { latencies: [], p50: undefined, p95: undefined, counts: Array(8).fill(0) as number[], limit: 8000, step: 1000, peak: 1 }
  }
}

/** Materialize the 22-point reference chart dataset anchored to current wall-clock time. */
export function buildOverviewDemoTraces(now: number): Trace[] {
  try {
    return overviewDemo.map(({ ageHours, verdicts, latencyMs }, i): Trace => ({
      id: `demo-${i + 1}`,
      created: new Date(now - ageHours * HOUR_MS).toISOString(),
      latency: latencyMs,
      overall: '',
      pillars: verdicts.map(status => ({ status, reason: '', details: {} })),
      query: '',
      response: '',
      tools: [],
      reasons: [],
      violations: [],
      gap: { hasGaps: false, missing: [], causes: [], suggestedCheck: '' },
      raw: {},
      cost: '—',
    }))
  } catch {
    return []
  }
}
