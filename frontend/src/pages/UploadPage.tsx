import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { ArrowRight, CalendarClock, CheckCircle2, FileText, FileUp, Loader2, X, XCircle } from 'lucide-react'
import { casesApi, documentsApi, type UploadStatus } from '@/services/api'
import { insertNewCase, recordUploadCompleted } from '@/lib/caseCache'
import { Button } from '@/components/ui/Button'
import { PageHeader } from '@/components/ui/PageHeader'
import { displayCaseName, courtLabel, formatCount, relativeTime, yearOf } from '@/lib/caseMeta'
import { Skeleton } from '@/components/ui/Skeleton'
import { cn } from '@/utils/cn'

// The real backend processing stages, in order (document_processor.py).
const STAGES: { key: UploadStatus['status']; label: string; detail: string }[] = [
  { key: 'extracting', label: 'Extracting text', detail: 'Reading the judgment' },
  { key: 'chunking', label: 'Understanding legal structure', detail: 'Splitting by sections and paragraphs' },
  { key: 'extracting_entities', label: 'Extracting entities', detail: 'Court, judges, statutes and dates' },
  { key: 'embedding', label: 'Creating semantic embeddings', detail: 'LegalBERT vectors for every passage' },
  { key: 'indexing', label: 'Building knowledge index', detail: 'Making passages searchable' },
]

// 'queued' is a real backend status (set the instant the upload is accepted,
// before the background task even starts) — it just isn't one of the
// pipeline stages shown above, since nothing has actually started yet.
function isQueued(status: UploadStatus['status'] | undefined) {
  return status === 'queued'
}

// Mirrors the backend: documents.py ALLOWED_TYPES and settings.MAX_UPLOAD_SIZE_MB.
// Legacy .doc is accepted by the API but python-docx can only read .docx, so a
// .doc upload would always fail at extraction — it is not offered here.
const MAX_UPLOAD_MB = 50
const ACCEPTED_EXTENSIONS = ['pdf', 'docx', 'txt']
const ACCEPT = ACCEPTED_EXTENSIONS.map((e) => `.${e}`).join(',')

/**
 * "What happens to your judgment": the real backend stages grouped into the
 * steps a reader cares about. Events are not built during upload (the
 * timeline is extracted the first time the Events tab is opened), so that
 * step is described, never shown as running.
 */
const STEPS: { title: string; text: string; stages: UploadStatus['status'][] }[] = [
  { title: 'Extract', text: 'The text of the judgment is read from your file.', stages: ['extracting'] },
  {
    title: 'Understand',
    text: 'It is split along its legal structure, and the court, judges, statutes and dates are identified.',
    stages: ['chunking', 'extracting_entities'],
  },
  { title: 'Index', text: 'Each passage is embedded with LegalBERT and added to the search index.', stages: ['embedding', 'indexing'] },
]

function fileKind(name: string): string {
  return (name.split('.').pop() ?? 'file').toUpperCase()
}

function validateFile(file: File): string | null {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  if (!ACCEPTED_EXTENSIONS.includes(ext)) return 'Unsupported file type. Upload a PDF, DOCX or TXT file.'
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) return `This file is larger than ${MAX_UPLOAD_MB} MB.`
  if (file.size === 0) return 'This file is empty.'
  return null
}

type StageState = 'done' | 'active' | 'failed' | 'pending'

function stageState(stageKey: UploadStatus['status'], status: UploadStatus): StageState {
  const order = STAGES.map((s) => s.key)
  const stageIdx = order.indexOf(stageKey)
  if (status.status === 'done') return 'done'
  if (status.status === 'failed') {
    const failedIdx = order.indexOf((status.failed_stage ?? '') as UploadStatus['status'])
    if (failedIdx < 0) return 'pending'
    return stageIdx < failedIdx ? 'done' : stageIdx === failedIdx ? 'failed' : 'pending'
  }
  const currentIdx = order.indexOf(status.status)
  if (stageIdx < currentIdx) return 'done'
  if (stageIdx === currentIdx) return 'active'
  return 'pending'
}

/** Completed stages out of the five real ones (stage-based, not a fake %). */
function completedStages(status: UploadStatus): number {
  if (status.status === 'done') return STAGES.length
  return STAGES.filter((s) => stageState(s.key, status) === 'done').length
}

type StepState = StageState | 'idle'

