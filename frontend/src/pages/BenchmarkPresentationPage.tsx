import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Maximize2, Minimize2, Printer } from 'lucide-react'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton } from '@/components/ui/Skeleton'
import { benchmarksApi, type BenchmarkRun, type Comparison, type QuestionEvidence } from '@/features/benchmarks/api'
import { LatencyChart, MrrChart, QuestionDeltaChart, RecallChart } from '@/features/benchmarks/Charts'
import { DownloadButtons } from '@/features/benchmarks/History'
import { LatencyPanel } from '@/features/benchmarks/Latency'
import { experimentLabel, formatPp, formatScore, latencySentence, pairOf, systemLabel } from '@/features/benchmarks/math'
import { outcome } from '@/features/benchmarks/QuestionEvidence'
import { CandidateNote, ComparisonTable, Conclusion, ExperimentExplainer, Limitations, Methodology, SystemColumns } from '@/features/benchmarks/Summary'

function useFullscreen() {
  const [on, setOn] = useState(() => typeof document !== 'undefined' && !!document.fullscreenElement)
  useEffect(() => {
    const f = () => setOn(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', f)
    return () => document.removeEventListener('fullscreenchange', f)
  }, [])
  const supported = typeof document !== 'undefined' && !!document.documentElement.requestFullscreen
  const toggle = () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {})
  return { on, supported, toggle }
}

/** The strongest findings the run's own numbers support — nothing beyond them. */
function findings(run: BenchmarkRun, questions?: QuestionEvidence[]): string[] {
  const out: string[] = []
  const comps = (run.summary?.comparisons ?? []).filter((c) => c.better !== 'tie')
  const largest = comps.reduce<Comparison | undefined>((m, c) => (!m || Math.abs(c.difference_pp) > Math.abs(m.difference_pp) ? c : m), undefined)
  if (largest) {
    out.push(`Largest measured difference: ${largest.metric} — ChronoLegal ${formatScore(largest.candidate_value)} vs BM25 ${formatScore(largest.baseline_value)} (${formatPp(largest.difference_pp)}), ${systemLabel(largest.better)} higher.`)
  }
  const { baseline, candidate } = pairOf(run.summary?.systems ?? [])
  if (baseline && candidate && baseline['questions_with_hit@10'] !== null && candidate['questions_with_hit@10'] !== null) {
    out.push(`A labelled relevant passage was in the top 10 for ${candidate['questions_with_hit@10']} of ${candidate.questions} questions with ChronoLegal and ${baseline['questions_with_hit@10']} of ${baseline.questions} with BM25.`)
  }
  if (questions && questions.length && questions[0].systems.length > 1) {
    const n = { hybrid: 0, bm25: 0, tie: 0, missed: 0, incomplete: 0 }
    questions.forEach((q) => { n[outcome(q)] += 1 })
    out.push(`Per question: ChronoLegal better on ${n.hybrid}, BM25 better on ${n.bm25}, tied on ${n.tie}, both missed ${n.missed}${n.incomplete ? `, incomplete ${n.incomplete}` : ''} (Recall@10, then reciprocal rank).`)
  }
  const lat = latencySentence(run.summary?.systems ?? [])
  if (lat) out.push(lat)
  return out
}

