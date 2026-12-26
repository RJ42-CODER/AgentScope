import { useEffect, useState } from 'react'
import { exportAssessments, getMetrics, getTraces, hasStatus, isUnknown, isVerified, normalizeTrace, replay, requiresQA, type Dict, type IngestSummary, type Trace } from './api/client'
import { Icon } from './components/Icons'
import { ImportLogsModal } from './components/ImportLogsModal'
import { Sidebar, type NavView } from './components/Sidebar'
import { Toast, type ToastItem } from './components/Toast'
import { TraceInspectorDrawer } from './components/TraceInspectorDrawer'
import { TraceTable, type TraceFilter } from './components/TraceTable'
import { DEMO_TRACES } from './data/mockTraces'
import { Compare } from './pages/Compare'
import { Dashboard } from './pages/Dashboard'
import { HumanQAQueue } from './pages/HumanQAQueue'
import { LiveDemo } from './pages/LiveDemo'

const FILTER_TESTS: Record<TraceFilter, (t: Trace) => boolean> = {
  'All traces': () => true,
  Verified: isVerified,
  'False claim': t => hasStatus(t, /FALSE CLAIM/),
  'Role drift': t => hasStatus(t, /ROLE DRIFT/),
  Unknown: isUnknown,
}

/** Read saved theme safely; defaults to obsidian dark mode for demo consistency. */
function loadTheme(): 'platinum' | 'obsidian' {
  try {
    const saved = window.localStorage.getItem('agentscope-theme-v2')
    return saved === 'platinum' ? 'platinum' : 'obsidian'
  } catch {
    return 'obsidian'
  }
}