/** One grouped step's state from its real stages; 'idle' before any upload. */
export function stepState(stages: UploadStatus['status'][], status: UploadStatus | null): StepState {
  if (!status) return 'idle'
  if (isQueued(status.status)) return 'pending'
  const states = stages.map((k) => stageState(k, status))
  if (states.includes('failed')) return 'failed'
  if (states.every((x) => x === 'done')) return 'done'
  if (states.includes('active') || (states.includes('done') && states.includes('pending'))) return 'active'
  return 'pending'
}

/** Human, deliberately approximate wording for a backend time estimate. */
function formatRemaining(seconds: number): string {
  if (seconds < 10) return 'A few seconds'
  if (seconds < 60) return `About ${Math.round(seconds / 5) * 5} seconds`
  if (seconds < 600) {
    const m = Math.floor(seconds / 60)
    const s = Math.round((seconds % 60) / 10) * 10
    return s === 0 || s === 60 ? `~${s === 60 ? m + 1 : m} min` : `~${m} min ${s} sec`
  }
  return `~${Math.round(seconds / 60)} min`
}

function formatClock(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

// Upward corrections smaller than this are absorbed so the clock never
// jitters backwards; larger ones (a genuinely slower run) are shown.
const UPWARD_CORRECTION_S = 5

/**
 * mm:ss countdown driven by the backend's estimate. It ticks every second in
 * between status updates and re-syncs to the backend's figure on each one, so
 * it never drifts from the real progress. At zero it shows "Almost done…"
 * rather than going negative.
 */
function useCountdown(estimate: number | null | undefined): number | null {
  const [endAt, setEndAt] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (estimate == null) {
      setEndAt(null)
      return
    }
    const target = Date.now() + estimate * 1000
    setEndAt((prev) => {
      if (prev == null) return target
      const shown = Math.max(0, prev - Date.now())
      // Faster than shown -> follow it down; only clearly slower -> go up.
      return target < prev || target - Date.now() - shown > UPWARD_CORRECTION_S * 1000 ? target : prev
    })
  }, [estimate])

  useEffect(() => {
    if (endAt == null) return
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [endAt])

  return endAt == null ? null : Math.max(0, Math.ceil((endAt - now) / 1000))
}

