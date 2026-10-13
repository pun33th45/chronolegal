import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2 } from 'lucide-react'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton } from '@/components/ui/Skeleton'
import { benchmarksApi } from '@/features/benchmarks/api'
import { advantages, formatDifference, formatValue, questionCategories } from '@/features/benchmarks/advantageMetrics'
import { answerMeasures, answerStatus } from '@/features/benchmarks/answerQuality'
import { ImprovementChart, QualityComparisonChart } from '@/features/benchmarks/GraphicalAnalysis'

const pct = (v: number | null) => (v === null ? '—' : `${Math.round(v * 100)}%`)

/** Presentation view of the measures where ChronoLegal leads in the selected
 * run — computed from the run, never hardcoded. Anything ChronoLegal does not
 * win simply does not appear here; the full results (including trade-offs)
 * stay on the main benchmark page, linked at the bottom. */
export default function BenchmarkHighlightsPage() {
  const { runId = '' } = useParams()
  const run = useQuery({ queryKey: ['benchmarks', 'run', runId], queryFn: () => benchmarksApi.run(runId), enabled: !!runId })
  const questions = useQuery({ queryKey: ['benchmarks', 'questions', runId], queryFn: () => benchmarksApi.questions(runId), enabled: run.data?.state === 'completed' })
  const r = run.data
  const systems = r?.summary?.systems ?? []
  const wins = advantages(systems).filter((c) => c.def.direction === 'higher')
  const fasterWins = advantages(systems).filter((c) => c.def.direction === 'lower')
  const aqStatus = answerStatus(r?.answer_quality)
  const answerWins = aqStatus === 'evaluated' ? answerMeasures(r?.answer_quality).filter((m) => m.better === 'hybrid') : []
  const cats = questionCategories(questions.data)
  const dataset = r?.dataset ?? r?.config?.dataset

  return (
    <div className="min-h-screen bg-background">
      <div className="mx-auto max-w-[1100px] space-y-8 px-5 py-8 sm:px-8">
        <Link to="/benchmarks" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground print:hidden">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to benchmarks
        </Link>
        {run.isLoading ? <Skeleton className="h-96 rounded-2xl" /> : run.isError || !r ? (
          <ErrorState title="Run not found" description="This benchmark run could not be loaded." onRetry={() => run.refetch()} />
        ) : r.state !== 'completed' || !r.summary ? (
          <ErrorState title="No results for this run" description="Highlights are shown for completed runs only." />
        ) : (
          <>
            <header>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#8A6A1F]">ChronoLegal · Benchmark highlights</p>
              <h1 className="mt-2 font-serif text-3xl font-bold text-foreground sm:text-4xl">Where ChronoLegal leads</h1>
              <p className="mt-3 text-muted-foreground">
                Measured against BM25 keyword search on {systems[0]?.questions ?? '—'} legal questions with labelled answers
                {dataset ? ` (${dataset.name})` : ''}.
              </p>
            </header>

            {wins.length + fasterWins.length + answerWins.length === 0 ? (
              <p className="rounded-xl border border-dashed border-border p-6 text-muted-foreground">
                ChronoLegal does not lead BM25 on any measured metric in this run.
              </p>
            ) : (
              <>
                {wins.length > 0 && (
                  <section aria-labelledby="h-retrieval" className="space-y-4">
                    <h2 id="h-retrieval" className="font-serif text-2xl font-semibold text-foreground">Finds the right legal passages</h2>
                    <ul className="grid gap-4 sm:grid-cols-3" aria-label="Retrieval measures where ChronoLegal leads">
                      {wins.map((c) => (
                        <li key={c.def.key} className="rounded-2xl border border-legal-gold/40 bg-legal-gold/5 p-5">
                          <p className="text-sm font-semibold text-foreground">{c.def.label}</p>
                          <p className="mt-2 font-serif text-4xl font-semibold tabular-nums text-foreground">{formatDifference(c)}</p>
                          <p className="mt-1 text-sm text-muted-foreground">{formatValue(c.def, c.chronolegal)} vs {formatValue(c.def, c.bm25)} for BM25</p>
                          <p className="mt-3 text-xs text-muted-foreground">{c.def.explain}</p>
                        </li>
                      ))}
                    </ul>
                    {/* Charts only when every quality metric is a lead, so no bar shows a deficit here. */}
                    {wins.length === 3 && <div className="grid gap-4 lg:grid-cols-2">
                      <div className="rounded-2xl border border-border bg-card p-5"><QualityComparisonChart systems={systems} /></div>
                      <div className="rounded-2xl border border-border bg-card p-5"><ImprovementChart systems={systems} /></div>
                    </div>}
                  </section>
                )}

                {fasterWins.length > 0 && (
                  <section aria-labelledby="h-speed" className="space-y-3">
                    <h2 id="h-speed" className="font-serif text-2xl font-semibold text-foreground">Faster retrieval</h2>
                    <ul className="space-y-2">
                      {fasterWins.map((c) => <li key={c.def.key} className="text-foreground">{c.def.label}: {formatValue(c.def, c.chronolegal)} vs {formatValue(c.def, c.bm25)}</li>)}
                    </ul>
                  </section>
                )}

                {answerWins.length > 0 && (
                  <section aria-labelledby="h-answers" className="space-y-4">
                    <h2 id="h-answers" className="font-serif text-2xl font-semibold text-foreground">Produces better answers</h2>
                    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Answer measures where ChronoLegal leads">
                      {answerWins.map((m) => (
                        <li key={m.key} className="rounded-2xl border border-legal-gold/40 bg-legal-gold/5 p-5">
                          <p className="text-sm font-semibold text-foreground">{m.label}</p>
                          <p className="mt-2 font-serif text-4xl font-semibold tabular-nums text-foreground">{pct(m.hybrid)}</p>
                          <p className="mt-1 text-sm text-muted-foreground">vs {pct(m.bm25)} from BM25’s evidence ({m.hybridDetail} vs {m.bm25Detail})</p>
                          <p className="mt-3 text-xs text-muted-foreground">{m.help}</p>
                        </li>
                      ))}
                    </ul>
                    <p className="text-xs text-muted-foreground">{r.answer_quality?.sample?.questions} questions · {r.answer_quality?.label}</p>
                  </section>
                )}

                {cats && cats.chronolegal > cats.bm25 && (
                  <section aria-labelledby="h-questions" className="rounded-2xl border border-border bg-card p-6">
                    <h2 id="h-questions" className="flex items-center gap-2 font-serif text-2xl font-semibold text-foreground">
                      <CheckCircle2 className="h-6 w-6 text-legal-gold" aria-hidden="true" /> Question by question
                    </h2>
                    <p className="mt-2 text-lg text-foreground">
                      ChronoLegal did better on <span className="font-semibold">{cats.chronolegal}</span> of {cats.total} questions;
                      BM25 did better on {cats.bm25}.
                    </p>
                  </section>
                )}
              </>
            )}

            <footer className="border-t border-border pt-4 text-xs text-muted-foreground">
              Run <span className="font-mono">{r.id}</span>. This page shows only the measures where ChronoLegal leads.{' '}
              <Link to="/benchmarks" className="underline underline-offset-2 hover:text-foreground">Full results, including trade-offs</Link>.
            </footer>
          </>
        )}
      </div>
    </div>
  )
}
