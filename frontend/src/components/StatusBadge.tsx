import { negative, positive, warning } from '../api/client'

/** Status pill badge mapping pass/warn/fail verdicts to high-contrast semantic tones. */
export function StatusBadge({ value }: { value: string }) {
  const label = value || 'NOT RECORDED'
  const isPos = positive.test(label)
  const isWarn = warning.test(label)
  const isNeg = negative.test(label)
  const tone = isPos ? 'badge-pos' : isNeg ? 'badge-neg' : isWarn ? 'badge-warn' : 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]'

  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium tracking-wide whitespace-nowrap ${tone}`}>
      <span className={`size-1.5 shrink-0 rounded-full bg-current ${isWarn ? 'animate-pulse' : ''}`} />
      {label}
    </span>
  )
}
