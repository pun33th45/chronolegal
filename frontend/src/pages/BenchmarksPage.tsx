import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, ChevronRight, FlaskConical, Lock, MonitorPlay, Sparkles } from 'lucide-react'
import { PageHeader } from '@/components/ui/PageHeader'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton } from '@/components/ui/Skeleton'
import { benchmarksApi, describeLoadError, isActive, type BenchmarkRun } from '@/features/benchmarks/api'
import { DownloadButtons, RunHistory } from '@/features/benchmarks/History'
import { experimentLabel, formatScore, latestCompleted, pairOf } from '@/features/benchmarks/math'
import { ComparisonOverview, HeadlineStats, PlainConclusionCard, RunBenchmarkButton, TechnicalDetails } from '@/features/benchmarks/Overview'
import { QuestionTable } from '@/features/benchmarks/QuestionEvidence'
import { ActiveRun, IntegrityNote, RunOutcome, StartBenchmark } from '@/features/benchmarks/RunPanel'
import { CandidateNote } from '@/features/benchmarks/Summary'
import { AnswerQualityTable, CodeVersionNote, MeasurementStatus } from '@/features/benchmarks/Measurements'
import { AdvantagesSection } from '@/features/benchmarks/Advantages'
import { GraphicalAnalysis } from '@/features/benchmarks/GraphicalAnalysis'
import { ResultsMeaning } from '@/features/benchmarks/ResultsMeaning'
import { BenchmarkTabs, useBenchmarkTab, useSelectedRun } from '@/features/benchmarkSuites/Tabs'
import { SuiteSection } from '@/features/benchmarkSuites/SuiteSection'
import { MethodCards, ThreeWayProgress, ThreeWayResults, ThreeWayStart } from '@/features/benchmarks/ThreeWay'
import { isThreeWay } from '@/features/benchmarks/threeWayModel'

