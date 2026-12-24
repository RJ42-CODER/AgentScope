import { negative, positive, warning } from '../api/client'

/** Status pill badge mapping pass/warn/fail verdicts to high-contrast semantic tones. */
export function StatusBadge({ value }: { value: string }) {
  const label = value || 'NOT RECORDED'
  // Safely evaluate regex status checks so malformed strings never break row rendering.
  let tone = 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]'
  let isWarn = false
  try {
    const isPos = positive.test(label)
    const isNeg = negative.test(label)
    isWarn = warning.test(label)
    tone = isPos ? 'badge-pos' : isNeg ? 'badge-neg' : isWarn ? 'badge-warn' : tone
  } catch {
    isWarn = false
  }

  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium tracking-wide whitespace-nowrap ${tone}`}>
      {/* Subtle pulse draws attention to WARN / UNKNOWN items needing human QA */}
      <span className={`size-1.5 shrink-0 rounded-full bg-current ${isWarn ? 'animate-pulse' : ''}`} />
      {label}
    </span>
  )
}
