import { useState, type ReactNode } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, Play, Scale } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { cn } from '@/utils/cn'
import { benchmarksApi, describeActionError, type BenchmarkRun, type DatasetInfo, type QuestionEvidence, type SystemSummary } from './api'
import { plainConclusion } from './conclusion'
import { experimentLabel, formatMs, formatPp, formatScore, pairOf, recallAt10Improvement } from './math'

// ─── A. Run button ───────────────────────────────────────────────────────────

/** One click: the first valid dataset, end-to-end, both systems, no LLM rewrite. */
export function RunBenchmarkButton({ datasets, disabled, onOptions }: { datasets: DatasetInfo[]; disabled?: boolean; onOptions?: () => void }) {
  const qc = useQueryClient()
  const dataset = datasets.find((d) => d.valid && (d.questions ?? 0) > 0)
  const start = useMutation({
    mutationFn: () => benchmarksApi.start({ dataset_id: dataset!.id, experiment: 'end_to_end', systems: ['bm25', 'hybrid'], rewrite: 'off' }),
    onSuccess: (run) => {
      qc.setQueryData<BenchmarkRun[]>(['benchmarks', 'runs'], (old) => [run, ...(old ?? []).filter((r) => r.id !== run.id)])
      qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] })
      qc.invalidateQueries({ queryKey: ['benchmarks', 'config'] })
    },
    onError: (err) => {
      if ((err as { response?: { status?: number } })?.response?.status === 409) {
        qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] })
      }
    },
  })
  return (
    <div className="flex flex-col items-start gap-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={() => start.mutate()} disabled={disabled || !dataset || start.isPending} className="gap-2">
          <Play className="h-4 w-4" aria-hidden="true" /> {start.isPending ? 'Starting…' : 'Run benchmark'}
        </Button>
        {onOptions && (
          <button type="button" onClick={onOptions} className="text-sm text-muted-foreground underline-offset-2 hover:underline">
            More options
          </button>
        )}
      </div>
      {!dataset && <p className="text-xs text-muted-foreground">No labelled dataset passed validation, so nothing can be run.</p>}
      {start.isError && <p role="alert" className="text-xs text-destructive">{describeActionError(start.error, 'start')}</p>}
    </div>
  )
}

// ─── A. Headline numbers ─────────────────────────────────────────────────────

function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 font-serif text-2xl font-semibold tabular-nums text-foreground">{value}</dd>
      {hint && <dd className="mt-0.5 text-xs text-muted-foreground">{hint}</dd>}
    </div>
  )
}

const share = (v: number | null | undefined) => (typeof v === 'number' ? `${Math.round(v * 100)}%` : '—')

export function HeadlineStats({ run }: { run: BenchmarkRun }) {
  const { baseline, candidate } = pairOf(run.summary?.systems ?? [])
  const n = baseline?.questions ?? candidate?.questions
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-5 lg:grid-cols-4">
      <Stat label="Questions tested" value={n ?? '—'} hint={run.dataset?.name ?? run.request?.dataset_id} />
      <Stat label="Retrieval quality" value={share(candidate?.['recall@10'])}
        hint={<>relevant passages in top 10 · BM25 {share(baseline?.['recall@10'])}</>} />
      <Stat label="Ranking quality" value={formatScore(candidate?.['mrr@10'])}
        hint={<>MRR@10, how early the first relevant passage appears · BM25 {formatScore(baseline?.['mrr@10'])}</>} />
      <Stat label="Median response time" value={formatMs(candidate?.latency_ms_median)}
        hint={<>ChronoLegal · BM25 {formatMs(baseline?.latency_ms_median)}</>} />
    </dl>
  )
}

// ─── B. Side-by-side table ───────────────────────────────────────────────────

type Better = 'baseline' | 'candidate' | null
const higher = (b?: number | null, c?: number | null): Better =>
  typeof b === 'number' && typeof c === 'number' && b !== c ? (c > b ? 'candidate' : 'baseline') : null