/** Evaluator-facing view of one completed run — the same real results as the dashboard. */
export default function BenchmarkPresentationPage() {
  const { runId = '' } = useParams()
  const run = useQuery({ queryKey: ['benchmarks', 'run', runId], queryFn: () => benchmarksApi.run(runId), enabled: !!runId })
  const questions = useQuery({ queryKey: ['benchmarks', 'questions', runId], queryFn: () => benchmarksApi.questions(runId), enabled: run.data?.state === 'completed' })
  const datasets = useQuery({ queryKey: ['benchmarks', 'datasets'], queryFn: benchmarksApi.datasets })
  const fs = useFullscreen()

  const r = run.data
  const judgments = r?.config?.corpus ? Object.keys(r.config.corpus.judgments ?? {}).length : null
  const dataset = datasets.data?.find((d) => d.id === r?.request?.dataset_id)
  const integrity = r?.integrity ?? r?.config?.integrity

  return (
    <div className="min-h-screen bg-background print:bg-white">
      <div className="mx-auto max-w-[1200px] space-y-8 px-5 py-8 sm:px-8 print:max-w-none print:space-y-5 print:py-0">
        <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
          <Link to="/benchmarks" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to benchmarks
          </Link>
          {r?.state === 'completed' && (
            <div className="flex gap-2">
              {fs.supported && (
                <button type="button" onClick={fs.toggle}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
                  {fs.on ? <Minimize2 className="h-4 w-4" aria-hidden="true" /> : <Maximize2 className="h-4 w-4" aria-hidden="true" />}
                  {fs.on ? 'Exit full screen' : 'Full screen'}
                </button>
              )}
              <button type="button" onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-sm hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
                <Printer className="h-4 w-4" aria-hidden="true" /> Print / save as PDF
              </button>
            </div>
          )}
        </div>
        {run.isLoading ? <Skeleton className="h-96 rounded-2xl" /> : run.isError || !r ? (
          <ErrorState title="Run not found" description="This benchmark run could not be loaded." onRetry={() => run.refetch()} />
        ) : r.state !== 'completed' || !r.summary ? (
          <ErrorState title="No results for this run" description="Presentation mode shows completed runs only; this run has not completed." />
        ) : (
          <>
            <header className="border-b-2 border-legal-gold pb-5">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#8A6A1F]">ChronoLegal · Retrieval evaluation</p>
              <h1 className="mt-2 font-serif text-3xl font-bold text-legal-navy sm:text-4xl">BM25 keyword search vs ChronoLegal hybrid retrieval</h1>
              <p className="mt-3 text-muted-foreground">
                {experimentLabel(r)} · {r.config?.dataset?.name ?? dataset?.name ?? r.request?.dataset_id} · {r.config?.dataset?.questions ?? '—'} questions ·{' '}
                {judgments ?? '—'} judgment{judgments === 1 ? '' : 's'} ({r.config?.corpus?.passages ?? '—'} passages) · measured{' '}
                {r.created_at ? new Date(r.created_at).toLocaleString('en-IN', { dateStyle: 'long', timeStyle: 'short' }) : '—'}
              </p>
            </header>

            <Conclusion run={r} large />

            <section aria-labelledby="p-find" className="rounded-2xl border border-border bg-card p-6">
              <h2 id="p-find" className="mb-3 font-serif text-xl font-semibold">Key findings</h2>
              <ul className="list-disc space-y-1.5 pl-5 text-sm text-foreground">
                {findings(r, questions.data).map((f) => <li key={f}>{f}</li>)}
              </ul>
            </section>

            <section aria-labelledby="p-results" className="space-y-5">
              <h2 id="p-results" className="font-serif text-xl font-semibold">Measured results</h2>
              <SystemColumns summary={r.summary} />
              <ComparisonTable summary={r.summary} />
              <div className="grid gap-5 lg:grid-cols-3 print:grid-cols-3">
                <div className="rounded-2xl border border-border bg-card p-5"><h3 className="mb-2 text-sm font-semibold">Recall@5 and Recall@10</h3><RecallChart systems={r.summary.systems} /></div>
                <div className="rounded-2xl border border-border bg-card p-5"><h3 className="mb-2 text-sm font-semibold">MRR@10</h3><MrrChart systems={r.summary.systems} /></div>
                <div className="rounded-2xl border border-border bg-card p-5"><h3 className="mb-2 text-sm font-semibold">Latency (lower is better)</h3><LatencyChart systems={r.summary.systems} /></div>
              </div>
              <div className="rounded-2xl border border-border bg-card p-5 print:break-inside-avoid">
                <h3 className="mb-3 text-sm font-semibold">Speed and relevance</h3>
                <LatencyPanel run={r} />
              </div>
              {questions.data && questions.data[0]?.systems.length > 1 && (
                <div className="rounded-2xl border border-border bg-card p-5 print:break-inside-avoid">
                  <h3 className="mb-2 text-sm font-semibold">Per-question Recall@10 difference</h3>
                  <QuestionDeltaChart questions={questions.data} />
                </div>
              )}
            </section>

            <section aria-labelledby="p-method" className="rounded-2xl border border-border bg-card p-6 print:break-inside-avoid">
              <h2 id="p-method" className="mb-3 font-serif text-xl font-semibold">How it was measured</h2>
              <Methodology />
              <div className="mt-4"><ExperimentExplainer /></div>
              {dataset?.description && <p className="mt-3 text-xs text-muted-foreground"><span className="font-medium text-foreground">About the labels:</span> {dataset.description}</p>}
            </section>

            <section aria-labelledby="p-trade" className="rounded-2xl border border-border bg-card p-6 print:break-inside-avoid">
              <h2 id="p-trade" className="mb-3 font-serif text-xl font-semibold">Trade-offs</h2>
              <ul className="list-disc space-y-1.5 pl-5 text-sm text-foreground">
                {latencySentence(r.summary.systems) && <li>{latencySentence(r.summary.systems)}</li>}
                <li>{r.config?.systems?.hybrid?.note ? String(r.config.systems.hybrid.note) : 'See the run configuration for how results were ranked.'}</li>
              </ul>
              <div className="mt-3"><CandidateNote run={r} /></div>
            </section>

            <section aria-labelledby="p-limits" className="rounded-2xl border border-border bg-card p-6 print:break-inside-avoid">
              <h2 id="p-limits" className="mb-3 font-serif text-xl font-semibold">Limitations</h2>
              <Limitations run={r} judgments={judgments} />
            </section>

            <section aria-labelledby="p-repro" className="rounded-2xl border border-border bg-muted/30 p-6 print:break-inside-avoid">
              <h2 id="p-repro" className="mb-3 font-serif text-xl font-semibold">Reproducibility</h2>
              <dl className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2">
                {([
                  ['Run', r.id],
                  ['Corpus fingerprint (SHA-256)', r.config?.corpus?.sha256 ?? '—'],
                  ['Dataset fingerprint (SHA-256)', r.config?.dataset?.sha256 ?? '—'],
                  ['Corpus during the run', integrity?.unchanged === true ? 'Unchanged (fingerprint checked before and after)' : integrity?.unchanged === false ? 'Changed' : 'Not recorded for this run'],
                  ['Query rewrite', String(r.config?.systems?.hybrid?.query_rewrite ?? r.request?.rewrite ?? '—')],
                  ['Code version', r.config?.git?.commit ? `${r.config.git.commit.slice(0, 12)}${r.config.git.dirty ? ' (with uncommitted changes)' : ''}` : '—'],
                ] as [string, string][]).map(([k, v]) => (
                  <div key={k} className="min-w-0">
                    <dt className="text-xs text-muted-foreground">{k}</dt>
                    <dd className="break-all font-mono text-xs text-foreground">{v}</dd>
                  </div>
                ))}
              </dl>
              <div className="mt-4 print:hidden"><DownloadButtons run={r} /></div>
            </section>
          </>
        )}
      </div>
    </div>
  )
}