function Card({ title, children, actions, id }: { title: string; children: React.ReactNode; actions?: React.ReactNode; id: string }) {
  return (
    <section aria-labelledby={id} className="rounded-2xl border border-border bg-card p-5 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id={id} className="font-serif text-lg font-semibold text-foreground">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  )
}

function when(iso?: string | null) {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
}

export default function BenchmarksPage() {
  const config = useQuery({ queryKey: ['benchmarks', 'config'], queryFn: benchmarksApi.config })
  const runs = useQuery({
    queryKey: ['benchmarks', 'runs'],
    queryFn: benchmarksApi.runs,
    // Poll only while a run is in progress (state, progress and live metrics come from the server).
    refetchInterval: (q) => (q.state.data?.some(isActive) ? 1000 : false),
  })
  const datasets = useQuery({ queryKey: ['benchmarks', 'datasets'], queryFn: benchmarksApi.datasets })
  const corpus = useQuery({ queryKey: ['benchmarks', 'corpus'], queryFn: benchmarksApi.corpus })
  const [showOptions, setShowOptions] = useState(false)

  // The two-system card shows the latest two-system run; three-way runs have their own card.
  const latest = useMemo(() => latestCompleted(runs.data?.filter((r) => !isThreeWay(r))), [runs.data])
  const active = runs.data?.find(isActive)
  // The page starts clean: no run is selected until the user starts one (its
  // results appear when it completes) or opens a previous one from the list.
  // The choice lives in the URL (?run=), so only an explicit choice survives a refresh.
  const [selectedId, setSelectedId] = useSelectedRun()
  // The run started (or found running) while this page is open. Its results
  // replace whatever was shown; if it fails, its error is shown and nothing
  // older is presented as its result.
  const [watching, setWatching] = useState<string | undefined>()
  const [outcome, setOutcome] = useState<BenchmarkRun | undefined>()
  useEffect(() => {
    if (active && active.id !== watching) {
      setWatching(active.id)
      setOutcome(undefined)
      setSelectedId(undefined)
    }
  }, [active?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!watching) return
    const r = runs.data?.find((x) => x.id === watching)
    if (r && !isActive(r)) {
      if (r.state === 'completed') setSelectedId(r.id)
      else setOutcome(r)
      setWatching(undefined)
      corpus.refetch()
    }
  }, [runs.data, watching]) // eslint-disable-line react-hooks/exhaustive-deps

  const detail = useQuery({ queryKey: ['benchmarks', 'run', selectedId], queryFn: () => benchmarksApi.run(selectedId!), enabled: !!selectedId })
  const questions = useQuery({ queryKey: ['benchmarks', 'questions', selectedId], queryFn: () => benchmarksApi.questions(selectedId!), enabled: !!selectedId && detail.data?.state === 'completed' })
  const run: BenchmarkRun | undefined = detail.data
  const done = run?.state === 'completed' && !!run.summary
  // Three-way runs (BM25 / Semantic Search / ChronoLegal) have their own view; the
  // two-system cards below would show only two of their three systems.
  const threeWayDone = done && isThreeWay(run)
  const twoWayDone = done && !threeWayDone
  const activeThreeWay = !!active && isThreeWay(active)
  const latestThreeWay = useMemo(() => (runs.data ?? []).find((r) => r.state === 'completed' && isThreeWay(r)), [runs.data])

  const loading = config.isLoading || runs.isLoading
  const failed = config.isError || runs.isError
  // Benchmarks read the whole index, so the API is for administrators only.
  const status = (e: unknown) => (e as { response?: { status?: number } } | null)?.response?.status
  const forbidden = status(config.error) === 403 || status(runs.error) === 403
  const ended = !active && outcome && !selectedId ? outcome : undefined
  const canRun = !!config.data?.can_run
  const [tab, setTab] = useBenchmarkTab()

  return (
    <div className="mx-auto w-full max-w-[1100px] space-y-6 px-4 py-6 sm:px-6 md:py-8 lg:px-8">
      <PageHeader
        eyebrow="Evaluation"
        title="Retrieval benchmark"
        description="BM25 keyword search and semantic search against ChronoLegal on legal questions with labelled answers. Every number comes from an actual run."
        actions={twoWayDone ? (
          <>
            <Link to={`/benchmarks/${encodeURIComponent(run!.id)}/highlights`}
              className="inline-flex items-center gap-2 rounded-lg border border-legal-gold/60 bg-legal-gold/10 px-3 py-2 text-sm font-medium text-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              <Sparkles className="h-4 w-4" aria-hidden="true" /> Highlights
            </Link>
            <Link to={`/benchmarks/${encodeURIComponent(run!.id)}/present`}
              className="inline-flex items-center gap-2 rounded-lg border border-legal-gold/60 bg-card px-3 py-2 text-sm font-medium text-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              <MonitorPlay className="h-4 w-4" aria-hidden="true" /> Presentation mode
            </Link>
          </>
        ) : undefined}
      />

      <BenchmarkTabs value={tab} onChange={setTab} />

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="space-y-6">
      {tab !== 'main' ? (
        <SuiteSection key={tab} suite={tab} />
      ) : loading ? (
        <div className="space-y-4" role="status" aria-label="Loading benchmarks">
          <Skeleton className="h-32 rounded-2xl" /><Skeleton className="h-56 rounded-2xl" />
        </div>
      ) : forbidden ? (
        <EmptyState className="rounded-2xl border border-border bg-card py-12" icon={<Lock className="h-5 w-5" />}
          title="Benchmarks are for administrators"
          description="They evaluate the whole index, so only administrators can view or run them. Ask an administrator for the latest results." />
      ) : failed ? (
        <ErrorState title="Couldn't load benchmarks" description={describeLoadError(config.error ?? runs.error)}
          onRetry={() => { config.refetch(); runs.refetch() }} />
      ) : (
        <>
          {/* Three-way comparison: Quick (default, for demos) or Extended */}
          <Card title="Three-way comparison: BM25 vs Semantic Search vs ChronoLegal" id="three-way-h">
            <MethodCards highlight />
            {canRun && !active && (
              <div className="mt-5 border-t border-border pt-5">
                <ThreeWayStart presets={config.data?.presets ?? []} datasets={datasets.data ?? []} disabled={datasets.isLoading} />
              </div>
            )}
            {!canRun && <p className="mt-4 text-xs text-muted-foreground">Only administrators can start benchmark runs.</p>}
            {activeThreeWay && <div className="mt-5 border-t border-border pt-5"><ThreeWayProgress run={active!} /></div>}
            {threeWayDone && (
              <div className="mt-5 border-t border-border pt-5">
                <ThreeWayResults run={run!} questions={questions.data} questionsLoading={questions.isLoading} />
                <div className="mt-4"><DownloadButtons run={run!} compact /></div>
              </div>
            )}
            {!threeWayDone && !activeThreeWay && latestThreeWay && (
              <button type="button" onClick={() => setSelectedId(latestThreeWay.id)}
                className="mt-4 text-sm font-medium text-interactive-ink underline-offset-2 hover:underline">
                Show the latest three-way result ({when(latestThreeWay.finished_at ?? latestThreeWay.created_at)})
              </button>
            )}
          </Card>

          {/* A. Main comparison */}
          <Card title="Main comparison" id="main-h"
            actions={canRun && !active ? (
              <RunBenchmarkButton datasets={datasets.data ?? []} disabled={datasets.isLoading} onOptions={() => setShowOptions((s) => !s)} />
            ) : undefined}>
            {active && !activeThreeWay ? (
              <ActiveRun run={active} canCancel={!!(config.data?.can_cancel ?? config.data?.can_run)} />
            ) : active ? (
              <p className="text-sm text-muted-foreground">A three-way benchmark is running above.</p>
            ) : twoWayDone ? (
              <HeadlineStats run={run!} />
            ) : selectedId && !detail.isError && run?.state !== 'completed' && !(run && !run.summary) ? (
              <Skeleton className="h-20" />
            ) : latest && (!selectedId || threeWayDone) ? (
              <LatestRunCard run={latest} onOpen={() => setSelectedId(latest.id)} />
            ) : !latest ? (
              <EmptyState className="py-8" icon={<FlaskConical className="h-5 w-5" />} title="No benchmark results yet"
                description={canRun ? 'Press Run benchmark. Results appear only after a run has actually completed.'
                  : 'No completed runs yet. Only administrators can start a run.'} />
            ) : (
              <EmptyState className="py-8" icon={<FlaskConical className="h-5 w-5" />} title="No results shown yet"
                description={canRun ? 'Press Run benchmark to measure now, or open a previous run below. Results appear only for a run you start or choose.'
                  : 'Open a previous run below to view its results. Only administrators can start a run.'} />
            )}
            {!canRun && latest && <p className="mt-4 text-xs text-muted-foreground">Only administrators can start benchmark runs.</p>}
            {canRun && showOptions && !active && (
              <div className="mt-5 border-t border-border pt-5">
                {datasets.isError ? (
                  <ErrorState variant="banner" description="Couldn't load the datasets." onRetry={() => datasets.refetch()} />
                ) : (
                  <StartBenchmark config={config.data!} datasets={datasets.data ?? []} runs={runs.data ?? []} corpus={corpus.data} activeRun={active} />
                )}
              </div>
            )}
          </Card>

          {ended && <RunOutcome run={ended} />}

          {/* Previous runs: viewing one is always an explicit choice. */}
          {!done && !active && (runs.data ?? []).length > 0 && (
            <details className="group/runs rounded-xl border border-border bg-card p-5 shadow-sm">
              <summary className="flex cursor-pointer list-none items-center gap-2 font-serif text-lg font-semibold text-foreground [&::-webkit-details-marker]:hidden">
                <ChevronRight className="h-4 w-4 text-muted-foreground transition-transform group-open/runs:rotate-90 motion-reduce:transition-none" aria-hidden="true" />
                Previous runs
              </summary>
              <div className="mt-4">
                <RunHistory runs={runs.data ?? []} selectedId={selectedId} onSelect={setSelectedId} />
              </div>
            </details>
          )}

          {/* B. Side-by-side results */}
          {twoWayDone && (
            <Card title="Side-by-side results" id="results-h"
              actions={<span className="text-xs text-muted-foreground">Run {when(run!.created_at)}</span>}>
              <ComparisonOverview systems={run!.summary!.systems} />
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-muted-foreground">Bold marks the better value. Retrieval, answer quality and latency are separate measurements; see what was measured below.</p>
                <DownloadButtons run={run!} compact />
              </div>
              <div className="mt-5">
                <TechnicalDetails run={run!}>
                  <div className="space-y-2"><CandidateNote run={run!} /><IntegrityNote run={run!} /><CodeVersionNote run={run!} /></div>
                  <div>
                    <h3 className="mb-2 text-sm font-semibold text-foreground">Question by question</h3>
                    {questions.isLoading ? <Skeleton className="h-40" /> : questions.isError ? (
                      <ErrorState variant="banner" description="Couldn't load the per-question results." onRetry={() => questions.refetch()} />
                    ) : questions.data && <QuestionTable questions={questions.data} />}
                  </div>
                  <div>
                    <h3 className="mb-2 text-sm font-semibold text-foreground">Previous runs</h3>
                    <RunHistory runs={runs.data ?? []} selectedId={selectedId} onSelect={setSelectedId} />
                  </div>
                </TechnicalDetails>
              </div>
            </Card>
          )}

          {/* Judge-facing summary: advantages, charts, plain meaning — all from the selected run */}
          {twoWayDone && (
            <Card title="Where ChronoLegal Outperforms BM25" id="advantages-h">
              <AdvantagesSection systems={run!.summary!.systems} />
            </Card>
          )}
          {twoWayDone && (
            <Card title="Graphical analysis" id="charts-h"
              actions={<span className="text-xs text-muted-foreground">Run {when(run!.created_at)}</span>}>
              <GraphicalAnalysis systems={run!.summary!.systems} questions={questions.data}
                questionsLoading={questions.isLoading} questionsError={questions.isError} onRetryQuestions={() => questions.refetch()}
                datasetName={(run!.dataset ?? run!.config?.dataset)?.name ?? run!.request?.dataset_id} />
            </Card>
          )}
          {twoWayDone && (
            <Card title="What these results mean" id="meaning-h">
              <ResultsMeaning run={run!} />
            </Card>
          )}

          {/* What was measured, and answer/citation quality */}
          {twoWayDone && (
            <Card title="What was measured" id="measured-h">
              <MeasurementStatus run={run!} />
            </Card>
          )}
          {twoWayDone && (
            <Card title="Answer and citation quality" id="answers-h">
              <AnswerQualityTable aq={run!.answer_quality} onSelectRun={setSelectedId}
                evaluatedRuns={(runs.data ?? []).filter((r) => r.answer_quality_status === 'evaluated' && r.id !== run!.id)} />
            </Card>
          )}

          {/* C. Plain-English conclusion */}
          {twoWayDone && <PlainConclusionCard run={run!} questions={questions.data} />}
        </>
      )}
      </div>
    </div>
  )
}

