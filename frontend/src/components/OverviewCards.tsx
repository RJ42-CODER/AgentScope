import { Icon, type IconName } from './Icons'

export type MetricCard = { name: string; icon: IconName; value: string; note: string }

/** Five-card KPI strip summarizing traces, verified passes, false claims, gaps, and latency. */
export function OverviewCards({ cards }: { cards: MetricCard[] }) {
  return (
    <section aria-label="Reliability metrics" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
      {cards.map(card => (
        <article
          key={card.name}
          className="metal-panel min-w-0 rounded-2xl p-4 transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_10px_24px_-8px_rgba(9,10,15,0.16)]"
        >
          <div className="flex items-center gap-2.5">
            <span className="grid size-8 shrink-0 place-items-center rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-ink)]">
              <Icon name={card.icon} size={16} />
            </span>
            <h2 className="text-[13px] font-semibold tracking-tight">{card.name}</h2>
          </div>
          <div className="mt-3 font-display text-[28px] leading-none font-semibold tracking-[-0.04em] tabular-nums">
            {card.value}
          </div>
          <p className="mt-2 text-xs text-[var(--metal-muted)]">{card.note}</p>
        </article>
      ))}
    </section>
  )
}