function Row({ label, help, b, c, better }: { label: string; help?: string; b: ReactNode; c: ReactNode; better?: Better }) {
  const cell = (side: Better, v: ReactNode) => (
    <td className={cn('px-2 py-3 text-right tabular-nums break-words sm:px-4', better === side && 'font-semibold text-foreground')}>
      {v}{better === side && <span className="sr-only"> (better)</span>}
    </td>
  )
  return (
    <tr className="border-t border-border">
      <th scope="row" className="px-3 py-3 text-left font-normal sm:px-4">
        <span className="text-foreground">{label}</span>
        {help && <span className="block text-xs text-muted-foreground">{help}</span>}
      </th>
      {cell('baseline', b)}
      {cell('candidate', c)}
    </tr>
  )
}

/** Recall@10 for both systems with ChronoLegal's difference highlighted in
 * percentage points — computed from the selected run, never hardcoded. */
function ImprovementRow({ b, c }: { b?: SystemSummary; c?: SystemSummary }) {
  const imp = recallAt10Improvement(b, c)
  return (
    <tr className="border-t border-border">
      <th scope="row" className="px-3 py-3 text-left font-normal sm:px-4">
        <span className="text-foreground">Recall@10 Improvement</span>
        <span className="block text-xs text-muted-foreground">Percentage points: ChronoLegal Recall@10 minus BM25 Recall@10</span>
      </th>
      <td className="px-2 py-3 text-right tabular-nums break-words sm:px-4">{imp ? share(imp.baseline) : '—'}</td>
      <td className="px-2 py-3 text-right tabular-nums break-words sm:px-4">
        {imp ? (
          <span className="inline-flex flex-wrap items-center justify-end gap-1.5">
            <span className={cn(imp.pp > 0 && 'font-semibold text-foreground')}>{share(imp.candidate)}</span>
            <span
              data-testid="recall10-improvement"
              className={cn('rounded-full px-2 py-0.5 text-xs font-semibold',
                imp.pp > 0 ? 'bg-legal-gold/15 text-foreground ring-1 ring-legal-gold/50' : 'bg-muted text-muted-foreground')}
            >
              {formatPp(imp.pp)}
            </span>
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">Not available for this run</span>
        )}
      </td>
    </tr>
  )
}

export function ComparisonOverview({ systems }: { systems: SystemSummary[] }) {
  const { baseline: b, candidate: c } = pairOf(systems)
  return (
    <div className="overflow-hidden rounded-xl border border-border">
      <table className="w-full table-fixed text-sm">
        <caption className="sr-only">BM25 baseline compared with ChronoLegal. The better value in each row is in bold.</caption>
        <thead className="bg-muted/40 text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="w-[40%] px-3 py-2.5 text-left font-medium sm:px-4">Measure</th>
            <th scope="col" className="px-2 py-2.5 text-right font-medium sm:px-4">BM25 Baseline</th>
            <th scope="col" className="px-2 py-2.5 text-right font-medium sm:px-4">ChronoLegal</th>
          </tr>
        </thead>
        <tbody>
          <Row label="Relevant passages in the top 5" help="Recall@5: share of labelled relevant passages in the first 5 results"
            b={share(b?.['recall@5'])} c={share(c?.['recall@5'])} better={higher(b?.['recall@5'], c?.['recall@5'])} />
          <Row label="Relevant passages retrieved" help="Recall@10: share of labelled relevant passages in the top 10"
            b={share(b?.['recall@10'])} c={share(c?.['recall@10'])} better={higher(b?.['recall@10'], c?.['recall@10'])} />
          <Row label="First relevant passage ranked early" help="MRR@10: 1 means always first, 0.5 means second on average"
            b={formatScore(b?.['mrr@10'])} c={formatScore(c?.['mrr@10'])} better={higher(b?.['mrr@10'], c?.['mrr@10'])} />
          <ImprovementRow b={b} c={c} />
        </tbody>
      </table>
    </div>
  )
}

// ─── B. Technical details (collapsed) ────────────────────────────────────────

