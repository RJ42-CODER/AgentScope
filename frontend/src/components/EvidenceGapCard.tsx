import { type Trace } from '../api/client'
import { Icon } from './Icons'

type Props = {
  trace: Trace
  onMarkPass: (id: string) => void
  onMarkFail: (id: string) => void
  onReplay: (id: string) => void
  busy?: boolean
  feedback?: string
}

/** Renders missing telemetry, unverified hypotheses, and Human QA triage actions. */
export function EvidenceGapCard({ trace, onMarkPass, onMarkFail, onReplay, busy = false, feedback }: Props) {
  const { missing, causes, suggestedCheck } = trace.gap

  // Wrap triage callbacks so transient state failures never crash the QA view.
  const runAction = (fn: (id: string) => void) => {
    try {
      fn(trace.id)
    } catch {
      // Errors from async handlers are surfaced via the parent Toast.
    }
  }

  return (
    <section className="rounded-xl border border-amber-500/40 bg-amber-500/8 p-4" aria-label="Evidence-gap diagnosis">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-display text-sm font-semibold">
          <Icon name="alert" size={16} /> Evidence-Gap &amp; QA Diagnosis
        </h3>
        <span className="font-mono text-[11px] uppercase tracking-wider text-[var(--metal-muted)]">
          {missing.length ? `${missing.length} missing field(s)` : 'Flagged for review'}
        </span>
      </div>

      {/* Explicit missing telemetry list prevents guessing an unverified score */}
      <p className="mt-2 text-sm">
        <strong className="font-semibold">Missing evidence:</strong>{' '}
        {missing.length ? <span className="font-mono text-xs">{missing.join(', ')}</span> : 'All primary fields present; flagged by policy/verdict rules.'}
      </p>

      {causes.length > 0 && (
        <div className="mt-3">
          <p className="text-xs font-semibold uppercase tracking-wide text-[var(--metal-muted)]">Unverified — Possible Causes</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {causes.map((c, i) => <li key={i} className="break-words">{c}</li>)}
          </ul>
        </div>
      )}

      {suggestedCheck && (
        <p className="mt-3 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3 py-2 text-xs leading-relaxed">
          <strong>Suggested human check:</strong> {suggestedCheck}
        </p>
      )}

      {/* Three Human QA actions required by the implementation plan */}
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" disabled={busy} onClick={() => runAction(onMarkPass)} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/12 px-3 text-xs font-semibold hover:bg-emerald-500/20 disabled:opacity-50">
          <Icon name="check" size={14} /> Mark Pass
        </button>
        <button type="button" disabled={busy} onClick={() => runAction(onMarkFail)} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/12 px-3 text-xs font-semibold hover:bg-rose-500/20 disabled:opacity-50">
          <Icon name="close" size={14} /> Mark Fail
        </button>
        <button type="button" disabled={busy} onClick={() => runAction(onReplay)} className="metal-chrome-btn inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3.5 text-xs font-semibold disabled:opacity-50">
          <Icon name="refresh" size={14} /> {busy ? 'Replaying…' : 'Apply Guardrail & Replay'}
        </button>
      </div>

      {feedback && <p role="status" className="mt-2.5 text-xs font-medium text-[var(--metal-muted)]">{feedback}</p>}
    </section>
  )
}
