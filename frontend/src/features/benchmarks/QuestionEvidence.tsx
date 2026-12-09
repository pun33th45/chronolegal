import { Fragment, useMemo, useState } from 'react'
import { CheckCircle2, ShieldCheck, XCircle } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import type { QuestionEvidence as Q, QuestionSystemResult, RankedPassage } from './api'
import { BM25_COLOR, HYBRID_COLOR } from './Charts'
import { formatMs, formatScore, systemLabel } from './math'

type Filter = 'all' | 'hybrid' | 'bm25' | 'tie' | 'missed' | 'incomplete'

function pick(q: Q) {
  return {
    bm25: q.systems.find((s) => s.system.startsWith('bm25')),
    hybrid: q.systems.find((s) => s.system.startsWith('hybrid')),
  }
}

/** Who did better on a question: Recall@10 first, then reciprocal rank. */
export function outcome(q: Q): Exclude<Filter, 'all'> {
  const { bm25, hybrid } = pick(q)
  // A system without a result (or without the metric) is not a score of 0:
  // the question is incomplete and is not counted for either system.
  const key = (s?: QuestionSystemResult) => {
    const r10 = s?.metrics['recall@10']
    const rr = s?.metrics['rr@10']
    return typeof r10 === 'number' && typeof rr === 'number' ? [r10, rr] : null
  }
  const b = key(bm25)
  const h = key(hybrid)
  if (!b || !h) return 'incomplete'
  const [b10, brr] = b
  const [h10, hrr] = h
  if (b10 === 0 && h10 === 0) return 'missed'
  if (h10 > b10 || (h10 === b10 && hrr > brr)) return 'hybrid'
  if (b10 > h10 || (b10 === h10 && brr > hrr)) return 'bm25'
  return 'tie'
}

const OUTCOME_TEXT: Record<Exclude<Filter, 'all'>, string> = {
  hybrid: 'ChronoLegal better',
  bm25: 'BM25 better',
  tie: 'Tie',
  missed: 'Both missed',
  incomplete: 'Incomplete',
}

function rankText(s?: QuestionSystemResult) {
  if (!s) return '—'
  return s.first_relevant_rank ? `#${s.first_relevant_rank}` : 'not in top 10'
}

