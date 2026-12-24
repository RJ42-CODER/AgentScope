import { useEffect, useState } from 'react'
import { getMetrics, getTraces, hasStatus, isUnknown, isVerified, normalizeTrace, replay, requiresQA, type Dict, type Trace } from './api/client'
import { Icon } from './components/Icons'
import { ImportLogsModal } from './components/ImportLogsModal'
import { Toast, type ToastItem } from './components/Toast'
import { TraceInspectorDrawer } from './components/TraceInspectorDrawer'
import { TraceTable, type TraceFilter } from './components/TraceTable'
import { DEMO_TRACES } from './data/mockTraces'
import { Dashboard } from './pages/Dashboard'
import { HumanQAQueue } from './pages/HumanQAQueue'
import { LiveDemo } from './pages/LiveDemo'

type View = 'Overview' | 'Live Demo' | 'Traces' | 'Human QA'
const NAV_ITEMS: { title: View; icon: 'grid' | 'activity' | 'trace' | 'shield' }[] = [
  { title: 'Overview', icon: 'grid' },
  { title: 'Live Demo', icon: 'activity' },
  { title: 'Traces', icon: 'trace' },
  { title: 'Human QA', icon: 'shield' },
]

const FILTER_TESTS: Record<TraceFilter, (t: Trace) => boolean> = {
  'All traces': () => true,
  Verified: isVerified,
  'False claim': t => hasStatus(t, /FALSE CLAIM/),
  'Role drift': t => hasStatus(t, /ROLE DRIFT/),
  Unknown: isUnknown,
}

