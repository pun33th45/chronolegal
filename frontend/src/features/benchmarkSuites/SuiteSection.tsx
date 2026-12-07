import { useQuery } from '@tanstack/react-query'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton } from '@/components/ui/Skeleton'
import { AblationView } from './AblationView'
import { AnswerQualityView } from './AnswerQualityView'
import { RobustnessView } from './RobustnessView'
import { ACTIVE, suitesApi, type AblationResults, type AnswerResults, type RobustnessResults, type SuiteId, type SuiteRun } from './api'
import { Downloads, SuitePanel, WinsSummary } from './common'
import { useSelectedRun } from './Tabs'

const INTRO: Record<SuiteId, string> = {
  ablation: 'Four configurations built from the production retrieval components — BM25 only, dense LegalBERT only, hybrid candidates with fusion but no rerank, and full ChronoLegal — on the same questions, corpus and labels.',
  answer_quality: 'The same LLM, prompts and settings answer each question twice: once from BM25’s top passages and once from ChronoLegal’s. Only retrieval differs. Includes questions the corpus cannot answer, to test refusals.',
  robustness: 'Retrieval quality and latency by query category, for the whole collection and for one judgment (the two scopes production uses), with errors and timeouts counted and cold start measured separately.',
}

export function SuiteSection({ suite }: { suite: SuiteId }) {
  const config = useQuery({ queryKey: ['suites', 'config'], queryFn: suitesApi.config, refetchInterval: 10_000 })
  const runs = useQuery({
    queryKey: ['suites', suite, 'runs'], queryFn: () => suitesApi.runs(suite),
    refetchInterval: (q) => (q.state.data?.some((r) => ACTIVE.includes(r.state)) ? 2000 : false),
  })
  // Only a run the user starts or opens is shown — never the newest one by default.
  const [selectedId, setPicked] = useSelectedRun()
  const list = runs.data ?? []
  const run = useQuery({
    queryKey: ['suites', suite, 'run', selectedId], queryFn: () => suitesApi.run(suite, selectedId!), enabled: !!selectedId,
    refetchInterval: (q) => (q.state.data && ACTIVE.includes(q.state.data.state) ? 2000 : false),
  })
  const r = run.data
  const canRun = !!config.data?.can_run

  if (runs.isLoading || config.isLoading) return <Skeleton className="h-64 rounded-xl" />
  if (runs.isError) return <ErrorState title="Couldn’t load runs" description="The benchmark runs could not be loaded." onRetry={() => runs.refetch()} />

  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">{INTRO[suite]}</p>
      <SuitePanel
        suite={suite} canRun={canRun} busy={config.data?.busy ?? null} runs={list} selected={r ?? list.find((x) => x.id === selectedId)}
        onSelect={setPicked}
        options={(set, value) => (
          <>
            {suite !== 'answer_quality' && (
              <label className="text-xs text-muted-foreground">
                Trials
                <select value={String(value.trials ?? 3)} onChange={(e) => set({ trials: Number(e.target.value) })}
                  className="mt-1 block rounded-md border border-border bg-background px-2 py-1.5 text-sm text-foreground">
                  {Array.from({ length: config.data?.max_trials ?? 5 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n}</option>)}
                </select>
              </label>
            )}
            {suite === 'answer_quality' && (
              <label className="text-xs text-muted-foreground">
                Automated judge
                <select value={value.judge === 'llm' ? `llm:${value.judge_model}` : 'none'}
                  onChange={(e) => {
                    const v = e.target.value
                    set(v === 'none' ? { judge: 'none', judge_model: undefined } : { judge: 'llm', judge_model: v.slice(4) })
                  }}
                  className="mt-1 block rounded-md border border-border bg-background px-2 py-1.5 text-sm text-foreground">
                  <option value="none">None (human review only)</option>
                  {(config.data?.judge_models ?? []).map((m) => <option key={m} value={`llm:${m}`}>LLM judge: {m}</option>)}
                </select>
              </label>
            )}
          </>
        )}
      />
      {run.isError && <ErrorState title="Couldn’t load this run" description="Try again." onRetry={() => run.refetch()} />}
      {!selectedId && (
        <p className="rounded-xl border border-dashed border-border p-6 text-sm text-muted-foreground">
          {list.length
            ? 'No results shown yet. Run this benchmark, or choose a previous run above to view it.'
            : 'No runs yet. Nothing is shown until a run has measured real results.'}
        </p>
      )}
      {r?.state === 'completed' && r.results && (
        <>
          <WinsSummary wins={r.wins ?? []} />
          {suite === 'ablation' && <AblationView results={r.results as AblationResults} />}
          {suite === 'answer_quality' && <AnswerQualityView results={r.results as AnswerResults} runId={r.id} humanReview={r.human_review} canRun={canRun} />}
          {suite === 'robustness' && <RobustnessView results={r.results as RobustnessResults} endToEnd={r.end_to_end} />}
          <RunRecord run={r} />
          <Downloads suite={suite} run={r} />
        </>
      )}
    </div>
  )
}

function RunRecord({ run }: { run: SuiteRun }) {
  const c = run.config ?? {}
  const s = c.settings ?? {}
  const m = c.measurement ?? {}
  const items: [string, string][] = [
    ['Run', `${run.id} · ${run.created_at ?? ''}`],
    ['Git', c.git?.commit ? `${String(c.git.commit).slice(0, 10)}${c.git.dirty ? ' (uncommitted changes)' : ''}` : 'not available'],
    ['Dataset', c.dataset ? `${c.dataset.name} v${c.dataset.version} · ${c.dataset.questions} questions · sha256 ${String(c.dataset.sha256).slice(0, 12)}…` : '—'],
    ['Labels', c.labels?.human_reviewed === false ? 'AI-assigned, not yet reviewed by a person' : (c.labels?.description ?? '—').slice(0, 120)],
    ['Corpus', c.corpus ? `${c.corpus.passages} passages · ${Object.keys(c.corpus.judgments ?? {}).length} judgments · sha256 ${String(c.corpus.sha256).slice(0, 12)}…` : '—'],
    ['Retrieval settings', `TOP_K_RETRIEVAL ${s.TOP_K_RETRIEVAL} · BM25 candidates ${s.HYBRID_BM25_CANDIDATES} · rerank keeps ${s.TOP_K_RERANKED} · gate ${s.SIMILARITY_THRESHOLD}`],
    ['Models', `${s.EMBEDDING_MODEL ?? '—'} · ${s.RERANKER_MODEL ?? '—'}${c.generation ? ` · ${c.generation.model} (prompt ${c.generation.system_prompt_sha256})` : ''}`],
    ['Measurement', `${m.trials ?? '—'} trial(s) · warm-up ${m.warm_up?.warmup_queries ?? '—'} queries · query-vector cache ${m.query_embedding_cache ?? '—'} · ${m.cpu ?? ''} (${m.logical_cpus ?? '?'} CPUs)`],
    ['Integrity', c.integrity ? (c.integrity.unchanged ? 'corpus unchanged during the run' : 'corpus CHANGED during the run') : '—'],
  ]
  return (
    <details className="rounded-xl border border-border bg-card p-4 text-xs">
      <summary className="cursor-pointer text-sm font-medium text-foreground">Run record and reproducibility</summary>
      <dl className="mt-3 grid gap-x-4 gap-y-1.5 sm:grid-cols-[10rem_1fr]">
        {items.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="break-words text-foreground">{v}</dd>
          </div>
        ))}
      </dl>
    </details>
  )
}
