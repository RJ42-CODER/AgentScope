import { Icon } from './Icons'

/** Notification payload surfaced by API actions, QA overrides, and upload checks. */
export type ToastItem = { kind: 'success' | 'error' | 'info'; message: string }

/** Dismissible status toast used for safe API and upload feedback without raw stack traces. */
export function Toast({ toast, onDismiss }: { toast: ToastItem | null; onDismiss: () => void }) {
  if (!toast) return null

  // Select monochrome obsidian accent border based on notification severity.
  const accent =
    toast.kind === 'error'
      ? 'border-rose-500/50 bg-[#1c1013] text-rose-100'
      : toast.kind === 'success'
        ? 'border-emerald-500/45 bg-[#0f1a15] text-emerald-100'
        : 'border-[#4a4f5c] bg-[#16181f] text-zinc-100'

  const handleClose = () => {
    try {
      onDismiss()
    } catch {
      // Ignore dismiss handler errors if parent state is already unmounting.
    }
  }

  return (
    <div role="status" className={`fixed right-4 bottom-4 z-50 flex max-w-[calc(100%-32px)] items-center gap-3 rounded-xl border px-4 py-2.5 text-sm font-medium shadow-2xl ${accent}`}>
      <Icon name={toast.kind === 'error' ? 'alert' : toast.kind === 'success' ? 'check' : 'activity'} size={16} />
      <span>{toast.message}</span>
      <button type="button" onClick={handleClose} aria-label="Dismiss notification" className="grid size-8 shrink-0 place-items-center rounded-lg hover:bg-white/10">
        <Icon name="close" size={15} />
      </button>
    </div>
  )
}