/** Root AgentScope shell managing views, 10s live polling, QA actions, and theme state. */
export default function App() {
  const [view, setView] = useState<View>('Overview')
  const [theme, setTheme] = useState<'platinum' | 'obsidian'>('platinum')
  const [filter, setFilter] = useState<TraceFilter>('All traces')
  const [query, setQuery] = useState('')
  const [traces, setTraces] = useState<Trace[]>(DEMO_TRACES)
  const [metrics, setMetrics] = useState<Dict>({})
  const [isLive, setIsLive] = useState(false)
  const [refreshTick, setRefreshTick] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [replayedCount, setReplayedCount] = useState(0)
  const [toast, setToast] = useState<ToastItem | null>(null)
  const [drawerMsg, setDrawerMsg] = useState<{ id: string; text: string } | null>(null)

  // Poll backend traces/metrics every 10s; retain Golden Demo fallback when offline.
  useEffect(() => {
    document.documentElement.dataset.theme = theme === 'obsidian' ? 'obsidian' : ''
  }, [theme])

  // Poll backend traces/metrics every 10s; retain Golden Demo fallback when offline.
  useEffect(() => {
    const controller = new AbortController()
    async function sync() {
      const [trRes, metRes] = await Promise.allSettled([getTraces(controller.signal), getMetrics(controller.signal)])
      if (controller.signal.aborted) return
      if (trRes.status === 'fulfilled') {
        setTraces(trRes.value)
        setIsLive(true)
      } else {
        setIsLive(false)
      }
      if (metRes.status === 'fulfilled') setMetrics(metRes.value)
    }
    void sync()
    const timer = window.setInterval(sync, 10000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [refreshTick])

  // Poll backend traces/metrics every 10s; retain Golden Demo fallback when offline.
  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => setToast(null), 5000)
    return () => window.clearTimeout(t)
  }, [toast])

  function switchView(next: View) { setView(next); setFilter('All traces'); setQuery('') }

  /** Prepend or update a trace from Live Demo so Trace Explorer stays synchronized. */
  function handleRecordTrace(newTrace: Trace) {
    setTraces(prev => [newTrace, ...prev.filter(t => t.id !== newTrace.id)])
  }

  /** Apply a manual Human QA PASS/FAIL override without waiting for backend round-trip. */
  function handleMarkQA(id: string, verdict: 'PASS' | 'FAIL') {
    setTraces(prev => prev.map(t => (t.id === id ? { ...t, qaOverride: verdict, overall: verdict } : t)))
    setDrawerMsg({ id, text: `Marked ${verdict} by Human QA.` })
    setToast({ kind: verdict === 'PASS' ? 'success' : 'info', message: `Trace ${id} marked as ${verdict}.` })
  }

  /** Re-run guardrail assessment via /replay when live, or simulate replay locally offline. */
  async function handleReplay(id: string) {
    if (busyId) return
    setBusyId(id)
    try {
      if (isLive) {
        await replay(id)
        setRefreshTick(n => n + 1)
      } else {
        setTraces(prev => prev.map(t => (t.id === id ? {
          ...t, overall: 'PASS', qaOverride: 'PASS', reasons: [], violations: [],
          pillars: t.pillars.map((p, i) => ({ ...p, status: ['VERIFIED', 'GROUNDED', 'ON-BRAND', 'NORMAL'][i], reason: 'Guardrail verified on replay.' })),
        } : t)))
      }
      setReplayedCount(n => n + 1)
      setDrawerMsg({ id, text: 'Guardrail applied and trace replayed.' })
      setToast({ kind: 'success', message: `Trace ${id} replayed with guardrails.` })
    } catch {
      setDrawerMsg({ id, text: 'Replay failed. Check FastAPI backend status.' })
      setToast({ kind: 'error', message: 'Replay failed. Backend could not process the request.' })
    } finally {
      setBusyId(null)
    }
  }

  /** Refresh live traces or safely parse uploaded JSON locally when backend is offline. */
  function handleImported(rawContent?: string, fileName?: string) {
    setImportOpen(false)
    if (isLive || !rawContent) {
      setRefreshTick(n => n + 1)
      setToast({ kind: 'success', message: 'Logs ingested. Refreshing traces.' })
      return
    }
    try {
      const parsed = JSON.parse(rawContent)
      const list = Array.isArray(parsed) ? parsed : [parsed]
      const added = list.map((item, idx) => normalizeTrace({ trace_id: `tr_imp_${Date.now()}_${idx}`, ...((item && typeof item === 'object') ? item : {}) })).filter((t): t is Trace => t !== null)
      if (!added.length) throw new Error('No valid traces found')
      setTraces(prev => [...added, ...prev])
      setToast({ kind: 'success', message: `Imported ${added.length} trace(s) from ${fileName || 'JSON'}.` })
    } catch {
      setToast({ kind: 'error', message: `Could not parse ${fileName || 'upload'} in demo mode. Connect FastAPI for CSV/schema adapter.` })
    }
  }

  const qaTraces = traces.filter(requiresQA)
  const scope = view === 'Human QA' ? qaTraces : traces
  const q = query.trim().toLowerCase()
  const filtered = scope.filter(t => FILTER_TESTS[filter](t) && (!q || [t.id, t.query, t.overall, ...t.pillars.map(p => p.status)].some(v => v.toLowerCase().includes(q))))
  const selected = traces.find(t => t.id === selectedId)

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_minmax(0,1fr)]">
      <aside className="flex flex-col border-b border-[var(--metal-border)] bg-[var(--metal-rail)] lg:sticky lg:top-0 lg:h-screen lg:border-r lg:border-b-0">
        <div className="flex items-center justify-between gap-3 px-5 py-4 lg:min-h-[72px] lg:border-b lg:border-[var(--metal-border)]">
          <div className="flex items-center gap-3">
            <span className="metal-chrome-btn grid size-9 place-items-center rounded-xl"><Icon name="logo" size={20} /></span>
            <span className="font-display text-lg font-bold tracking-[-0.03em]">AgentScope</span>
          </div>
          <button type="button" onClick={() => setTheme(t => (t === 'platinum' ? 'obsidian' : 'platinum'))} aria-label="Toggle metallic theme" className="grid size-9 place-items-center rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] lg:hidden">
            <Icon name={theme === 'platinum' ? 'moon' : 'sun'} size={16} />
          </button>
        </div>

        <nav aria-label="Workspace" className="flex flex-wrap gap-1 px-3 pb-3 lg:block lg:space-y-1 lg:px-4 lg:pt-6">
          <p className="mb-2.5 hidden pl-3 font-mono text-[11px] font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)] lg:block">Workspace</p>
          {NAV_ITEMS.map(item => (
            <button key={item.title} type="button" aria-current={view === item.title ? 'page' : undefined} onClick={() => switchView(item.title)} className={`flex min-h-10 items-center gap-2.5 rounded-xl px-3 text-sm font-medium transition lg:w-full ${view === item.title ? 'metal-chrome-btn' : 'text-[var(--metal-muted)] hover:bg-[var(--metal-elevated)]'}`}>
              <Icon name={item.icon} size={17} />
              <span>{item.title}</span>
              {item.title === 'Human QA' && <span className="ml-auto rounded-full border border-current/25 px-2 py-0.5 font-mono text-[11px]">{qaTraces.length}</span>}
            </button>
          ))}
        </nav>

        <div className="mt-auto hidden space-y-2 border-t border-[var(--metal-border)] p-4 lg:block">
          <button type="button" onClick={() => setTheme(t => (t === 'platinum' ? 'obsidian' : 'platinum'))} className="flex min-h-10 w-full items-center justify-between rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 text-xs font-semibold">
            <span>{theme === 'platinum' ? 'Platinum metallic' : 'Obsidian metallic'}</span>
            <Icon name={theme === 'platinum' ? 'moon' : 'sun'} size={15} />
          </button>
          <div className="flex items-center gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-2.5 text-xs font-medium">
            <span className={`size-2 shrink-0 rounded-full ${isLive ? 'bg-emerald-500' : 'bg-amber-500'}`} />
            {isLive ? 'Live backend (8000)' : 'Demo mode (offline)'}
          </div>
        </div>
      </aside>

      <div className="min-w-0">
        <header className="flex min-h-[72px] flex-wrap items-center justify-between gap-3 border-b border-[var(--metal-border)] bg-[var(--metal-rail)] px-4 py-3 sm:px-7">
          <div className="flex items-center gap-2 text-sm">
            <span className="hidden text-[var(--metal-muted)] sm:inline">Workspace</span>
            <span className="hidden text-[var(--metal-muted)] sm:inline">/</span>
            <span className="font-semibold">{view}</span>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => setRefreshTick(n => n + 1)} aria-label="Refresh traces" title="Refresh traces" className="grid size-10 place-items-center rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] hover:brightness-95">
              <Icon name="refresh" size={16} />
            </button>
            <button type="button" onClick={() => setImportOpen(true)} className="metal-chrome-btn inline-flex min-h-10 items-center gap-2 rounded-xl px-4 text-xs font-semibold">
              <Icon name="upload" size={15} /> + Import logs
            </button>
          </div>
        </header>

        <main className="mx-auto max-w-[1520px] space-y-5 px-4 py-5 sm:px-7 sm:py-7">
          {view === 'Overview' && <Dashboard traces={traces} filtered={filtered} metrics={metrics} isLive={isLive} replayedCount={replayedCount} filter={filter} onFilter={setFilter} query={query} onQuery={setQuery} onSelect={setSelectedId} onOpenQA={() => switchView('Human QA')} />}
          {view === 'Live Demo' && <LiveDemo backendOnline={isLive} traces={traces} onRecordTrace={handleRecordTrace} onMarkPass={id => handleMarkQA(id, 'PASS')} onMarkFail={id => handleMarkQA(id, 'FAIL')} onReplay={handleReplay} busyId={busyId} onNotify={(message, kind = 'info') => setToast({ kind, message })} />}
          {view === 'Traces' && (
            <div className="space-y-5">
              <section className="metal-panel rounded-[18px] px-6 py-6 sm:px-8">
                <p className="font-mono text-xs font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)]">Agent observability</p>
                <h1 className="mt-1 font-display text-3xl font-semibold tracking-[-0.035em] sm:text-4xl">Interaction traces</h1>
                <p className="mt-2 text-sm text-[var(--metal-muted)]">Inspect user queries, tool calls, latency waterfalls, and 4-pillar verdicts.</p>
              </section>
              <TraceTable traces={filtered} filter={filter} onFilter={setFilter} query={query} onQuery={setQuery} onSelect={setSelectedId} />
            </div>
          )}
          {view === 'Human QA' && <HumanQAQueue qaTraces={qaTraces} filtered={filtered} filter={filter} onFilter={setFilter} query={query} onQuery={setQuery} onSelect={setSelectedId} onMarkPass={id => handleMarkQA(id, 'PASS')} onMarkFail={id => handleMarkQA(id, 'FAIL')} onReplay={handleReplay} busyId={busyId} />}
          <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--metal-border)] pt-3 text-xs text-[var(--metal-muted)]">
            <span>{isLive ? 'Connected to FastAPI backend' : 'Running with Golden Demo dataset (start FastAPI on :8000 for live mode)'}</span>
            <span>AgentScope · Team ThinkBeyond</span>
          </footer>
        </main>
      </div>

      {selected && <TraceInspectorDrawer key={selected.id} trace={selected} onClose={() => { setSelectedId(null); setDrawerMsg(null) }} onMarkPass={id => handleMarkQA(id, 'PASS')} onMarkFail={id => handleMarkQA(id, 'FAIL')} onReplay={handleReplay} busy={busyId === selected.id} feedback={drawerMsg?.id === selected.id ? drawerMsg.text : ''} />}
      {importOpen && <ImportLogsModal isLive={isLive} onClose={() => setImportOpen(false)} onImported={handleImported} />}
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  )
}