/** Root AgentScope shell managing views, 10s live polling, QA actions, and theme state. */
export default function App() {
  const [view, setView] = useState<NavView>('Overview')
  const [theme, setTheme] = useState<'platinum' | 'obsidian'>(loadTheme)
  const [filter, setFilter] = useState<TraceFilter>('All traces')
  const [query, setQuery] = useState('')
  const [traces, setTraces] = useState<Trace[]>(DEMO_TRACES)
  const [metrics, setMetrics] = useState<Dict>({})
  const [isLive, setIsLive] = useState(false)
  const [refreshTick, setRefreshTick] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [busyId, setBusyId] = useState<string | null>(null)
  const [exporting, setExporting] = useState(false)
  const [replayedCount, setReplayedCount] = useState(0)
  const [toast, setToast] = useState<ToastItem | null>(null)
  const [drawerMsg, setDrawerMsg] = useState<{ id: string; text: string } | null>(null)

  // Synchronize document data-theme attribute and persist choice safely.
  useEffect(() => {
    try {
      const next = theme === 'obsidian' ? 'obsidian' : ''
      document.documentElement.dataset.theme = next
      window.localStorage.setItem('agentscope-theme-v2', theme)
    } catch {
      // Ignore storage quota or restricted-frame errors cleanly.
    }
  }, [theme])

  // Poll backend traces/metrics every 10s; retain Golden Demo fallback when offline.
  useEffect(() => {
    const controller = new AbortController()
    async function sync() {
      const [trRes, metRes] = await Promise.allSettled([getTraces(controller.signal), getMetrics(controller.signal)])
      if (controller.signal.aborted) return
      if (trRes.status === 'fulfilled') { setTraces(trRes.value); setIsLive(true) } else setIsLive(false)
      if (metRes.status === 'fulfilled') setMetrics(metRes.value)
    }
    void sync()
    const timer = window.setInterval(sync, 10000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [refreshTick])

  // Auto-dismiss transient toast notifications after 5 seconds.
  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => setToast(null), 5000)
    return () => window.clearTimeout(t)
  }, [toast])

  function switchView(next: NavView) { setView(next); setFilter('All traces'); setQuery('') }
  function handleRecordTrace(newTrace: Trace) { setTraces(prev => [newTrace, ...prev.filter(t => t.id !== newTrace.id)]) }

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
      if (isLive) { await replay(id); setRefreshTick(n => n + 1) } else {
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
    } finally { setBusyId(null) }
  }

  /** Refresh live traces or safely parse uploaded JSON locally when backend is offline. */
  function handleImported(rawContent?: string, fileName?: string, summary?: IngestSummary) {
    setImportOpen(false)
    if (isLive || !rawContent) {
      setRefreshTick(n => n + 1)
      if (summary && typeof summary.ingested === 'number') {
        const dup = summary.duplicates ?? 0
        const bad = summary.malformed ?? 0
        setToast({
          kind: dup > 0 || bad > 0 ? 'info' : 'success',
          message: `Ingested: ${summary.ingested} · Duplicates flagged: ${dup} · Malformed: ${bad}`,
        })
      } else {
        setToast({ kind: 'success', message: 'Logs ingested. Refreshing traces.' })
      }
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

  /** Download all stored session assessments and findings as JSON. */
  async function handleExport() {
    if (exporting || !traces.length) return
    if (!isLive) {
      setToast({ kind: 'info', message: 'Connect FastAPI on port 8000 to export stored assessments.' })
      return
    }
    setExporting(true)
    try {
      const blob = await exportAssessments()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = 'agentscope_assessment_export.json'
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
      setToast({ kind: 'success', message: 'Exported agentscope_assessment_export.json.' })
    } catch {
      setToast({ kind: 'error', message: 'Export failed. Check FastAPI backend status.' })
    } finally {
      setExporting(false)
    }
  }

  // Partition traces for Human QA queue, session-cleared chips, and Traces search.
  const qaTraces = traces.filter(requiresQA)
  const reviewedTraces = traces.filter(t => Boolean(t.qaOverride))
  const q = query.trim().toLowerCase()
  const filteredAll = traces.filter(t =>
    FILTER_TESTS[filter](t) &&
    (!q || [t.id, t.sessionId ?? '', t.orderId ?? '', t.query, t.overall, ...t.pillars.map(p => p.status)]
      .some(v => v.toLowerCase().includes(q))),
  )
  const selected = traces.find(t => t.id === selectedId)

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[212px_minmax(0,1fr)]">
      <Sidebar view={view} theme={theme} qaCount={qaTraces.length} isLive={isLive} onSelectView={switchView} onToggleTheme={() => setTheme(t => (t === 'platinum' ? 'obsidian' : 'platinum'))} />
      <div className="min-w-0">
        <header className="flex min-h-[68px] flex-wrap items-center justify-between gap-3 border-b border-[var(--metal-border)] bg-[var(--metal-rail)] px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2 text-sm">
            <span className="hidden text-[var(--metal-muted)] sm:inline">Workspace</span>
            <span className="hidden text-[var(--metal-muted)] sm:inline">/</span>
            <span className="font-semibold">{view}</span>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => setRefreshTick(n => n + 1)} aria-label="Refresh traces" title="Refresh traces" className="grid size-9 place-items-center rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] hover:brightness-95"><Icon name="refresh" size={16} /></button>
            {view === 'Traces' && (
              <button type="button" disabled={!traces.length || exporting} onClick={() => void handleExport()} className="inline-flex min-h-9 items-center gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3.5 text-xs font-semibold hover:brightness-110 disabled:opacity-50">
                <Icon name="file" size={15} /> {exporting ? 'Exporting…' : 'Export JSON'}
              </button>
            )}
            <button type="button" onClick={() => setImportOpen(true)} className="metal-chrome-btn inline-flex min-h-9 items-center gap-2 rounded-xl px-3.5 text-xs font-semibold"><Icon name="upload" size={15} /> + Import logs</button>
          </div>
        </header>

        <main className="mx-auto max-w-[1460px] space-y-5 px-4 py-5 sm:px-6 sm:py-6">
          {view === 'Overview' && <Dashboard traces={traces} metrics={metrics} isLive={isLive} replayedCount={replayedCount} onSelect={setSelectedId} onOpenQA={() => switchView('Human QA')} onOpenTraces={() => switchView('Traces')} onOpenLiveDemo={() => switchView('Live Demo')} />}
          {view === 'Live Demo' && <LiveDemo backendOnline={isLive} traces={traces} onRecordTrace={handleRecordTrace} onMarkPass={id => handleMarkQA(id, 'PASS')} onMarkFail={id => handleMarkQA(id, 'FAIL')} onReplay={handleReplay} busyId={busyId} onNotify={(message, kind = 'info') => setToast({ kind, message })} />}
          {view === 'Traces' && (
            <div className="space-y-5">
              <section className="metal-panel rounded-[18px] px-6 py-5 sm:px-7">
                <p className="font-mono text-xs font-medium tracking-[0.11em] uppercase text-[var(--metal-muted)]">Complete interaction ledger</p>
                <h1 className="mt-1 font-display text-3xl font-semibold tracking-[-0.03em]">All interaction traces</h1>
                <p className="mt-1.5 text-sm text-[var(--metal-muted)]">Inspect every recorded agent interaction—passes, warnings, and failures—with full execution waterfalls.</p>
              </section>
              <TraceTable traces={filteredAll} filter={filter} onFilter={setFilter} query={query} onQuery={setQuery} onSelect={setSelectedId} />
            </div>
          )}
          {view === 'Compare' && <Compare isLive={isLive} refreshTick={refreshTick} onSelectTrace={setSelectedId} />}
          {view === 'Human QA' && <HumanQAQueue qaTraces={qaTraces} reviewedTraces={reviewedTraces} onSelect={setSelectedId} onMarkPass={id => handleMarkQA(id, 'PASS')} onMarkFail={id => handleMarkQA(id, 'FAIL')} onReplay={handleReplay} busyId={busyId} />}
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