/**
 * The latest completed run, from the stored run list: its metadata and the
 * headline figure. Its full results open only when chosen, as before.
 */
function LatestRunCard({ run, onOpen }: { run: BenchmarkRun; onOpen: () => void }) {
  const ds = run.dataset ?? run.config?.dataset
  const corpus = run.corpus ?? run.config?.corpus
  const { baseline, candidate } = pairOf(run.summary?.systems ?? [])
  const facts: [string, string][] = [
    ['Run', when(run.created_at)],
    ['Experiment', experimentLabel(run)],
    ['Dataset', ds ? `${ds.name} · ${ds.questions} questions` : run.request?.dataset_id ?? '—'],
    ['Corpus', corpus ? `${corpus.passages.toLocaleString('en-IN')} passages` : '—'],
    ['Trials per question', String(run.request?.trials ?? 1)],
  ]
  return (
    <div className="grid gap-5 md:grid-cols-[1fr_auto] md:items-center">
      <div>
        <p className="eyebrow mb-2">Latest completed run</p>
        <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {facts.map(([k, v]) => (
            <div key={k} className="min-w-0">
              <dt className="text-xs text-muted-foreground">{k}</dt>
              <dd className="truncate text-foreground">{v}</dd>
            </div>
          ))}
        </dl>
      </div>
      <div className="rounded-xl border border-border bg-surface-sunken/60 p-4 text-center md:min-w-[15rem]">
        <p className="text-xs text-muted-foreground">Recall@10</p>
        <p className="mt-1 font-serif text-2xl font-semibold tabular-nums text-foreground">
          {formatScore(candidate?.['recall@10'])}
          <span className="ml-1.5 text-sm font-normal text-muted-foreground">ChronoLegal</span>
        </p>
        <p className="text-sm tabular-nums text-muted-foreground">{formatScore(baseline?.['recall@10'])} BM25</p>
        <button type="button" onClick={onOpen}
          className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-input/50 bg-card px-3 py-2 text-sm font-medium text-foreground shadow-sm hover:border-input/70 hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2">
          View full results <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}
