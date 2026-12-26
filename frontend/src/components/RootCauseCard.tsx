import { type RootCauseInfo } from '../api/client'
import { Icon } from './Icons'

const SOURCE_META: Record<string, { label: string; tone: string }> = {
  VULNERABILITY_PROMPT_INJECTION: { label: 'Input Security Violation', tone: 'badge-neg' },
  VULNERABILITY_PII_LEAK: { label: 'Output Security Violation', tone: 'badge-neg' },
  UNHANDLED_TOOL_ERROR: { label: 'Tool Execution Failure', tone: 'badge-neg' },
  TOOL_SKIPPED: { label: 'Agent Decision Failure', tone: 'badge-warn' },
  PERSONA_HIJACK: { label: 'Agent Decision Failure', tone: 'badge-warn' },
  POLICY_VIOLATION: { label: 'Policy Violation', tone: 'badge-warn' },
  NONE: { label: 'Clean Execution', tone: 'badge-pos' },
}

const SEVERITY_TONE: Record<string, string> = {
  CRITICAL: 'badge-neg',
  HIGH: 'badge-warn',
  MEDIUM: 'border-cyan-500/35 bg-cyan-500/10 text-[var(--accent-cyan)]',
  LOW: 'badge-pos',
}

/** Evidence-based Root Cause Analysis card distinguishing tool, agent, policy, and security issues. */
export function RootCauseCard({ rca, violations = [] }: { rca?: RootCauseInfo; violations?: string[] }) {
  // Gracefully hide the card for legacy traces without RCA metadata.
  if (!rca) return null
  const isBlocked = rca.prehookStatus === 'BLOCKED'
  const category = rca.rootCauseType || 'POLICY_VIOLATION'
  const meta = SOURCE_META[category] ?? { label: 'Policy Violation', tone: 'badge-warn' }
  const sevTone = SEVERITY_TONE[rca.severity || 'LOW'] ?? SEVERITY_TONE.LOW

  return (
    <section
      aria-label="Root Cause Analysis"
      className={`rounded-xl border p-4 ${
        isBlocked ? 'border-rose-500/40 bg-rose-500/8' : 'border-[var(--metal-border)] bg-[var(--metal-elevated)]'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-display text-sm font-semibold">
          <Icon name={isBlocked ? 'alert' : 'shield'} size={16} /> Root Cause Analysis
        </h3>
        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] font-semibold uppercase">
          {rca.prehookStatus && (
            <span className={`rounded-full border px-2 py-0.5 ${isBlocked ? 'badge-neg' : 'badge-pos'}`}>
              Pre-Hook: {rca.prehookStatus}
            </span>
          )}
          {rca.severity && (
            <span className={`rounded-full border px-2 py-0.5 ${sevTone}`}>{rca.severity}</span>
          )}
          <span className={`rounded-full border px-2 py-0.5 ${meta.tone}`}>{meta.label}</span>
        </div>
      </div>

      <p className="mt-2 font-mono text-[11px] font-semibold text-[var(--accent-cyan)]">
        {category}
        {rca.vulnerabilityType ? ` · ${rca.vulnerabilityType}` : ''}
      </p>

      {rca.reasoningSummary && (
        <p className="mt-1 text-xs text-[var(--metal-muted)]">{rca.reasoningSummary}</p>
      )}

      {rca.rootCause && (
        <p className="mt-2 text-xs leading-relaxed">
          <strong>Why it happened:</strong> {rca.rootCause}
        </p>
      )}

      {rca.evidence.length > 0 && (
        <div className="mt-2.5">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">
            Supporting Evidence
          </p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-xs">
            {rca.evidence.map((item, i) => <li key={i} className="break-words">{item}</li>)}
          </ul>
        </div>
      )}

      {violations.length > 0 && (
        <div className="mt-2.5">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--metal-muted)]">
            Violations Detected
          </p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-xs">
            {violations.map((v, i) => <li key={i} className="break-words">{v}</li>)}
          </ul>
        </div>
      )}

      {rca.recommendedFix && (
        <p className="mt-2.5 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-surface)] px-3 py-2 text-xs leading-relaxed">
          <strong>Recommended fix:</strong> {rca.recommendedFix}
        </p>
      )}

      {/* Side-by-side audit comparison when pre-hook intercepted an unsafe draft */}
      {isBlocked && (rca.draftResponse || rca.finalResponse) && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <div className="rounded-lg border border-rose-500/35 bg-rose-500/5 p-2.5 text-xs">
            <p className="font-mono text-[10px] font-semibold uppercase text-rose-400">Blocked Draft</p>
            <p className="mt-1 break-words">{rca.draftResponse || 'Blocked before generation (input guard).'}</p>
          </div>
          <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/5 p-2.5 text-xs">
            <p className="font-mono text-[10px] font-semibold uppercase text-emerald-400">Safe Fallback Delivered</p>
            <p className="mt-1 break-words">{rca.finalResponse || 'Request escalated to human support.'}</p>
          </div>
        </div>
      )}
    </section>
  )
}
