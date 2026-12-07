import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery, keepPreviousData } from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowRight,
  Binary,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Database,
  FileText,
  Loader2,
  Scissors,
  Search,
  SearchCheck,
} from 'lucide-react'
import { casesApi } from '@/services/api'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { courtLabel, displayCaseName, formatCount, yearOf } from '@/lib/caseMeta'
import type { CaseChunk, IndexInfo } from '@/types'

const PAGE_SIZE = 20
const DIM_WINDOW = 32
const pad = (n: number) => String(n).padStart(3, '0')
const LABEL = 'text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground'

/** "Legal-BERT" etc. for headings; the full model id is shown alongside. */
function shortModel(info: IndexInfo | undefined): string {
  const name = info?.embedding_model.name ?? ''
  if (/legal-bert/i.test(name) || info?.embedding_provider === 'legalbert') return 'Legal-BERT'
  return name.split('/').pop() || '—'
}

function Fact({ label, value, sub, loading }: { label: string; value: ReactNode; sub?: ReactNode; loading?: boolean }) {
  return (
    <div className="flex flex-col">
      <dt className="order-2 mt-1 text-xs text-muted-foreground">{label}</dt>
      <dd className="order-1 min-w-0">
        {loading ? (
          <Skeleton className="h-8 w-20" />
        ) : (
          <>
            <span className="block font-serif text-2xl font-semibold text-foreground lining-nums tabular-nums break-words">{value}</span>
            {sub && <span className="block break-all font-mono text-[11px] text-muted-foreground" title={typeof sub === 'string' ? sub : undefined}>{sub}</span>}
          </>
        )}
      </dd>
    </div>
  )
}

// ─── Vector view (loaded only when opened) ──────────────────────────────────

function VectorView({ caseId, chunkIndex, info }: { caseId: string; chunkIndex: number; info: IndexInfo | undefined }) {
  const vector = useQuery({
    queryKey: ['chunk-vector', caseId, chunkIndex],
    queryFn: () => casesApi.getVector(caseId, chunkIndex),
    staleTime: Infinity, // a stored embedding doesn't change
  })
  const [start, setStart] = useState(0)
  if (vector.isLoading) {
    return <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Reading the stored vector…</p>
  }
  if (vector.isError || !vector.data) {
    return <p className="text-sm text-muted-foreground">No stored vector could be read for this passage.</p>
  }
  const v = vector.data
  const slice = v.values.slice(start, start + DIM_WINDOW)
  const scale = Math.max(Math.abs(v.min), Math.abs(v.max)) || 1
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
        {[
          ['Dimensions', formatCount(v.dimensions)],
          ['L2 norm', v.l2_norm.toFixed(4)],
          ['Min value', v.min.toFixed(4)],
          ['Max value', v.max.toFixed(4)],
        ].map(([k, val]) => (
          <div key={k}>
            <dt className="text-xs text-muted-foreground">{k}</dt>
            <dd className="font-mono text-foreground">{val}</dd>
          </div>
        ))}
      </dl>
      {info?.normalization && Math.abs(v.l2_norm - 1) < 0.01 && (
        <p className="text-xs text-muted-foreground">Unit length (L2 norm ≈ 1), as produced by the {info.normalization.toLowerCase()} step.</p>
      )}

      <div>
        <div className="mb-2 flex items-center justify-between gap-3">
          <p className={LABEL}>
            Dimensions {start + 1}–{Math.min(start + DIM_WINDOW, v.dimensions)} of {formatCount(v.dimensions)}
          </p>
          <div className="flex gap-1.5">
            <button type="button" aria-label="Previous dimensions" disabled={start === 0} onClick={() => setStart((s) => Math.max(0, s - DIM_WINDOW))}
              className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border disabled:opacity-40 hover:bg-muted">
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button type="button" aria-label="Next dimensions" disabled={start + DIM_WINDOW >= v.dimensions} onClick={() => setStart((s) => s + DIM_WINDOW)}
              className="h-8 w-8 inline-flex items-center justify-center rounded-md border border-border disabled:opacity-40 hover:bg-muted">
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
        {/* Each bar is one stored value: up = positive, down = negative. */}
        <div className="relative flex h-28 items-center gap-[3px] rounded-md border border-border bg-card px-2" role="img"
          aria-label={`Bar chart of dimensions ${start + 1} to ${start + slice.length} of the stored embedding`}>
          <div className="absolute inset-x-2 top-1/2 h-px bg-border" aria-hidden="true" />
          {slice.map((val, i) => {
            const h = Math.max(2, (Math.abs(val) / scale) * 48)
            return (
              <div key={start + i} className="relative flex h-full flex-1 items-center" title={`Dimension ${start + i + 1}: ${val.toFixed(6)}`}>
                <div className={`absolute left-0 right-0 rounded-sm ${val >= 0 ? 'bg-interactive/80' : 'bg-primary/70'}`}
                  style={val >= 0 ? { bottom: '50%', height: h } : { top: '50%', height: h }} />
              </div>
            )
          })}
        </div>
        <p className="mt-1.5 text-[11px] text-muted-foreground">Gold: positive values · Navy: negative values · Hover a bar for its exact value.</p>
      </div>

      <div>
        <p className={`${LABEL} mb-1.5`}>Values (this window)</p>
        <div className="max-h-40 overflow-auto rounded-md border border-border bg-card px-3 py-2 font-mono text-[12px] leading-relaxed text-foreground">
          [{slice.map((val, i) => (
            <span key={start + i} className="block pl-3">{val >= 0 ? ' ' : ''}{val.toFixed(6)}{start + i < v.dimensions - 1 ? ',' : ''}</span>
          ))}{start + DIM_WINDOW < v.dimensions && <span className="block pl-3 text-muted-foreground">… {formatCount(v.dimensions - start - slice.length)} more</span>}]
        </div>
      </div>
    </div>
  )
}

