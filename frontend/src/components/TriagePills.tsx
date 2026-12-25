import { type TriageInfo } from '../api/client'

const PRIORITY_TONE: Record<string, string> = {
  P0: 'badge-neg',
  P1: 'badge-warn',
  P2: 'badge-pos',
}

const SENTIMENT_TONE: Record<string, string> = {
  frustrated: 'badge-neg',
  negative: 'badge-warn',
  positive: 'badge-pos',
  neutral: 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]',
}

/** Compact priority (P0/P1/P2) and VADER sentiment pills for QA triage and Live Demo. */
export function TriagePills({ triage, showReason = false }: { triage?: TriageInfo; showReason?: boolean }) {
  if (!triage) return null
  const { priority, sentiment, sentimentScore, escalate, reason, hasCustomerMemory, historyTurns, pastFailures } = triage
  // Format numeric VADER score safely for hover tooltip context.
  const scoreTip = (() => {
    try {
      return sentimentScore !== undefined ? `VADER score: ${sentimentScore}` : undefined
    } catch {
      return undefined
    }
  })()

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-1.5">
        {priority && (
          <span
            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[11px] font-semibold uppercase ${PRIORITY_TONE[priority] ?? 'border-[var(--metal-border)] bg-[var(--metal-elevated)] text-[var(--metal-muted)]'}`}
          >
            {priority === 'P0' && <span className="size-1.5 animate-pulse rounded-full bg-current" />}
            {priority}{escalate ? ' · Escalate' : ''}
          </span>
        )}
        {sentiment && (
          <span
            title={scoreTip}
            className={`inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[11px] font-medium capitalize ${SENTIMENT_TONE[sentiment] ?? SENTIMENT_TONE.neutral}`}
          >
            {sentiment}
          </span>
        )}
        {pastFailures !== undefined && pastFailures > 0 && (
          <span className="badge-neg inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase">
            Repeat Failure · {priority === 'P0' ? 'P0' : `${pastFailures}×`}
          </span>
        )}
        {hasCustomerMemory && (
          <span className="inline-flex items-center rounded-full border border-cyan-500/35 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] font-medium text-[var(--accent-cyan)]">
            Memory · {historyTurns ?? 0} prior
          </span>
        )}
      </div>
      {showReason && reason && (
        <p className="text-xs text-[var(--metal-muted)]">{reason}</p>
      )}
    </div>
  )
}
