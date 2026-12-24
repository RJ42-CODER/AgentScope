import { asText, type Trace } from '../api/client'
import { StatusBadge } from './StatusBadge'

/** Side-by-side comparison contrasting actual tool output against the agent reply. */
export function TruthClaimDiffCard({ trace }: { trace: Trace }) {
  // Format recorded tool outputs safely in case a trace contains non-serializable values.
  let evidenceText = 'No tool execution output recorded.'
  let hasMismatch = false
  const truthStatus = trace.pillars[0]?.status || trace.overall
  try {
    const evidence = trace.tools.map(t => ({ name: t.name, status: t.status, result: t.output }))
    if (evidence.length) evidenceText = asText(evidence)
    hasMismatch = /FALSE CLAIM|VIOLATION|DRIFT/.test(`${truthStatus} ${trace.overall}`)
  } catch {
    evidenceText = 'Unable to serialize tool execution output.'
  }

  return (
    <section className="space-y-3" aria-label="Truth vs. Claim comparison">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-3.5 py-2.5">
        <span className="font-display text-sm font-semibold">Truth vs. Claim Diff</span>
        <StatusBadge value={truthStatus} />
      </div>

      {/* Explicit policy violations flagged by the 4-pillar assessment engine */}
      {trace.violations.length > 0 && (
        <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 p-3 text-xs leading-relaxed">
          <p className="font-mono font-semibold uppercase tracking-wide">Policy &amp; Truth Violations</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-4">
            {trace.violations.map((v, i) => <li key={i}>{v}</li>)}
          </ul>
        </div>
      )}

      {/* Side-by-side evidence vs. agent claim (rendered safely as JSX text to block XSS) */}
      <div className="grid items-stretch gap-3 sm:grid-cols-2">
        <div className="min-w-0 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-3.5">
          <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">What Tool Actually Returned</p>
          <pre className="mt-2 max-h-56 overflow-auto font-mono text-xs leading-relaxed whitespace-pre-wrap break-all">
            {evidenceText}
          </pre>
        </div>

        <div className={`min-w-0 rounded-xl border p-3.5 ${hasMismatch ? 'border-rose-500/40 bg-rose-500/5' : 'border-[var(--metal-border)] bg-[var(--metal-elevated)]'}`}>
          <p className="font-mono text-[11px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">What Agent Told User</p>
          <p className="mt-2 text-sm leading-relaxed break-words">
            {trace.response || 'No agent response recorded.'}
          </p>
        </div>
      </div>
    </section>
  )
}