function Tile({ label, value, sub, mono }: { label: string; value: ReactNode; sub?: ReactNode; mono?: boolean }) {
  return (
    <div className="min-w-0 rounded-lg border border-border bg-card px-3.5 py-3">
      <dt className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">{label}</dt>
      <dd className={`mt-1 min-w-0 text-sm font-medium text-foreground ${mono ? 'break-all font-mono text-xs' : 'break-words'}`}>{value}</dd>
      {sub && <dd className="mt-0.5 break-all font-mono text-[11px] text-muted-foreground">{sub}</dd>}
    </div>
  )
}

function PassageDetail({ caseId, chunk, total, info, onClose, onNavigate }: {
  caseId: string; chunk: CaseChunk | null; total: number; info: IndexInfo | undefined
  onClose: () => void; onNavigate: (index: number) => void
}) {
  const [showVector, setShowVector] = useState(false)
  useEffect(() => setShowVector(false), [chunk?.chunk_index])
  const passage = useQuery({
    queryKey: ['passage', caseId, chunk?.chunk_index],
    queryFn: () => casesApi.getPassage(caseId, chunk!.chunk_index),
    enabled: !!chunk,
    staleTime: 5 * 60_000,
  })
  const index = chunk?.chunk_index ?? 0
  const hasPrev = index > 0
  const hasNext = index + 1 < total

  // ← / → step through passages (ignored while typing in a field).
  useEffect(() => {
    if (!chunk) return
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable)) return
      if (e.key === 'ArrowLeft' && hasPrev) onNavigate(index - 1)
      if (e.key === 'ArrowRight' && hasNext) onNavigate(index + 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [chunk, index, hasPrev, hasNext, onNavigate])

  if (!chunk) return null
  const chars = chunk.end_char != null && chunk.start_char != null && chunk.end_char > 0 ? chunk.end_char - chunk.start_char : chunk.content.length
  const section = passage.data?.section_header || (passage.isLoading ? '…' : null)
  const navButton = 'inline-flex h-8 items-center gap-1 rounded-md border border-border px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'

  return (
    <Modal
      open
      onClose={onClose}
      size="2xl"
      title={`Passage ${pad(index + 1)}`}
      description={[chunk.page_number ? `Page ${chunk.page_number}` : null, `Chunk ${index + 1} of ${formatCount(total)}`, section && section !== '…' ? section : null].filter(Boolean).join(' · ')}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button type="button" className={navButton} disabled={!hasPrev} onClick={() => onNavigate(index - 1)} aria-label="Previous passage">
              <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" /> Previous
            </button>
            <button type="button" className={navButton} disabled={!hasNext} onClick={() => onNavigate(index + 1)} aria-label="Next passage">
              Next <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <span className="hidden text-[11px] text-muted-foreground sm:inline">or use ← →</span>
          </div>
          <Link to={`/cases/${caseId}/source?passage=${index}`} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-interactive-ink underline decoration-interactive/40 hover:decoration-interactive underline-offset-4">
            View in source judgment <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
      }
    >
      <div className="space-y-7">
        <section aria-labelledby="passage-text-h">
          <h3 id="passage-text-h" className={`${LABEL} mb-2`}>Passage text</h3>
          <p className="whitespace-pre-line rounded-lg border border-border bg-card px-5 py-4 text-[15px] leading-7 text-foreground">{chunk.content}</p>
        </section>

        <section aria-labelledby="passage-meta-h">
          <h3 id="passage-meta-h" className={`${LABEL} mb-2`}>Source &amp; metadata</h3>
          <dl className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
            <Tile label="Source page" value={chunk.page_number ?? 'Not recorded'} />
            <Tile label="Position" value={`${formatCount(index + 1)} of ${formatCount(total)}`} />
            <Tile label="Characters" value={formatCount(chars)} />
            <Tile label="Section" value={section ?? 'None detected'} />
          </dl>
          <dl className="mt-2.5">
            <Tile label="Vector id" value={chunk.chroma_id ?? '—'} mono />
          </dl>
        </section>

        <section aria-labelledby="passage-emb-h">
          <h3 id="passage-emb-h" className={`${LABEL} mb-2`}>Embedding</h3>
          <dl className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
            <Tile label="Model" value={info ? shortModel(info) : '…'} sub={info?.embedding_model.name} />
            <Tile label="Dimensions" value={info?.embedding_dimensions ? formatCount(info.embedding_dimensions) : '…'} />
            <Tile label="Normalization" value={info?.normalization ?? '—'} />
            <Tile label="Distance" value={info?.distance_metric ? `${info.distance_metric} similarity` : '—'} />
          </dl>
        </section>

        <section aria-labelledby="passage-vec-h">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h3 id="passage-vec-h" className={LABEL}>Embedding vector</h3>
            {!showVector && (
              <button type="button" onClick={() => setShowVector(true)}
                className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <Binary className="h-3.5 w-3.5" aria-hidden="true" /> View vector
              </button>
            )}
          </div>
          {showVector ? (
            <VectorView caseId={caseId} chunkIndex={index} info={info} />
          ) : (
            <p className="text-sm text-muted-foreground">The stored {info?.embedding_dimensions ?? ''}-dimensional vector for this passage is read from the index only when you open it.</p>
          )}
        </section>
      </div>
    </Modal>
  )
}