export function TechnicalDetails({ run, children }: { run: BenchmarkRun; children?: ReactNode }) {
  const [open, setOpen] = useState(false)
  const { baseline: b, candidate: c } = pairOf(run.summary?.systems ?? [])
  const s = run.config?.settings ?? {}
  const dataset = run.dataset ?? run.config?.dataset
  const corpus = run.corpus ?? run.config?.corpus
  const setting = (k: string) => (s[k] === undefined || s[k] === null ? '—' : String(s[k]))
  const config: [string, ReactNode][] = [
    ['Experiment', experimentLabel(run)],
    ['Query rewriting', String(run.request?.rewrite ?? 'off')],
    ['Dataset', dataset ? `${dataset.name} v${dataset.version} · ${dataset.questions} questions` : '—'],
    ['Corpus', corpus ? `${corpus.passages} passages · ${Object.keys(corpus.judgments ?? {}).length} judgments` : '—'],
    ['Dense candidates (TOP_K_RETRIEVAL)', setting('TOP_K_RETRIEVAL')],
    ['BM25 candidates added (HYBRID_BM25_CANDIDATES)', s.HYBRID_BM25_CANDIDATES === undefined ? 'not recorded in this run' : setting('HYBRID_BM25_CANDIDATES')],
    ['Embedding model', setting('EMBEDDING_MODEL')],
    ['Reranker', setting('RERANKER_MODEL')],
    ['Run', <span key="id" className="font-mono text-xs">{run.id}</span>],
  ]
  return (
    <div className="rounded-xl border border-border">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left text-sm font-medium text-foreground hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
        View technical details
        <ChevronDown className={cn('h-4 w-4 text-muted-foreground transition-transform', open && 'rotate-180')} aria-hidden="true" />
      </button>
      {open && (
        <div className="space-y-6 border-t border-border p-4">
          <table className="w-full text-sm">
            <caption className="sr-only">Retrieval metrics</caption>
            <thead className="text-xs text-muted-foreground">
              <tr><th className="py-1.5 text-left font-medium">Metric</th><th className="py-1.5 text-right font-medium">BM25 Baseline</th><th className="py-1.5 text-right font-medium">ChronoLegal</th></tr>
            </thead>
            <tbody className="tabular-nums">
              {([
                ['Recall@5', formatScore(b?.['recall@5']), formatScore(c?.['recall@5'])],
                ['Recall@10', formatScore(b?.['recall@10']), formatScore(c?.['recall@10'])],
                ['MRR@10', formatScore(b?.['mrr@10']), formatScore(c?.['mrr@10'])],
                ['Candidate passages (mean)', b?.candidates_mean?.toFixed(1) ?? '—', c?.candidates_mean?.toFixed(1) ?? '—'],
                ['Relevant passages among candidates', share(b?.candidate_recall), share(c?.candidate_recall)],
                ['Median latency', formatMs(b?.latency_ms_median), formatMs(c?.latency_ms_median)],
                ['p95 latency', formatMs(b?.latency_ms_p95), formatMs(c?.latency_ms_p95)],
              ] as const).map(([k, x, y]) => (
                <tr key={k} className="border-t border-border"><th scope="row" className="py-1.5 text-left font-normal text-foreground">{k}</th><td className="py-1.5 text-right">{x}</td><td className="py-1.5 text-right">{y}</td></tr>
              ))}
            </tbody>
          </table>
          <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
            {config.map(([k, v]) => (
              <div key={k} className="min-w-0"><dt className="text-xs text-muted-foreground">{k}</dt><dd className="break-words text-foreground">{v}</dd></div>
            ))}
          </dl>
          {children}
        </div>
      )}
    </div>
  )
}

// ─── C. Plain-English conclusion ─────────────────────────────────────────────

function Points({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <div>
      <h3 className="text-sm font-semibold text-foreground">{title}</h3>
      <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-foreground">{items.map((i) => <li key={i}>{i}</li>)}</ul>
    </div>
  )
}

export function PlainConclusionCard({ run, questions }: { run: BenchmarkRun; questions?: QuestionEvidence[] }) {
  if (!run.summary) return null
  const c = plainConclusion(run.summary, questions, run.answer_quality)
  if (!c) return null
  return (
    <section aria-labelledby="plain-conclusion-h" className="rounded-2xl border border-border bg-card p-5 shadow-sm">
      <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
        <Scale className="h-3.5 w-3.5" aria-hidden="true" /> Conclusion from this run
      </p>
      <h2 id="plain-conclusion-h" className="mt-1.5 font-serif text-xl font-semibold text-foreground">{c.headline}</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Points title="Where ChronoLegal did better" items={c.chronolegalBetter} />
        <Points title="Where BM25 did better" items={c.bm25Better} />
        <Points title="Trade-offs" items={c.tradeoffs} />
        <Points title="Not yet tested" items={c.untested} />
      </div>
    </section>
  )
}
