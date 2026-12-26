import { Icon } from './Icons'

export type NavView = 'Overview' | 'Live Demo' | 'Traces' | 'Compare' | 'Human QA'

const NAV_ITEMS: { title: NavView; icon: 'grid' | 'activity' | 'trace' | 'focus' | 'shield' }[] = [
  { title: 'Overview', icon: 'grid' },
  { title: 'Live Demo', icon: 'activity' },
  { title: 'Traces', icon: 'trace' },
  { title: 'Compare', icon: 'focus' },
  { title: 'Human QA', icon: 'shield' },
]

type Props = {
  view: NavView; theme: 'platinum' | 'obsidian'; qaCount: number; isLive: boolean
  onSelectView: (v: NavView) => void; onToggleTheme: () => void
}

/** Persistent workspace navigation rail with theme switcher and backend connection badge. */
export function Sidebar({ view, theme, qaCount, isLive, onSelectView, onToggleTheme }: Props) {
  const safeSwitch = (next: NavView) => {
    try { onSelectView(next) } catch { /* Handled by parent App state */ }
  }

  return (
    <aside className="flex flex-col border-b border-[var(--metal-border)] bg-[var(--metal-rail)] lg:sticky lg:top-0 lg:h-screen lg:border-r lg:border-b-0">
      <div className="flex items-center justify-between gap-3 px-4 py-4 lg:min-h-[68px] lg:border-b lg:border-[var(--metal-border)]">
        <div className="flex items-center gap-2.5">
          <span className="metal-chrome-btn grid size-9 place-items-center rounded-xl"><Icon name="logo" size={19} /></span>
          <span className="font-display text-lg font-bold tracking-[-0.03em]">AgentScope</span>
        </div>
        <button type="button" onClick={onToggleTheme} aria-label="Toggle metallic theme" className="grid size-9 place-items-center rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] lg:hidden">
          <Icon name={theme === 'platinum' ? 'moon' : 'sun'} size={16} />
        </button>
      </div>

      <nav aria-label="Workspace" className="flex flex-wrap gap-1 px-3 pb-3 lg:block lg:space-y-1 lg:px-3.5 lg:pt-5">
        <p className="mb-2 hidden pl-3 font-mono text-[11px] font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)] lg:block">Workspace</p>
        {NAV_ITEMS.map(item => (
          <button key={item.title} type="button" aria-current={view === item.title ? 'page' : undefined} onClick={() => safeSwitch(item.title)} className={`flex min-h-10 items-center gap-2.5 rounded-xl px-3 text-sm font-medium transition lg:w-full ${view === item.title ? 'metal-chrome-btn' : 'text-[var(--metal-muted)] hover:bg-[var(--metal-elevated)]'}`}>
            <Icon name={item.icon} size={17} />
            <span>{item.title}</span>
            {item.title === 'Human QA' && <span className="ml-auto rounded-full border border-current/25 px-2 py-0.5 font-mono text-[11px]">{qaCount}</span>}
          </button>
        ))}
      </nav>

      <div className="mt-auto hidden space-y-2 border-t border-[var(--metal-border)] p-3.5 lg:block">
        <button type="button" onClick={onToggleTheme} className="flex min-h-10 w-full items-center justify-between rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 text-xs font-semibold">
          <span>{theme === 'platinum' ? 'Platinum metallic' : 'Obsidian metallic'}</span>
          <Icon name={theme === 'platinum' ? 'moon' : 'sun'} size={15} />
        </button>
        <div className="flex items-center gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-2.5 text-xs font-medium">
          <span className={`size-2 shrink-0 rounded-full ${isLive ? 'bg-emerald-500' : 'bg-amber-500'}`} />
          {isLive ? 'Live backend (8000)' : 'Demo mode (offline)'}
        </div>
      </div>
    </aside>
  )
}
