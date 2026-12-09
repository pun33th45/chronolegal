import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Upload } from 'lucide-react'
import { cn } from '@/utils/cn'
import { describeError, suitesApi, type AnswerResults, type AnswerSystemSummary, type HumanReview } from './api'
import { ComparisonTable, ms, pct } from './common'

type Row = { label: string; help: string; get: (s: AnswerSystemSummary) => number | null | undefined; fmt: (v: number | null | undefined) => string; higher: boolean | null }

const ROWS: Row[] = [
  { label: 'Refuses unsupported questions', help: 'Unsupported questions answered with the refusal (higher is better)', get: (s) => s.refusal_rate_unsupported, fmt: (v) => pct(v), higher: true },
  { label: 'Refuses supported questions', help: 'Answerable questions it declined (lower is better)', get: (s) => s.false_refusal_rate_supported, fmt: (v) => pct(v), higher: false },
  { label: 'Invalid citation markers', help: 'Citation numbers pointing at no evidence passage (removed before display)', get: (s) => s.invalid_citation_rate, fmt: (v) => pct(v, 1), higher: false },
  { label: 'Answers without a citation', help: 'Non-refusal answers with no valid citation', get: (s) => s.missing_citation_rate, fmt: (v) => pct(v), higher: false },
  { label: 'Cited passages labelled relevant', help: 'Lower bound: an unlabelled passage can still support its claim', get: (s) => s.cited_labelled_relevant_rate, fmt: (v) => pct(v), higher: true },
  { label: 'Judge: correct', help: 'Automated judge, supported questions', get: (s) => s.judge?.correct_rate, fmt: (v) => pct(v), higher: true },
  { label: 'Judge: completeness', help: 'Share of the reference passages’ answer covered', get: (s) => s.judge?.completeness_mean, fmt: (v) => pct(v), higher: true },
  { label: 'Judge: citations support their claims', help: 'Each citation checked against its cited passage', get: (s) => s.judge?.citation_support_rate, fmt: (v) => pct(v), higher: true },
  { label: 'Judge: claims supported by evidence', help: 'Faithfulness to the passages the answer was given', get: (s) => s.judge?.faithfulness_rate, fmt: (v) => pct(v), higher: true },
  { label: 'End-to-end latency (median)', help: 'Retrieval + generation, one answer', get: (s) => s.end_to_end_ms_median, fmt: ms, higher: false },
  { label: 'End-to-end latency (p95)', help: 'Retrieval + generation, one answer', get: (s) => s.end_to_end_ms_p95, fmt: ms, higher: false },
]

