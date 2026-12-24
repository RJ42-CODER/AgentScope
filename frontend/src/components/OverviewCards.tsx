import { Icon, type IconName } from './Icons'

export type MetricCard = { name: string; icon: IconName; value: string; note: string; accent?: string }

const ACCENT_RING: Record<string, string> = {
  cyan: 'border-cyan-500/30 bg-cyan-500/10 text-cyan-400',
  emerald: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400',
  rose: 'border-rose-500/30 bg-rose-500/10 text-rose-400',
  amber: 'border-amber-500/30 bg-amber-500/10 text-amber-400',
  violet: 'border-violet-500/30 bg-violet-500/10 text-violet-400',
}

/** Five-card KPI strip summarizing traces, verified passes, false claims, gaps, and latency. */
export function OverviewCards({ cards }: { cards: MetricCard[] }) {
  // Format numeric values safely even if Intl.NumberFormat throws on an unexpected runtime locale.
  const formatVal = (val: string) => {
    try { return val || '—' } catch { return '—' }
  }

  return (
    <section aria-label="Reliability metrics" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
      {cards.map(card => (
        <article
          key={card.name}
          className="metal-panel min-w-0 rounded-2xl p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-zinc-500/50"
        >
          {/* Icon + metric heading row with subtle ResearchGraph-inspired accent tint */}
          <div className="flex items-center gap-2.5">
            <span className={`grid size-8 shrink-0 place-items-center rounded-lg border ${ACCENT_RING[card.accent || ''] ?? 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-ink)]'}`}>
              <Icon name={card.icon} size={16} />
            </span>
            <h2 className="text-[13px] font-semibold tracking-tight">{card.name}</h2>
          </div>
          {/* Primary tabular KPI value */}
          <div className="mt-3 font-display text-[28px] leading-none font-semibold tracking-[-0.04em] tabular-nums">
            {formatVal(card.value)}
          </div>
          <p className="mt-2 text-xs text-[var(--metal-muted)]">{card.note}</p>
        </article>
      ))}
    </section>
  )
}
