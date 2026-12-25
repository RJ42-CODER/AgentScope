import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ingest, type IngestSummary } from '../api/client'
import { Icon } from './Icons'

type Props = {
  isLive: boolean
  onClose: () => void
  onImported: (rawContent?: string, fileName?: string, summary?: IngestSummary) => void
}

// Enforce backend upload allowlist (.json/.csv, 2 MB cap) matching backend/main.py.
const MAX_BYTES = 2 * 1024 * 1024
const VALID_EXT = /\.(json|csv)$/i

/** Modal for drag-and-drop log ingestion (.json/.csv) and raw JSON evaluation. */
export function ImportLogsModal({ isLive, onClose, onImported }: Props) {
  const [file, setFile] = useState<File | null>(null)
  const [jsonText, setJsonText] = useState('')
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [busy, setBusy] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => { const d = dialogRef.current; d?.showModal(); return () => d?.close() }, [])

  /** Validate extension and 2 MB cap client-side before sending to /ingest. */
  function pickFile(next?: File) {
    if (!next) return
    if (!VALID_EXT.test(next.name)) { setError('Unsupported format. Choose a .json or .csv file.'); return }
    if (!next.size || next.size > MAX_BYTES) { setError('File must be nonempty and under 2 MB.'); return }
    setError(''); setJsonText(''); setFile(next)
  }

  /** Submit either the chosen file or validated pasted JSON inside try/catch. */
  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    let upload = file
    if (!upload && jsonText.trim()) {
      upload = new File([jsonText], 'pasted-logs.json', { type: 'application/json' })
      if (upload.size > MAX_BYTES) { setError('Pasted JSON exceeds the 2 MB limit.'); return }
      try {
        const parsed = JSON.parse(jsonText)
        if (!parsed || typeof parsed !== 'object') throw new Error('Invalid JSON')
      } catch {
        setError('Paste a valid JSON object or array.')
        return
      }
    }
    if (!upload) { setError('Drop a file or paste raw JSON first.'); return }

    setBusy(true); setError('')
    try {
      if (isLive) {
        const summary = await ingest(upload)
        onImported(undefined, upload.name, summary)
      } else {
        const content = await upload.text()
        onImported(content, upload.name)
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : ''
      setError(
        msg === '413'
          ? 'Backend rejected the file: payload exceeds 2 MB limit.'
          : /^\d+$/.test(msg) && Number(msg) < 500
            ? 'Backend rejected this file format or schema.'
            : 'Could not reach the ingestion endpoint. Check that FastAPI is running on port 8000.'
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-label="Import logs"
      onCancel={e => { e.preventDefault(); if (!busy) onClose() }}
      onClick={e => { if (e.target === e.currentTarget && !busy) onClose() }}
      className="fixed inset-0 m-auto max-h-[calc(100dvh-32px)] w-[calc(100%-32px)] max-w-[520px] overflow-auto rounded-[18px] border border-[var(--metal-border)] bg-[var(--metal-canvas)] text-[var(--metal-ink)] shadow-2xl backdrop:bg-black/60"
    >
      <div className="flex items-center justify-between border-b border-[var(--metal-border)] bg-[var(--metal-rail)] px-5 py-3.5">
        <h2 className="font-display text-lg font-semibold">Import interaction logs</h2>
        <button type="button" disabled={busy} onClick={onClose} aria-label="Close modal" className="grid size-9 place-items-center rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)]">
          <Icon name="close" size={16} />
        </button>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4 p-5 sm:p-6">
        <p className="text-sm text-[var(--metal-muted)]">
          Upload raw traces for Stage 1 sanitization, schema mapping, and 4-pillar assessment.
        </p>
        <input ref={fileInputRef} type="file" accept=".json,.csv" hidden onChange={e => { pickFile(e.target.files?.[0]); e.target.value = '' }} />

        <button
          type="button"
          disabled={busy}
          onClick={() => fileInputRef.current?.click()}
          onDragOver={e => { e.preventDefault(); if (!busy) setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={e => {
            e.preventDefault(); setDragging(false)
            if (!busy) {
              if (e.dataTransfer.files.length > 1) setError('Upload one file at a time.')
              else pickFile(e.dataTransfer.files[0])
            }
          }}
          className={`flex min-h-32 w-full flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-[var(--metal-border)] p-4 text-center transition ${dragging ? 'bg-[var(--metal-elevated)] ring-2 ring-zinc-500' : 'bg-[var(--metal-elevated)]/60 hover:bg-[var(--metal-elevated)]'
            }`}
        >
          <Icon name={file ? 'file' : 'upload'} size={22} />
          <strong className="max-w-full text-sm break-all">{file?.name || 'Drop a log file or click to browse'}</strong>
          <span className="font-mono text-xs text-[var(--metal-muted)]">.json or .csv · max 2 MB</span>
        </button>

        <label className="block text-sm font-semibold">
          Or paste raw JSON
          <textarea
            value={jsonText}
            disabled={busy}
            onChange={e => { setJsonText(e.target.value); setFile(null); setError('') }}
            rows={5}
            placeholder='{"trace_id": "tr_demo_01", "user_query": "...", "agent_response": "..."}'
            className="mt-2 block w-full resize-y rounded-xl border border-[var(--metal-border)] bg-[var(--metal-elevated)] p-3 font-mono text-xs font-normal outline-none focus:ring-2 focus:ring-zinc-500"
          />
        </label>

        {error && <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs font-medium text-rose-600">{error}</p>}

        <div className="flex justify-end gap-2">
          <button type="button" disabled={busy} onClick={onClose} className="min-h-10 rounded-lg border border-[var(--metal-border)] bg-[var(--metal-elevated)] px-4 text-sm font-semibold">Cancel</button>
          <button type="submit" disabled={busy} className="metal-chrome-btn inline-flex min-h-10 items-center gap-2 rounded-lg px-4 text-sm font-semibold disabled:opacity-60">
            <Icon name="upload" size={15} /> {busy ? 'Evaluating…' : 'Ingest & evaluate'}
          </button>
        </div>
      </form>
    </dialog>
  )
}