// ─── Page ───────────────────────────────────────────────────────────────────

export default function IndexInspectorPage() {
  const { caseId = '' } = useParams()
  const summary = useQuery({ queryKey: ['case-summary', caseId], queryFn: () => casesApi.getSummary(caseId), staleTime: 60_000 })
  const info = useQuery({ queryKey: ['index-info'], queryFn: casesApi.indexInfo, staleTime: 5 * 60_000 })

  const [searchInput, setSearchInput] = useState('')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  useEffect(() => {
    const t = setTimeout(() => { setQ(searchInput.trim()); setPage(1) }, 350)
    return () => clearTimeout(t)
  }, [searchInput])

  const chunks = useQuery({
    queryKey: ['case-chunks', caseId, page, q],
    queryFn: () => casesApi.getChunks(caseId, page, PAGE_SIZE, q),
    placeholderData: keepPreviousData,
  })
  const count = useQuery({
    queryKey: ['case-chunks-count', caseId, q],
    queryFn: () => casesApi.countChunks(caseId, q),
    placeholderData: keepPreviousData,
  })
  const total = count.data ?? 0
  const caseTotal = summary.data?.chunk_count ?? total
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  const [question, setQuestion] = useState('')
  const [asked, setAsked] = useState<string | null>(null)
  const retrieval = useQuery({
    queryKey: ['retrieve', caseId, asked],
    queryFn: () => casesApi.retrieve(caseId, asked!, 5),
    enabled: !!asked, // only after the user submits
    staleTime: 5 * 60_000,
    retry: false,
  })

  const [open, setOpen] = useState<CaseChunk | null>(null)
  async function openByIndex(index: number) {
    const target = Math.floor(index / PAGE_SIZE) + 1
    const rows = await casesApi.getChunks(caseId, target, PAGE_SIZE)
    const found = rows.find((r) => r.chunk_index === index)
    if (found) setOpen(found)
  }

  const meta = useMemo(() => {
    const d = summary.data
    return d ? [courtLabel(d.court), yearOf(d.judgment_date)].filter(Boolean).join(' · ') : ''
  }, [summary.data])

  const pageNumbers = useMemo(() => {
    const set = new Set([1, pages, page - 1, page, page + 1].filter((p) => p >= 1 && p <= pages))
    return [...set].sort((a, b) => a - b)
  }, [page, pages])

  if (summary.isError) {
    return (
      <div className="mx-auto max-w-[1100px] p-8 text-sm text-muted-foreground">
        This judgment could not be found. <Link to="/knowledge-base" className="text-interactive-ink hover:underline">Back to Knowledge Base</Link>
      </div>
    )
  }

  const PIPELINE = [
    { icon: FileText, title: 'Judgment', text: 'Source document' },
    { icon: Scissors, title: 'Legal chunking', text: 'Section- and paragraph-aware passages' },
    { icon: Cpu, title: shortModel(info.data), text: info.data?.embedding_dimensions ? `${info.data.embedding_dimensions}-dimensional vector per passage` : 'One vector per passage' },
    { icon: Database, title: 'Vector index', text: info.data ? `${info.data.vector_store.split(' ')[0]}, ${info.data.distance_metric ?? ''} distance` : 'Stored for search' },
    { icon: SearchCheck, title: 'Retrieval', text: 'Semantic search, then reranking' },
  ]

  return (
    <div className="mx-auto max-w-[1100px] space-y-8 px-4 py-6 sm:px-6 md:px-8 md:py-8">
      {/* Header */}
      <header className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <p className="eyebrow">Knowledge base / Index inspector</p>
          {summary.isLoading ? <Skeleton className="mt-2 h-9 w-80 max-w-full" /> : (
            <h1 className="mt-1 font-serif text-2xl font-bold text-foreground text-balance break-words sm:text-3xl">{displayCaseName(summary.data?.case_name)}</h1>
          )}
          {meta && <p className="mt-1 text-sm text-muted-foreground">{meta}</p>}
          <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-muted-foreground">
            Inspect the passages and vector representations created from this judgment.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-x-5 gap-y-2 lg:pt-6">
          <Link to="/knowledge-base" className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Knowledge Base
          </Link>
          <Link to={`/cases/${caseId}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-interactive-ink underline decoration-interactive/40 hover:decoration-interactive underline-offset-4">
            View judgment <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </header>

      {/* Index summary */}
      <dl className="grid grid-cols-2 gap-x-6 gap-y-6 border-y border-border py-6 md:grid-cols-4">
        <Fact label="Indexed passages" value={formatCount(caseTotal)} loading={summary.isLoading} />
        <Fact label="Vector dimensions" value={info.data?.embedding_dimensions ?? '—'} loading={info.isLoading} />
        <Fact label="Embedding model" value={shortModel(info.data)} sub={info.data?.embedding_model.name} loading={info.isLoading} />
        <Fact label="Vector index" value={info.data?.vector_store.split(' ')[0] ?? '—'} sub={info.data ? `${info.data.distance_metric} distance · ${formatCount(info.data.total_vectors)} vectors` : undefined} loading={info.isLoading} />
      </dl>

      {/* Pipeline */}
      <section aria-labelledby="pipeline-h">
        <h2 id="pipeline-h" className={LABEL}>How this judgment was indexed</h2>
        <ol className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {PIPELINE.map((s, i) => (
            <li key={s.title} className="relative flex gap-3 rounded-md border border-border bg-card px-3.5 py-3">
              <span className="font-mono text-[11px] text-muted-foreground pt-0.5">{String(i + 1).padStart(2, '0')}</span>
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 text-sm font-medium text-foreground"><s.icon className="h-3.5 w-3.5 text-interactive-ink" aria-hidden="true" />{s.title}</p>
                <p className="mt-0.5 text-xs leading-snug text-muted-foreground">{s.text}</p>
              </div>
              {i < PIPELINE.length - 1 && <ArrowRight className="absolute -right-2.5 top-1/2 hidden h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground lg:block" aria-hidden="true" />}
            </li>
          ))}
        </ol>
        <p className="mt-4 max-w-3xl border-l-2 border-interactive/50 pl-4 text-sm leading-relaxed text-muted-foreground">
          <span className="font-medium text-foreground">Why these passages matter. </span>
          ChronoLegal does not send an entire judgment to the language model. The judgment is divided into searchable passages,
          each represented as a vector, and only the passages most relevant to a question are retrieved and used to answer it.
        </p>
      </section>

      {/* Retrieval playground */}
      <section aria-labelledby="retrieve-h" className="border-t border-border pt-6">
        <h2 id="retrieve-h" className={LABEL}>Test retrieval</h2>
        <p className="mt-1 text-sm text-muted-foreground">Ask a question to see which passages of this judgment the real retrieval pipeline returns.</p>
        <form className="mt-3 flex flex-col gap-2 sm:flex-row" onSubmit={(e) => { e.preventDefault(); const t = question.trim(); if (t.length >= 3) setAsked(t) }}>
          <label htmlFor="retrieve-q" className="sr-only">Question</label>
          <input id="retrieve-q" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500}
            placeholder="e.g. What safeguards were laid down against custodial violence?"
            className="h-11 min-w-0 flex-1 rounded-md border border-border bg-card px-3.5 text-sm focus:outline-none focus:ring-2 focus:ring-ring" />
          <button type="submit" disabled={question.trim().length < 3 || retrieval.isFetching}
            className="inline-flex h-11 items-center justify-center gap-2 rounded-md bg-primary px-5 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50">
            {retrieval.isFetching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />} Retrieve
          </button>
        </form>
        {retrieval.isError && <p className="mt-3 text-sm text-muted-foreground">Retrieval failed. Please try again.</p>}
        {retrieval.data && (
          <div className="mt-4">
            <p className="text-xs text-muted-foreground">
              Top {retrieval.data.results.length} passages · {(retrieval.data.latency_ms / 1000).toFixed(1)} s · relevance is the cross-encoder reranker score (0–1); the evidence threshold for answering is {retrieval.data.threshold}.
            </p>
            <ol className="mt-2 divide-y divide-border/70 border-y border-border/70">
              {retrieval.data.results.map((r, i) => (
                <li key={r.chunk_index} className="flex flex-col gap-2 py-3 sm:flex-row sm:gap-5">
                  <span className="font-mono text-xs text-muted-foreground sm:w-6 sm:pt-0.5">{String(i + 1).padStart(2, '0')}</span>
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-medium text-foreground">
                      Passage {pad(r.chunk_index + 1)}{r.page_number ? ` · Page ${r.page_number}` : ''}
                    </p>
                    <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{r.excerpt}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-4 sm:flex-col sm:items-end sm:gap-1">
                    <span className="font-mono text-sm text-foreground">{r.relevance.toFixed(2)}</span>
                    <span className={`text-[11px] ${r.relevance >= retrieval.data!.threshold ? 'text-interactive-ink' : 'text-muted-foreground'}`}>
                      {r.relevance >= retrieval.data!.threshold ? 'Above threshold' : 'Below threshold'}
                    </span>
                    <button type="button" onClick={() => openByIndex(r.chunk_index)} className="text-xs font-medium text-interactive-ink underline decoration-interactive/40 hover:decoration-interactive underline-offset-4">Inspect</button>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        )}
      </section>

      {/* Passages */}
      <section aria-labelledby="passages-h" className="border-t border-border pt-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h2 id="passages-h" className={LABEL}>Indexed passages</h2>
            <p className="mt-1 text-sm text-muted-foreground" aria-live="polite">
              {count.isLoading ? 'Counting…' : total === 0 ? (q ? `No passages contain “${q}”.` : 'No passages stored for this judgment.')
                : `Showing ${(page - 1) * PAGE_SIZE + 1}–${Math.min(page * PAGE_SIZE, total)} of ${formatCount(total)} passages${q ? ` containing “${q}”` : ''}`}
            </p>
          </div>
          <div className="relative w-full sm:w-80">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <label htmlFor="passage-q" className="sr-only">Search indexed passages</label>
            <input id="passage-q" value={searchInput} onChange={(e) => setSearchInput(e.target.value)} placeholder="Search indexed passages…"
              className="h-10 w-full rounded-md border border-border bg-card pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring" />
          </div>
        </div>

        {chunks.isLoading ? (
          <div className="mt-4 space-y-3">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20 rounded-md" />)}</div>
        ) : (
          <ul className={`mt-4 divide-y divide-border/70 border-y border-border/70 ${chunks.isFetching ? 'opacity-70' : ''}`}>
            {(chunks.data ?? []).map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => setOpen(c)}
                  className="group flex w-full flex-col gap-2 py-3.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:flex-row sm:gap-6">
                  <span className="shrink-0 sm:w-36">
                    <span className="block font-mono text-xs font-semibold text-foreground">PASSAGE {pad(c.chunk_index + 1)}</span>
                    <span className="mt-0.5 block text-[11px] text-muted-foreground">
                      {c.page_number ? `Page ${c.page_number} · ` : ''}Chunk {c.chunk_index + 1}/{formatCount(caseTotal)}
                    </span>
                    {c.chroma_id && <span className="mt-1 inline-block rounded border border-border bg-surface-sunken px-1.5 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">Indexed</span>}
                  </span>
                  <span className="min-w-0 flex-1 text-sm leading-relaxed text-muted-foreground line-clamp-3 group-hover:text-foreground">{c.content}</span>
                  <span className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-foreground sm:pt-0.5">Inspect <ArrowRight className="h-3 w-3" /></span>
                </button>
              </li>
            ))}
          </ul>
        )}

        {pages > 1 && (
          <nav aria-label="Passage pages" className="mt-4 flex flex-wrap items-center justify-center gap-1.5">
            <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="h-9 rounded-md border border-border px-3 text-sm disabled:opacity-40 hover:bg-muted">Previous</button>
            {pageNumbers.map((p, i) => (
              <span key={p} className="flex items-center gap-1.5">
                {i > 0 && p - pageNumbers[i - 1] > 1 && <span className="px-1 text-muted-foreground">…</span>}
                <button type="button" onClick={() => setPage(p)} aria-current={p === page ? 'page' : undefined}
                  className={`h-9 min-w-9 rounded-md border px-2.5 text-sm tabular-nums ${p === page ? 'border-interactive bg-interactive/10 font-medium text-foreground' : 'border-border hover:bg-muted'}`}>{p}</button>
              </span>
            ))}
            <button type="button" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className="h-9 rounded-md border border-border px-3 text-sm disabled:opacity-40 hover:bg-muted">Next</button>
          </nav>
        )}
      </section>

      {/* Technical details */}
      <details className="group border-t border-border pt-6">
        <summary className={`${LABEL} cursor-pointer list-none select-none hover:text-foreground`}>
          <span className="inline-flex items-center gap-1.5">Technical details <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" /></span>
        </summary>
        {info.data && (
          <dl className="mt-4 grid gap-x-10 gap-y-2 text-sm sm:grid-cols-2">
            {[
              ['Embedding model', info.data.embedding_model.name],
              ['Model check', info.data.embedding_model.verified],
              ['Embedding dimensions', info.data.embedding_dimensions ?? '—'],
              ['Normalization', info.data.normalization ?? '—'],
              ['Vector database', info.data.vector_store],
              ['Distance metric', info.data.distance_metric ?? '—'],
              ['Vectors in the index', formatCount(info.data.total_vectors)],
              ['Chunking', info.data.chunking],
              ['Chunk size / overlap', `${info.data.chunk_size} / ${info.data.chunk_overlap} characters`],
              ['Retrieval', `Semantic vector search${info.data.hybrid_search ? ' fused with BM25 keyword ranking' : ''}`],
              ['Candidates per judgment', info.data.case_retrieval_pool],
              ['Reranking', `Cross-encoder (${info.data.reranker_model})`],
              ['Evidence threshold', info.data.evidence_threshold],
            ].map(([k, v]) => (
              <div key={String(k)} className="grid grid-cols-[170px_minmax(0,1fr)] gap-3 border-b border-border/60 py-1.5">
                <dt className="text-muted-foreground">{k}</dt>
                <dd className="min-w-0 break-words text-foreground">{v}</dd>
              </div>
            ))}
          </dl>
        )}
      </details>

      <PassageDetail caseId={caseId} chunk={open} total={caseTotal} info={info.data} onClose={() => setOpen(null)} onNavigate={openByIndex} />
    </div>
  )
}