function ProcessingEstimate({ status }: { status: UploadStatus }) {
  const remaining = useCountdown(status.estimated_seconds_remaining)
  const embedding = status.status === 'embedding' && !!status.chunks
  const embedded = Math.min(status.embedded_chunks ?? 0, status.chunks ?? 0)
  const pct = embedding ? Math.round((embedded / (status.chunks as number)) * 100) : 0
  const counting = remaining != null && remaining > 0

  return (
    <div className="rounded-lg border border-interactive/25 bg-accent/30 px-4 py-3.5 space-y-3">
      {embedding && (
        <div className="space-y-1.5">
          <div className="flex items-baseline justify-between gap-3 text-xs">
            <span className="text-muted-foreground">Embedding passages</span>
            <span className="tabular-nums text-foreground">
              {formatCount(embedded)} / {formatCount(status.chunks as number)}
            </span>
          </div>
          <div
            className="h-1 rounded-full bg-muted overflow-hidden"
            role="progressbar"
            aria-label="Passages embedded"
            aria-valuemin={0}
            aria-valuemax={status.chunks}
            aria-valuenow={embedded}
          >
            <div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${pct}%` }} />
          </div>
        </div>
      )}
      <div className="flex items-center justify-between gap-3">
        <span className="min-w-0 text-xs font-medium uppercase tracking-wider text-muted-foreground">
          {counting ? 'Time remaining' : 'Processing'}
        </span>
        {counting ? (
          <span
            className="shrink-0 font-serif text-2xl font-semibold text-foreground lining-nums tabular-nums"
            role="timer"
            aria-live="off"
            aria-label={`About ${formatRemaining(remaining).replace(/^~/, '')} remaining`}
          >
            {formatClock(remaining)}
          </span>
        ) : (
          <span className="shrink-0 whitespace-nowrap font-serif text-base font-semibold text-foreground">
            {remaining == null ? 'Estimating…' : 'Almost done…'}
          </span>
        )}
      </div>
    </div>
  )
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function UploadPage() {
  const [file, setFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [status, setStatus] = useState<UploadStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const qc = useQueryClient()
  const isDone = status?.status === 'done'
  // Rough pre-upload estimate from size/type only (backend-calibrated).
  const { data: preEstimate } = useQuery({
    queryKey: ['upload-estimate', file?.size, file?.name],
    queryFn: () => documentsApi.estimate(file!.size, file!.name),
    enabled: !!file && !status,
    staleTime: 60_000,
    retry: false,
  })
  const { data: newCase, isLoading: isLoadingCase } = useQuery({
    queryKey: ['case', status?.case_id],
    queryFn: () => casesApi.get(status!.case_id!),
    enabled: isDone && !!status?.case_id,
  })
  // The new judgment's record (already fetched for the panel below) goes
  // straight into the cached "most recent" lists, without its full text.
  useEffect(() => {
    if (!newCase) return
    const summary = { ...newCase, full_text: undefined }
    insertNewCase(qc, summary)
  }, [newCase, qc])

  function stopPolling() {
    if (pollRef.current) {
      clearInterval(pollRef.current)
      pollRef.current = null
    }
  }

  async function handleUpload() {
    if (!file) return
    setUploading(true)
    setError(null)
    // The upload POST itself (auth + file read, before the backend even
    // accepts the job) can take several seconds — without this, the panel
    // below stays on the pre-upload file-picker view for that whole time,
    // the one real gap where nothing visibly happens after clicking.
    // "queued" is the real status this request is genuinely in transit
    // toward, not a fabricated one.
    setStatus({ status: 'queued', filename: file.name })
    try {
      const { task_id } = await documentsApi.upload(file)

      /** Returns true once processing has reached a terminal state. */
      async function poll(): Promise<boolean> {
        try {
          const s = await documentsApi.status(task_id)
          setStatus(s)
          if (s.status === 'done' || s.status === 'failed') {
            stopPolling()
            // Totals change by exactly this judgment; lists refresh when shown.
            if (s.status === 'done') recordUploadCompleted(qc, s.chunk_count ?? s.chunks ?? 0)
            setUploading(false)
            return true
          }
          return false
        } catch {
          stopPolling()
          setUploading(false)
          setError('Lost connection while checking processing status.')
          return true
        }
      }

      // Poll once immediately (the backend already has a real "queued"
      // status waiting) instead of leaving the user looking at nothing for
      // up to 2 seconds until the first interval tick. Only start the
      // repeating poll if that first check didn't already finish — a tiny
      // document can complete before this line runs.
      const finished = await poll()
      if (!finished) {
        pollRef.current = setInterval(poll, 2000)
      }
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
      setError(typeof detail === 'string' ? detail : "We couldn't upload this file. Please try again.")
      setUploading(false)
      setStatus(null)
    }
  }

  function selectFile(next: File | null) {
    if (!next) return
    const problem = validateFile(next)
    setError(problem)
    setFile(problem ? null : next)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  function clearFile() {
    setFile(null)
    setError(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  function reset() {
    stopPolling()
    setFile(null)
    setStatus(null)
    setError(null)
    setUploading(false)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  return (
    <div className="mx-auto max-w-6xl space-y-8 p-4 sm:p-6 md:p-8">
      <PageHeader
        eyebrow="Documents"
        title="Add a Judgment"
        description="Add a judgment to your ChronoLegal knowledge base. ChronoLegal extracts its legal structure, identifies entities, creates semantic embeddings and makes it searchable for research."
      />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start">
        <div className="min-w-0">
          {!status && (
            <div className="legal-card space-y-4">
              {!file ? (
                <label
                  htmlFor="judgment-file"
                  onDragOver={(e) => {
                    e.preventDefault()
                    setDragOver(true)
                  }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault()
                    setDragOver(false)
                    selectFile(e.dataTransfer.files?.[0] ?? null)
                  }}
                  className={cn(
                    'flex flex-col items-center justify-center text-center gap-2 rounded-xl border px-6 py-12 sm:py-14 cursor-pointer transition-colors',
                    'focus-within:ring-2 focus-within:ring-ring',
                    dragOver
                      ? 'border-interactive bg-accent'
                      : 'border-dashed border-interactive/40 bg-accent/40 hover:bg-accent/70 hover:border-interactive/70',
                  )}
                >
                  <span className="w-11 h-11 rounded-full bg-card border border-interactive/30 flex items-center justify-center mb-1">
                    <FileUp className="w-5 h-5 text-interactive-ink" />
                  </span>
                  <span className="font-serif text-base font-semibold text-foreground">
                    {dragOver ? 'Drop to add this judgment' : 'Upload your judgment'}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    Drag &amp; drop your file here, or <span className="font-medium text-interactive-ink underline-offset-2 hover:underline">browse files</span>
                  </span>
                  <span className="text-xs text-muted-foreground mt-1">
                    PDF, DOCX or TXT · up to {MAX_UPLOAD_MB} MB
                  </span>
                  <input
                    id="judgment-file"
                    ref={fileInputRef}
                    type="file"
                    accept={ACCEPT}
                    className="sr-only"
                    onChange={(e) => selectFile(e.target.files?.[0] ?? null)}
                  />
                </label>
              ) : (
                <div className="rounded-xl border border-interactive/40 bg-accent/40 p-4 sm:p-5">
                  <div className="flex items-start gap-3">
                    <div className="w-10 h-10 rounded-lg bg-card border border-border flex items-center justify-center shrink-0">
                      <FileText className="w-5 h-5 text-interactive-ink" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-foreground break-all">{file.name}</p>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        {fileKind(file.name)} · {formatBytes(file.size)}
                      </p>
                      <p className="text-xs text-interactive-ink font-medium mt-2 flex items-center gap-1.5">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Ready to process
                      </p>
                      {preEstimate && (
                        <p className="text-xs text-muted-foreground mt-1">
                          Estimated processing time: {formatRemaining(Math.max(preEstimate.estimated_seconds, 1))}
                        </p>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={clearFile}
                      aria-label="Remove file"
                      className="w-8 h-8 rounded-lg flex items-center justify-center text-muted-foreground hover:text-destructive hover:bg-destructive/10 transition-colors shrink-0"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="mt-3 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
                  >
                    Change file
                  </button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept={ACCEPT}
                    className="sr-only"
                    tabIndex={-1}
                    onChange={(e) => selectFile(e.target.files?.[0] ?? null)}
                  />
                </div>
              )}

              {error && (
                <p role="alert" className="text-sm text-destructive flex items-start gap-2">
                  <XCircle className="w-4 h-4 mt-0.5 shrink-0" /> {error}
                </p>
              )}

              <Button
                onClick={handleUpload}
                disabled={!file || uploading}
                loading={uploading}
                size="lg"
                className="w-full gap-2"
              >
                {uploading ? 'Processing…' : 'Process Judgment'}
                {!uploading && file && <ArrowRight className="w-4 h-4" />}
              </Button>
            </div>

          )}

          {status && (
            <motion.div
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              className="legal-card space-y-5"
              aria-live="polite"
            >
              <div className="flex items-start gap-3">
                <div className="w-9 h-9 rounded-lg bg-interactive/10 flex items-center justify-center shrink-0">
                  <FileText className="w-4 h-4 text-interactive-ink" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-medium text-muted-foreground">
                    {isDone ? 'Judgment added' : status.status === 'failed' ? 'Processing stopped' : 'Adding judgment'}
                  </p>
                  <p className="text-sm font-medium text-foreground truncate">{status.filename}</p>
                </div>
                {!isDone && status.status !== 'failed' && !error && (
                  <span className="text-xs text-muted-foreground tabular-nums shrink-0 pt-0.5">
                    {isQueued(status.status)
                      ? 'Uploading…'
                      : `Step ${Math.min(completedStages(status) + 1, STAGES.length)} of ${STAGES.length}`}
                  </span>
                )}
              </div>

              {/* Stage-based progress: one segment per real backend stage. */}
              <div className="flex gap-1" aria-hidden="true">
                {STAGES.map((stage) => {
                  const state = stageState(stage.key, status)
                  return (
                    <div
                      key={stage.key}
                      className={cn(
                        'h-1.5 flex-1 rounded-full transition-colors duration-300',
                        state === 'done' && 'bg-primary',
                        state === 'active' && 'bg-interactive/40 animate-pulse',
                        state === 'failed' && 'bg-destructive',
                        state === 'pending' && 'bg-muted',
                      )}
                    />
                  )
                })}
              </div>

              {!isDone && status.status !== 'failed' && !error && <ProcessingEstimate status={status} />}

              {(status.status === 'failed' || error) && (
                <div className="rounded-lg border border-destructive/30 bg-destructive/5 p-4 space-y-3">
                  <div className="flex items-start gap-2.5">
                    <XCircle className="w-4 h-4 text-destructive mt-0.5 shrink-0" />
                    <div>
                      <p className="text-sm font-medium text-foreground">Something went wrong</p>
                      <p className="text-sm text-foreground/90">We couldn&apos;t process this judgment.</p>
                      <p className="text-sm text-muted-foreground mt-0.5">
                        {error || status.error || 'Please try again in a moment.'}
                      </p>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {file && (
                      <Button
                        size="sm"
                        onClick={() => {
                          stopPolling()
                          handleUpload()
                        }}
                      >
                        Try again
                      </Button>
                    )}
                    <Button size="sm" variant="secondary" onClick={reset}>
                      Choose another file
                    </Button>
                  </div>
                </div>
              )}

              {isDone && (
                <div className="rounded-lg border border-verify-supported/25 bg-verify-supported/[0.06] p-4 space-y-4">
                  <div>
                    <p className="text-sm font-medium text-foreground flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 text-verify-supported" />
                      Judgment added successfully
                    </p>
                    <p className="text-xs text-muted-foreground mt-1">
                      It has been added to your ChronoLegal knowledge base and is ready for research.
                    </p>
                  </div>

                  {isLoadingCase ? (
                    <p className="text-sm text-muted-foreground flex items-center gap-2">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      Finalizing case details…
                    </p>
                  ) : (
                    <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-3 text-sm">
                      <div className="sm:col-span-2">
                        <dt className="text-xs text-muted-foreground">Case</dt>
                        <dd className="text-foreground font-medium break-words">
                          {displayCaseName(newCase?.case_name ?? status.filename)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-xs text-muted-foreground">Court</dt>
                        <dd className="text-foreground">{courtLabel(newCase?.court) ?? 'Not recorded'}</dd>
                      </div>
                      <div>
                        <dt className="text-xs text-muted-foreground">Year</dt>
                        <dd className="text-foreground">{yearOf(newCase?.judgment_date) ?? 'Not recorded'}</dd>
                      </div>
                      <div className="sm:col-span-2">
                        <dt className="text-xs text-muted-foreground">Indexed</dt>
                        <dd className="text-foreground">
                          {formatCount(status.chunk_count ?? status.chunks)} chunks ready for research
                        </dd>
                      </div>
                    </dl>
                  )}

                  {status.case_id && (
                    <div className="flex flex-wrap items-center gap-2">
                      <Link to={`/cases/${status.case_id}`}>
                        <Button variant="secondary" size="sm">View Judgment</Button>
                      </Link>
                      <Link
                        to={`/chat?case=${status.case_id}&name=${encodeURIComponent(displayCaseName(newCase?.case_name ?? status.filename))}`}
                      >
                        <Button size="sm" className="gap-1.5">
                          Start Research
                          <ArrowRight className="w-3.5 h-3.5" />
                        </Button>
                      </Link>
                      <button
                        onClick={reset}
                        className="text-sm text-muted-foreground hover:text-foreground transition-colors px-2"
                      >
                        Upload another
                      </button>
                    </div>
                  )}
                </div>
              )}
            </motion.div>
          )}
        </div>

        <PipelineStepper status={status} caseId={isDone ? status?.case_id : undefined} />
      </div>

      <RecentUploads />
    </div>
  )
}

const STEP_ICON: Record<StepState, string> = {
  idle: 'border-border bg-card text-muted-foreground',
  pending: 'border-border bg-card text-muted-foreground',
  active: 'border-interactive bg-interactive/10 text-interactive-ink',
  // text-card: dark on the lighter dark-mode fills, white on the light-mode ones.
  done: 'border-verify-supported bg-verify-supported text-card',
  failed: 'border-destructive bg-destructive text-card',
}
const STEP_SR: Record<StepState, string> = { idle: '', pending: 'not started', active: 'in progress', done: 'done', failed: 'failed' }

/** The steps as a vertical stepper; live from the backend's stage while a judgment is processed. */
function PipelineStepper({ status, caseId }: { status: UploadStatus | null; caseId?: string }) {
  const live = !!status
  return (
    <section aria-labelledby="pipeline-heading" className="legal-card">
      <h2 id="pipeline-heading" className="eyebrow mb-4">What happens to your judgment</h2>
      <ol className="relative">
        {STEPS.map((step, i) => {
          const state = stepState(step.stages, status)
          const current = state === 'active' ? STAGES.find((s) => status && stageState(s.key, status) === 'active') : undefined
          return (
            <li key={step.title} className="relative flex gap-3 pb-5">
              {/* connector */}
              <span className={cn('absolute left-[13px] top-7 bottom-0 w-px', state === 'done' ? 'bg-verify-supported/60' : 'bg-border')} aria-hidden="true" />
              <span
                className={cn(
                  'relative z-[1] flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full border text-xs font-semibold tabular-nums transition-colors',
                  STEP_ICON[state],
                )}
                aria-hidden="true"
              >
                {state === 'done' ? (
                  <CheckCircle2 className="h-4 w-4" />
                ) : state === 'failed' ? (
                  <XCircle className="h-4 w-4" />
                ) : state === 'active' ? (
                  <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" />
                ) : (
                  i + 1
                )}
              </span>
              <div className="min-w-0 pt-0.5">
                <p className={cn('text-sm font-medium', state === 'pending' ? 'text-muted-foreground' : 'text-foreground')}>
                  {step.title}
                  {STEP_SR[state] && <span className="sr-only"> ({STEP_SR[state]})</span>}
                </p>
                <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                  {current ? `${current.label}: ${current.detail.toLowerCase()}` : step.text}
                </p>
              </div>
            </li>
          )
        })}
        <li className="relative flex gap-3">
          <span className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full border border-dashed border-border text-muted-foreground" aria-hidden="true">
            <CalendarClock className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0 pt-0.5">
            <p className="text-sm font-medium text-foreground">Events</p>
            <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
              The timeline of dated events is extracted the first time you open the judgment’s Events tab, not during upload.
            </p>
            {caseId && (
              <Link to={`/cases/${caseId}?tab=events`} className="link mt-1.5 inline-block text-xs font-medium">
                Build its timeline
              </Link>
            )}
          </div>
        </li>
      </ol>
      {!live && <p className="mt-4 border-t border-border pt-3 text-xs text-muted-foreground">While a judgment is processed, these steps follow the server’s progress.</p>}
    </section>
  )
}

/** This account's latest uploads (same list and cache as the Profile page). */
function RecentUploads() {
  const uploads = useQuery({
    queryKey: ['cases', 'mine'],
    queryFn: () => casesApi.list({ mine: true, page_size: 100, sort_by: 'recent' }),
  })
  const recent = (uploads.data ?? []).slice(0, 5)
  return (
    <section aria-labelledby="recent-uploads-heading" className="space-y-3">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="recent-uploads-heading" className="text-base font-semibold text-foreground">Your recent uploads</h2>
        {recent.length > 0 && (
          <Link to="/knowledge-base" className="link text-xs font-medium">Open library</Link>
        )}
      </div>
      {uploads.isLoading ? (
        <Skeleton className="h-[200px] rounded-xl" aria-label="Loading your recent uploads" />
      ) : uploads.isError ? (
        <p role="alert" className="legal-card text-sm text-muted-foreground">
          Your uploads couldn’t be loaded.{' '}
          <button type="button" onClick={() => uploads.refetch()} className="link font-medium">Try again</button>
        </p>
      ) : recent.length === 0 ? (
        <p className="legal-card text-sm text-muted-foreground">Nothing uploaded from this account yet. Judgments you add appear here.</p>
      ) : (
        <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
          {recent.map((c) => (
            <li key={c.case_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
              <div className="min-w-0 flex-1">
                <Link to={`/cases/${c.case_id}`} className="block truncate text-sm font-medium text-foreground hover:text-interactive-ink">
                  {displayCaseName(c.case_name)}
                </Link>
                <p className="truncate text-xs text-muted-foreground">
                  {[courtLabel(c.court), yearOf(c.judgment_date), `${formatCount(c.chunk_count)} passages`].filter(Boolean).join(' · ')}
                </p>
              </div>
              <span className="text-xs text-muted-foreground tabular-nums">{relativeTime(c.created_at)}</span>
              <span
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium',
                  c.is_embedded ? 'bg-verify-supported/10 text-foreground' : 'bg-muted text-muted-foreground',
                )}
              >
                <span className={cn('h-1.5 w-1.5 rounded-full', c.is_embedded ? 'bg-verify-supported' : 'bg-muted-foreground')} aria-hidden="true" />
                {c.is_embedded ? 'Indexed' : 'Not indexed'}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