export function QuestionTable({ questions }: { questions: Q[] }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [open, setOpen] = useState<Q | null>(null)
  const counts = useMemo(() => {
    const c: Record<Filter, number> = { all: questions.length, hybrid: 0, bm25: 0, tie: 0, missed: 0, incomplete: 0 }
    questions.forEach((q) => { c[outcome(q)] += 1 })
    return c
  }, [questions])
  const shown = filter === 'all' ? questions : questions.filter((q) => outcome(q) === filter)
  const single = questions.length > 0 && questions[0].systems.length < 2

  return (
    <div>
      {!single && (
        <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Filter questions by outcome">
          {(['all', 'hybrid', 'bm25', 'tie', 'missed', 'incomplete'] as Filter[]).filter((f) => f !== 'incomplete' || counts.incomplete > 0).map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
              className={`rounded-full border px-3 py-1 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                filter === f ? 'border-foreground bg-foreground text-background' : 'border-border bg-card text-foreground hover:bg-muted'
              }`}
            >
              {f === 'all' ? 'All' : OUTCOME_TEXT[f]} <span className="tabular-nums opacity-75">({counts[f]})</span>
            </button>
          ))}
        </div>
      )}
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full min-w-[860px] text-left text-sm">
          <caption className="px-3 pt-2 text-left text-[11px] text-muted-foreground">
            Click a question for both systems’ ranked passages. RR = this question’s contribution to MRR@10 (1 / rank of the
            first relevant passage, 0 if none in the top 10). Outcome compares Recall@10 first, then RR.
          </caption>
          <thead className="bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th rowSpan={2} className="px-3 py-2 align-bottom font-medium">Question</th>
              <th colSpan={3} className="border-l border-border px-3 pt-2 font-semibold" style={{ color: BM25_COLOR }}>BM25</th>
              <th colSpan={3} className="border-l border-border px-3 pt-2 font-semibold" style={{ color: HYBRID_COLOR }}>ChronoLegal</th>
              {!single && <th rowSpan={2} className="border-l border-border px-3 py-2 align-bottom font-medium">Outcome</th>}
            </tr>
            <tr>
              {['bm25', 'hybrid'].map((k) => (
                <Fragment key={k}>
                  <th className="border-l border-border px-3 pb-2 font-medium">R@5 · R@10</th>
                  <th className="px-3 pb-2 font-medium">First relevant</th>
                  <th className="px-3 pb-2 font-medium">RR</th>
                </Fragment>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((q) => {
              const { bm25, hybrid } = pick(q)
              const o = outcome(q)
              return (
                <tr key={q.question_id} className="cursor-pointer border-t border-border align-top hover:bg-muted/30" onClick={() => setOpen(q)}>
                  <td className="px-3 py-2">
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setOpen(q) }}
                      className="text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-sm"
                    >
                      <span className="mr-2 font-mono text-[11px] text-muted-foreground">{q.question_id}</span>
                      <span className="text-foreground underline decoration-border underline-offset-4 hover:decoration-foreground">{q.question}</span>
                    </button>
                  </td>
                  {[bm25, hybrid].map((s, i) => (
                    <Fragment key={i}>
                      <td className="border-l border-border px-3 py-2 tabular-nums">{s ? `${formatScore(s.metrics['recall@5'])} · ${formatScore(s.metrics['recall@10'])}` : '—'}</td>
                      <td className="px-3 py-2 tabular-nums">{rankText(s)}</td>
                      <td className="px-3 py-2 tabular-nums">{s ? formatScore(s.metrics['rr@10']) : '—'}</td>
                    </Fragment>
                  ))}
                  {!single && (
                    <td className="border-l border-border px-3 py-2 text-xs">
                      <span className={`inline-flex items-center gap-1.5 ${o === 'hybrid' || o === 'bm25' ? 'font-medium text-foreground' : 'text-muted-foreground'}`}>
                        {(o === 'hybrid' || o === 'bm25') && <span className="h-2 w-2 rounded-sm" aria-hidden="true" style={{ background: o === 'hybrid' ? HYBRID_COLOR : BM25_COLOR }} />}
                        {OUTCOME_TEXT[o]}
                      </span>
                    </td>
                  )}
                </tr>
              )
            })}
            {shown.length === 0 && (
              <tr><td colSpan={8} className="px-3 py-6 text-center text-sm text-muted-foreground">No questions match this filter.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      {open && <QuestionDetail q={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

function PassageText({ text }: { text?: string }) {
  const [more, setMore] = useState(false)
  if (!text) return <p className="text-xs italic text-muted-foreground">Passage text unavailable.</p>
  return (
    <div>
      <p className={`whitespace-pre-line text-xs leading-relaxed text-foreground/90 ${more ? '' : 'line-clamp-3'}`}>{text}</p>
      {text.length > 220 && (
        <button type="button" onClick={() => setMore((v) => !v)} className="mt-0.5 text-[11px] font-medium text-muted-foreground hover:text-foreground">
          {more ? 'Show less' : 'Show more'}
        </button>
      )}
    </div>
  )
}

function where(p: { case_name?: string; page_number?: number | null; chunk_index?: number }) {
  return [p.case_name, p.page_number ? `page ${p.page_number}` : null, p.chunk_index !== undefined ? `passage ${p.chunk_index + 1}` : null]
    .filter(Boolean)
    .join(' · ')
}

function SystemColumn({ s }: { s: QuestionSystemResult }) {
  const color = s.system.startsWith('hybrid') ? HYBRID_COLOR : BM25_COLOR
  const found = s.ranked.some((p) => p.relevant)
  return (
    <section aria-label={`${systemLabel(s.system)} results`} className="min-w-0">
      <h4 className="flex items-center gap-2 text-sm font-semibold text-foreground">
        <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} aria-hidden="true" />
        {systemLabel(s.system)} <span className="font-mono text-[11px] font-normal text-muted-foreground">({s.system})</span>
      </h4>
      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
        <dt className="text-muted-foreground">Recall@5 / @10</dt>
        <dd className="tabular-nums">{formatScore(s.metrics['recall@5'])} / {formatScore(s.metrics['recall@10'])}</dd>
        <dt className="text-muted-foreground">Reciprocal rank @10</dt>
        <dd className="tabular-nums">{formatScore(s.metrics['rr@10'])}</dd>
        <dt className="text-muted-foreground">First relevant rank</dt>
        <dd>{s.first_relevant_rank ? `#${s.first_relevant_rank}` : 'not in top 10'}</dd>
        {s.candidates !== null && (<><dt className="text-muted-foreground">Candidates considered</dt><dd className="tabular-nums">{s.candidates}</dd></>)}
        {s.metrics.candidate_recall !== undefined && (<><dt className="text-muted-foreground">Relevant in candidates</dt><dd className="tabular-nums">{(s.metrics.candidate_recall * 100).toFixed(0)}%</dd></>)}
        <dt className="text-muted-foreground">Latency</dt>
        <dd className="tabular-nums">{formatMs(s.latency_ms)}{Object.keys(s.timings).length > 0 && ` (${Object.entries(s.timings).map(([k, v]) => `${k.replace(/_ms$/, '')} ${formatMs(v)}`).join(', ')})`}</dd>
        {s.rewritten_query && (<><dt className="text-muted-foreground">Rewritten query</dt><dd className="break-words">{s.rewritten_query}</dd></>)}
      </dl>
      <p className={`mt-2 flex items-center gap-1.5 text-xs font-medium ${found ? 'text-foreground' : 'text-muted-foreground'}`}>
        {found ? <CheckCircle2 className="h-3.5 w-3.5 text-verify-supported" aria-hidden="true" /> : <XCircle className="h-3.5 w-3.5" aria-hidden="true" />}
        {found ? 'A labelled relevant passage is in the top 10' : 'No labelled relevant passage in the top 10'}
      </p>
      <ol className="mt-2 space-y-2">
        {s.ranked.map((p: RankedPassage) => (
          <li key={p.passage_id} className={`rounded-lg border px-3 py-2 ${p.relevant ? 'border-verify-supported/40 bg-verify-supported/[0.06]' : 'border-border bg-card'}`}>
            <div className="flex flex-wrap items-baseline gap-x-2 text-[11px]">
              <span className="font-semibold tabular-nums text-foreground">#{p.rank}</span>
              <span className="text-muted-foreground">{where(p)}</span>
              {p.rerank_score !== null && <span className="tabular-nums text-muted-foreground">reranker {p.rerank_score.toFixed(3)}</span>}
              <span className={`ml-auto font-medium ${p.relevant ? 'text-verify-supported' : 'text-muted-foreground'}`}>
                {p.relevant ? 'Relevant (labelled)' : 'Not labelled relevant'}
              </span>
            </div>
            <PassageText text={p.text} />
          </li>
        ))}
        {s.ranked.length === 0 && <li className="text-xs text-muted-foreground">This system returned no passages.</li>}
      </ol>
    </section>
  )
}

export function QuestionDetail({ q, onClose }: { q: Q; onClose: () => void }) {
  return (
    <Modal open onClose={onClose} size="2xl" title={`${q.question_id}: ${q.question}`}
      description="Ground truth is the dataset’s relevance labels; a passage is marked relevant only if it is labelled. Ranked lists are exactly what each system returned.">
      <div className="space-y-6">
        <section aria-labelledby="labels-h">
          <h3 id="labels-h" className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" /> Ground truth — passages labelled relevant ({q.relevant.length})
          </h3>
          <p className="mt-1 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Why they count as relevant:</span>{' '}
            {q.label_notes ?? 'The dataset gives no note for this question; see the dataset description for how passages were labelled.'}
          </p>
          <ul className="mt-2 grid gap-2 md:grid-cols-2">
            {q.relevant.map((p) => (
              <li key={p.passage_id} className="rounded-lg border border-border bg-muted/30 px-3 py-2">
                <p className="text-[11px] text-muted-foreground">{where(p) || p.passage_id}</p>
                <PassageText text={p.text} />
              </li>
            ))}
          </ul>
        </section>
        <div className="grid gap-6 lg:grid-cols-2">
          {q.systems.map((s) => <SystemColumn key={s.system} s={s} />)}
        </div>
      </div>
    </Modal>
  )
}