export function AnswerQualityView({ results, runId, humanReview, canRun }: { results: AnswerResults; runId: string; humanReview?: HumanReview; canRun: boolean }) {
  const { bm25, hybrid } = results.systems
  return (
    <div className="space-y-6">
      <p className="text-xs text-muted-foreground">
        {results.questions.supported} answerable and {results.questions.unsupported} unsupported questions; {results.answers} answers
        {results.failed ? `, of which ${results.failed} failed (kept in the denominators)` : ''}. Both systems use the same LLM, prompts,
        settings and number of evidence passages; only retrieval differs. This is a research evaluation, not legal advice.
      </p>
      {results.judge ? (
        <p className="flex items-start gap-2 rounded-lg border border-verify-partial/30 bg-verify-partial/10 p-3 text-xs text-foreground">
          <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-verify-partial" aria-hidden="true" />
          “Judge” rows come from an automated LLM judge ({results.judge.model}, rubric v{results.judge.rubric_version}) that did not know
          which system wrote each answer. They are not ground truth; the blinded human review below is the primary measure once graded.
        </p>
      ) : (
        <p className="text-xs text-muted-foreground">No automated judge in this run; correctness awaits human grading.</p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Answer quality, BM25 evidence versus ChronoLegal evidence</caption>
          <thead>
            <tr className="border-b border-border text-left text-xs text-muted-foreground">
              <th className="py-2 pr-3 font-medium">Measure</th>
              <th className="py-2 pr-3 text-right font-medium">BM25 evidence</th>
              <th className="py-2 pr-3 text-right font-medium">ChronoLegal evidence</th>
            </tr>
          </thead>
          <tbody>
            {ROWS.filter((r) => r.get(bm25) != null || r.get(hybrid) != null).map((r) => {
              const b = r.get(bm25), h = r.get(hybrid)
              const better = b == null || h == null || b === h || r.higher === null ? null : (h > b) === r.higher ? 'hybrid' : 'bm25'
              return (
                <tr key={r.label} className="border-b border-border/60">
                  <th scope="row" className="py-2 pr-3 text-left font-normal">
                    <span className="text-foreground">{r.label}</span>
                    <span className="block text-[11px] text-muted-foreground">{r.help}</span>
                  </th>
                  <td className={cn('py-2 pr-3 text-right tabular-nums', better === 'bm25' ? 'font-semibold text-foreground' : 'text-muted-foreground')}>{r.fmt(b)}</td>
                  <td className={cn('py-2 pr-3 text-right tabular-nums', better === 'hybrid' ? 'font-semibold text-foreground' : 'text-muted-foreground')}>{r.fmt(h)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <section aria-labelledby="aq-pairs">
        <h3 id="aq-pairs" className="font-serif text-lg font-semibold text-foreground">Paired comparison</h3>
        <ComparisonTable comparisons={results.comparisons} caption="Answer quality, ChronoLegal minus BM25, paired by question" />
      </section>
      <HumanReviewPanel runId={runId} review={humanReview} canRun={canRun} />
    </div>
  )
}

function HumanReviewPanel({ runId, review, canRun }: { runId: string; review?: HumanReview; canRun: boolean }) {
  const qc = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const [error, setError] = useState<string | null>(null)
  const upload = useMutation({
    mutationFn: (f: File) => suitesApi.uploadGrades(runId, f),
    onSuccess: () => { setError(null); qc.invalidateQueries({ queryKey: ['suites'] }) },
    onError: (e) => setError(describeError(e)),
  })
  return (
    <section aria-labelledby="aq-human" className="rounded-xl border border-border bg-card p-4">
      <h3 id="aq-human" className="font-serif text-lg font-semibold text-foreground">Blinded human review</h3>
      <p className="mt-1 text-xs text-muted-foreground">
        Download the review packet and grading template (answers are shuffled and unlabelled), grade each item, then upload the
        completed template. The system behind each item is kept on the server.
      </p>
      {review?.status === 'evaluated' && review.systems ? (
        <div className="mt-3 text-sm">
          <p className="text-foreground">{review.items_graded} of {review.items} answers graded by a person.</p>
          <ul className="mt-1 space-y-0.5 text-muted-foreground">
            {Object.entries(review.systems).map(([s, v]) => (
              <li key={s}>{s === 'hybrid' ? 'ChronoLegal' : 'BM25'}: {pct(v.correct_rate)} correct, completeness {pct(v.completeness_mean)} ({v.graded} graded)</li>
            ))}
          </ul>
          {review.agreement_with_judge && review.agreement_with_judge.items > 0 && (
            <p className="mt-1 text-xs text-muted-foreground">
              Agreement with the automated judge on correctness: {pct(review.agreement_with_judge.raw_agreement)} of {review.agreement_with_judge.items} items
              (Cohen’s κ {review.agreement_with_judge.cohen_kappa == null ? 'undefined' : review.agreement_with_judge.cohen_kappa.toFixed(2)}).
            </p>
          )}
        </div>
      ) : (
        <p className="mt-3 text-sm text-foreground">{review?.status === 'failed' ? `The uploaded grades could not be read: ${review.error}` : 'Pending: no human grades yet.'}</p>
      )}
      {canRun && (
        <div className="mt-3">
          <input ref={input} type="file" accept=".csv,text/csv" className="sr-only" aria-label="Completed grading template"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = '' }} />
          <button type="button" onClick={() => input.current?.click()} disabled={upload.isPending}
            className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground">
            <Upload className="h-3.5 w-3.5" aria-hidden="true" /> Upload human grades (CSV)
          </button>
          {error && <p role="alert" className="mt-1 text-sm text-destructive">{error}</p>}
        </div>
      )}
    </section>
  )
}
