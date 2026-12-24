import { type FormEvent } from 'react'
import { REPLAY_SCENARIOS } from '../data/replayScenarios'
import { Icon } from './Icons'
import { StatusBadge } from './StatusBadge'

export type ChatMessage = {
  id: string; role: 'customer' | 'agent' | 'system'; text: string; timestamp: string
  traceId?: string; tools?: { name: string; status: string }[]; simulated?: boolean
}

type Props = {
  mode: 'live' | 'replay'; messages: ChatMessage[]; input: string; typing: boolean
  onInput: (val: string) => void; onSend: (text: string, scenarioId?: string) => void
  onSelectTrace: (id: string) => void
}

const SCENARIO_DOT: Record<string, string> = {
  pass: 'bg-emerald-400',
  'false-claim': 'bg-rose-400',
  'missing-evidence': 'bg-amber-400',
  'role-drift': 'bg-violet-400',
  'retry-loop': 'bg-cyan-400',
}

/** Monochrome dark Customer Support chat panel for Live Mode and Replay Backup demos. */
export function ChatPanel({ mode, messages, input, typing, onInput, onSend, onSelectTrace }: Props) {
  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    try { onSend(input) } catch { /* Handled by LiveDemo notification state */ }
  }

  return (
    <section className="dark-surface flex h-[690px] flex-col overflow-hidden rounded-[20px] border border-[#323644] bg-[radial-gradient(ellipse_at_top_left,#1e222d_0%,#12141b_45%,#0b0c10_100%)] text-white shadow-[0_14px_34px_rgba(0,0,0,0.45),inset_0_1px_0_rgba(255,255,255,0.08)]" aria-label="Customer Support Agent Chat">
      {/* Studio desk header with agent badge & mode status */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 bg-white/[0.02] px-5 py-3.5">
        <div className="flex items-center gap-3">
          <span className="grid size-9 place-items-center rounded-xl border border-cyan-400/30 bg-cyan-500/10 text-cyan-300">
            <Icon name="activity" size={17} />
          </span>
          <div>
            <p className="font-display text-sm font-semibold tracking-tight">AI Customer Support Desk</p>
            <p className="font-mono text-[11px] text-zinc-400">{mode === 'live' ? 'Groq Support Agent · FastAPI /chat' : 'Replay Backup · Deterministic Sim'}</p>
          </div>
        </div>
        <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${mode === 'live' ? 'badge-pos' : 'badge-warn'}`}>
          {mode === 'live' ? 'Live' : 'Replay Backup'}
        </span>
      </div>

      {/* Color-coded scenario chips let judges trigger each failure case in 1 click */}
      <div className="border-b border-white/10 bg-black/25 px-4 py-2.5">
        <p className="mb-1.5 font-mono text-[10px] uppercase tracking-wider text-zinc-400">Quick test scenarios</p>
        <div className="flex flex-wrap gap-1.5">
          {REPLAY_SCENARIOS.map(s => (
            <button key={s.id} type="button" disabled={typing} onClick={() => onSend(s.prompt, s.id)} className="inline-flex items-center gap-1.5 rounded-lg border border-white/12 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:border-white/25 hover:bg-white/10 disabled:opacity-50">
              <span className={`size-1.5 rounded-full ${SCENARIO_DOT[s.id] ?? 'bg-zinc-400'}`} />
              {s.label}
            </button>
          ))}
        </div>
      </div>

      {/* Scrollable conversation stream */}
      <div className="flex-1 space-y-3.5 overflow-y-auto p-4 sm:p-5">
        {messages.map(m => (
          <div key={m.id} className={`flex flex-col ${m.role === 'customer' ? 'items-end' : 'items-start'}`}>
            <div className={`max-w-[90%] rounded-2xl border px-4 py-3 text-sm leading-relaxed shadow-sm ${
              m.role === 'customer'
                ? 'border-white/30 bg-[linear-gradient(180deg,#ffffff,#e4e7ee)] text-zinc-950'
                : m.role === 'system'
                  ? 'border-rose-400/35 bg-rose-500/12 text-rose-100'
                  : 'border-white/12 bg-[linear-gradient(180deg,rgba(255,255,255,0.07),rgba(255,255,255,0.03))] text-zinc-100'
            }`}>
              <p className="break-words">{m.text}</p>
              {m.tools && m.tools.length > 0 && (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-white/10 pt-2">
                  <span className="font-mono text-[10px] uppercase text-zinc-400">Tools:</span>
                  {m.tools.map((tool, i) => <StatusBadge key={i} value={`${tool.name}: ${tool.status}`} />)}
                </div>
              )}
            </div>
            <div className="mt-1 flex items-center gap-2 px-1 font-mono text-[10px] text-zinc-400">
              <span>{m.role === 'customer' ? 'Customer' : m.role === 'system' ? 'System' : 'Agent'} · {m.timestamp}</span>
              {m.traceId && (
                <button type="button" onClick={() => onSelectTrace(m.traceId!)} className="rounded bg-white/5 px-1.5 py-0.5 text-cyan-300 hover:bg-white/12">
                  {m.traceId}{m.simulated ? ' · sim' : ''}
                </button>
              )}
            </div>
          </div>
        ))}
        {typing && (
          <div className="inline-flex items-center gap-2 rounded-xl border border-cyan-400/25 bg-cyan-500/10 px-3.5 py-2 font-mono text-xs text-cyan-200">
            <span className="size-2 animate-ping rounded-full bg-cyan-400" />
            Support agent executing tools &amp; composing reply…
          </div>
        )}
      </div>

      {/* Composer dock */}
      <form onSubmit={handleSubmit} className="flex items-center gap-2 border-t border-white/10 bg-black/40 p-3.5">
        <input value={input} onChange={e => onInput(e.target.value)} disabled={typing} aria-label="Customer message" placeholder={mode === 'live' ? 'Ask the live support agent anything…' : 'Type any message (mapped to Replay Backup)…'} className="min-h-10 flex-1 rounded-xl border border-white/15 bg-white/[0.06] px-3.5 text-sm text-white placeholder:text-zinc-400 outline-none focus:border-cyan-400/60" />
        <button type="submit" disabled={typing || !input.trim()} className="inline-flex min-h-10 items-center gap-1.5 rounded-xl bg-[linear-gradient(180deg,#ffffff,#dfe3ec)] px-4 text-xs font-semibold text-zinc-950 shadow transition hover:brightness-95 disabled:opacity-45">
          Send <Icon name="arrow" size={14} />
        </button>
      </form>
    </section>
  )
}
