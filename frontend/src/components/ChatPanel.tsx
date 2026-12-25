import { type FormEvent } from 'react'
import { REPLAY_SCENARIOS } from '../data/replayScenarios'
import { Icon } from './Icons'
import { StatusBadge } from './StatusBadge'

export type ChatMessage = {
  id: string; role: 'customer' | 'agent' | 'system'; text: string; timestamp: string
  traceId?: string; tools?: { name: string; status: string }[]; simulated?: boolean
}

type Props = {
  mode: 'live' | 'replay'; messages: ChatMessage[]; input: string; customerId: string; typing: boolean
  onInput: (val: string) => void; onCustomerId: (val: string) => void
  onSend: (text: string, scenarioId?: string) => void; onSelectTrace: (id: string) => void
}

const SCENARIO_DOT: Record<string, string> = {
  pass: 'bg-emerald-500',
  'false-claim': 'bg-rose-500',
  'missing-evidence': 'bg-amber-500',
  'role-drift': 'bg-violet-500',
  'retry-loop': 'bg-cyan-500',
}

/** Theme-aware Customer Support chat panel adapting cleanly to Platinum and Obsidian modes. */
export function ChatPanel({ mode, messages, input, customerId, typing, onInput, onCustomerId, onSend, onSelectTrace }: Props) {
  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    try { onSend(input) } catch { /* Handled by LiveDemo notification state */ }
  }

  return (
    <section className="chat-desk flex h-[700px] flex-col overflow-hidden rounded-[20px]" aria-label="Customer Support Agent Chat">
      {/* Studio desk header with agent badge & mode status */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--metal-border)] bg-[var(--metal-elevated)]/60 px-5 py-3.5">
        <div className="flex items-center gap-3">
          <span className="grid size-9 place-items-center rounded-xl border border-cyan-500/35 bg-cyan-500/10 text-[var(--accent-cyan)]">
            <Icon name="activity" size={18} />
          </span>
          <div>
            <p className="font-display text-[15px] font-semibold tracking-tight">AI Customer Support Desk</p>
            <p className="font-mono text-[11.5px] text-[var(--metal-muted)]">{mode === 'live' ? 'AI Support Agent · FastAPI /chat' : 'Replay Backup · Deterministic Sim'}</p>
          </div>
        </div>
        <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-semibold uppercase ${mode === 'live' ? 'badge-pos' : 'badge-warn'}`}>
          {mode === 'live' ? 'Live' : 'Replay Backup'}
        </span>
      </div>

      {/* Optional customer memory identifier passed to POST /chat for repeat-issue triage */}
      <div className="flex flex-wrap items-center gap-2 border-b border-[var(--metal-border)] bg-[var(--metal-elevated)]/40 px-4 py-2 text-xs">
        <label htmlFor="demo-customer-id" className="font-mono text-[11px] uppercase tracking-wider text-[var(--metal-muted)]">
          Customer ID
        </label>
        <input
          id="demo-customer-id"
          value={customerId}
          onChange={e => onCustomerId(e.target.value)}
          disabled={typing}
          placeholder="Optional (e.g. cust_101) for memory"
          className="min-h-8 flex-1 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-surface)] px-2.5 font-mono text-xs text-[var(--metal-ink)] placeholder:text-[var(--metal-muted)] outline-none focus:border-[var(--accent-cyan)]"
        />
      </div>

      {/* Color-coded scenario chips let judges trigger each failure case in 1 click */}
      <div className="border-b border-[var(--metal-border)] bg-[var(--metal-chart-well)]/70 px-4 py-3">
        <p className="mb-2 font-mono text-[11px] font-medium uppercase tracking-wider text-[var(--metal-muted)]">Quick test scenarios</p>
        <div className="flex flex-wrap gap-1.5">
          {REPLAY_SCENARIOS.map(s => (
            <button key={s.id} type="button" disabled={typing} onClick={() => onSend(s.prompt, s.id)} className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--metal-ink)] transition hover:border-zinc-400 hover:bg-[var(--metal-elevated)] disabled:opacity-50">
              <span className={`size-2 rounded-full ${SCENARIO_DOT[s.id] ?? 'bg-zinc-400'}`} />
              {s.label}
            </button>
          ))}
        </div>
      </div>

      {/* Scrollable conversation stream */}
      <div className="flex-1 space-y-3.5 overflow-y-auto p-4 sm:p-5">
        {messages.map(m => (
          <div key={m.id} className={`flex flex-col ${m.role === 'customer' ? 'items-end' : 'items-start'}`}>
            <div className={`max-w-[90%] rounded-2xl px-4 py-3 text-[14.5px] leading-relaxed shadow-sm ${
              m.role === 'customer' ? 'chat-bubble-user' : m.role === 'system' ? 'badge-neg border' : 'chat-bubble-agent'
            }`}>
              <p className="break-words">{m.text}</p>
              {m.tools && m.tools.length > 0 && (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-[var(--metal-border)] pt-2">
                  <span className="font-mono text-[11px] uppercase text-[var(--metal-muted)]">Tools:</span>
                  {m.tools.map((tool, i) => <StatusBadge key={i} value={`${tool.name}: ${tool.status}`} />)}
                </div>
              )}
            </div>
            <div className="mt-1 flex items-center gap-2 px-1 font-mono text-[11px] text-[var(--metal-muted)]">
              <span>{m.role === 'customer' ? 'Customer' : m.role === 'system' ? 'System' : 'Agent'} · {m.timestamp}</span>
              {m.traceId && (
                <button type="button" onClick={() => onSelectTrace(m.traceId!)} className="rounded border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-1.5 py-0.5 text-[var(--accent-cyan)] hover:brightness-95">
                  {m.traceId}{m.simulated ? ' · sim' : ''}
                </button>
              )}
            </div>
          </div>
        ))}
        {typing && (
          <div className="inline-flex items-center gap-2 rounded-xl border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-2 font-mono text-xs text-[var(--accent-cyan)]">
            <span className="size-2 animate-ping rounded-full bg-[var(--accent-cyan)]" />
            Support agent executing tools &amp; composing reply…
          </div>
        )}
      </div>

      {/* Composer dock */}
      <form onSubmit={handleSubmit} className="flex items-center gap-2 border-t border-[var(--metal-border)] bg-[var(--metal-elevated)]/80 p-3.5">
        <input value={input} onChange={e => onInput(e.target.value)} disabled={typing} aria-label="Customer message" placeholder={mode === 'live' ? 'Ask the live support agent anything…' : 'Type any message (mapped to Replay Backup)…'} className="min-h-11 flex-1 rounded-xl border border-[var(--metal-border)] bg-[var(--metal-surface)] px-3.5 text-[14.5px] text-[var(--metal-ink)] placeholder:text-[var(--metal-muted)] outline-none focus:border-[var(--accent-cyan)]" />
        <button type="submit" disabled={typing || !input.trim()} className="metal-chrome-btn inline-flex min-h-11 items-center gap-1.5 rounded-xl px-4 text-[13px] font-semibold disabled:opacity-45">
          Send <Icon name="arrow" size={14} />
        </button>
      </form>
    </section>
  )
}
