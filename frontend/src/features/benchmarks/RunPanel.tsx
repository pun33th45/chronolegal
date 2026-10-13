import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, Loader2, Play, ShieldCheck, Square } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import type { BenchmarkConfig, BenchmarkRun, CorpusSummary, DatasetInfo, Experiment, RewriteMode } from './api'
import { benchmarksApi, describeActionError } from './api'
import { BM25_COLOR, HYBRID_COLOR } from './Charts'
import { EXPERIMENT_LABELS, elapsedSeconds, experimentLabel, formatDuration, systemLabel } from './math'
import { SystemColumns } from './Summary'

const FIELD = 'h-10 w-full rounded-lg border border-input bg-card px-3 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40 focus:border-primary disabled:opacity-60'

const MODE_LABELS: Record<string, string> = {
  end_to_end: 'End-to-end — each system as configured',
  matched_all: 'Ranking only — same candidates (all passages)',
  matched_dense: 'Ranking only — same candidates (production dense pool)',
}

const REWRITE_TEXT: Record<RewriteMode, string> = {
  off: 'Off — the question as written (deterministic)',
  replay: 'Replay saved rewrites from an earlier run (deterministic)',
  llm: 'LLM rewrite, as in production (varies between runs)',
}

function short(sha?: string | null, n = 12) {
  return sha ? `${sha.slice(0, n)}…` : '—'
}

/** Ticks once a second while `on`. */
function useNow(on: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [on])
  return now
}

interface StartProps {
  config: BenchmarkConfig
  datasets: DatasetInfo[]
  runs: BenchmarkRun[]
  corpus?: CorpusSummary
  activeRun?: BenchmarkRun
}

/** Configure → review → confirm. Only a click on "Confirm and start" sends a request. */
export function StartBenchmark({ config, datasets, runs, corpus, activeRun }: StartProps) {
  const qc = useQueryClient()
  const valid = datasets.filter((d) => d.valid && (d.questions ?? 0) > 0)
  const invalid = datasets.filter((d) => !d.valid || (d.questions ?? 0) === 0)
  const [datasetId, setDatasetId] = useState(valid[0]?.id ?? '')
  const [experiment, setExperiment] = useState<Experiment>('end_to_end')
  const [rewrite, setRewrite] = useState<RewriteMode>('off')
  const [replayRun, setReplayRun] = useState('')
  const [confirming, setConfirming] = useState(false)
  useEffect(() => {
    if (!datasetId && valid[0]) setDatasetId(valid[0].id)
  }, [datasetId, valid])

  const dataset = valid.find((d) => d.id === datasetId)
  const replayable = useMemo(
    () => runs.filter((r) => r.state === 'completed' && r.request?.dataset_id === datasetId && String(r.request?.rewrite ?? '').startsWith('llm')),
    [runs, datasetId],
  )
  const start = useMutation({
    mutationFn: () => benchmarksApi.start({
      dataset_id: datasetId, experiment, systems: ['bm25', 'hybrid'], rewrite, replay_run_id: rewrite === 'replay' ? replayRun : null,
    }),
    onSuccess: (run) => {
      // Show the active run at once; polling then takes over.
      qc.setQueryData<BenchmarkRun[]>(['benchmarks', 'runs'], (old) => [run, ...(old ?? []).filter((r) => r.id !== run.id)])
      qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] })
      qc.invalidateQueries({ queryKey: ['benchmarks', 'config'] })
      setConfirming(false)
    },
    onError: (err) => {
      // 409: a run is already going (another tab, or a click before a
      // refresh) — show it instead of starting a second one.
      if ((err as { response?: { status?: number } })?.response?.status === 409) {
        qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] })
        qc.invalidateQueries({ queryKey: ['benchmarks', 'config'] })
      }
    },
  })
  const busy = !!activeRun || start.isPending
  const problems: string[] = []
  if (!dataset) problems.push(valid.length ? 'Choose a dataset.' : 'No dataset passed validation, so nothing can be run.')
  if (rewrite === 'replay' && !replayRun) problems.push('Choose an earlier run whose query rewrites to replay.')
  const canStart = problems.length === 0 && !busy

  const facts: [string, React.ReactNode][] = [
    ['Dataset', dataset ? `${dataset.name ?? dataset.id}${dataset.version ? ` v${dataset.version}` : ''}` : '—'],
    ['Questions', dataset?.questions ?? '—'],
    ['Labelled relevant passages', dataset?.labelled_passages ?? '—'],
    ['Dataset fingerprint', <span key="d" className="font-mono text-xs">{short(dataset?.sha256)}</span>],
    ['Corpus', corpus ? `${corpus.passages} passages · ${corpus.judgments.length} judgment${corpus.judgments.length === 1 ? '' : 's'}` : '—'],
    ['Corpus fingerprint', <span key="c" className="font-mono text-xs">{short(corpus?.sha256)}</span>],
    ['Experiment', MODE_LABELS[experiment] ?? experiment],
    ['Query rewrite', REWRITE_TEXT[rewrite]],
    ['Metrics', `Recall@${config.cutoffs.join(', Recall@')}, MRR@${config.mrr_cutoff}`],
  ]

  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault()
        if (!canStart) return
        if (!confirming) setConfirming(true)
        else start.mutate()
      }}
    >
      <div className="grid gap-4 md:grid-cols-3">
        <label className="block text-xs font-medium text-muted-foreground">
          Dataset
          <select className={`${FIELD} mt-1.5`} value={datasetId} disabled={valid.length === 0 || confirming}
            onChange={(e) => setDatasetId(e.target.value)}>
            {valid.length === 0 && <option value="">No valid dataset available</option>}
            {valid.map((d) => <option key={d.id} value={d.id}>{d.name ?? d.id} — {d.questions} questions</option>)}
          </select>
        </label>
        <label className="block text-xs font-medium text-muted-foreground">
          Comparison mode
          <select className={`${FIELD} mt-1.5`} value={experiment} disabled={confirming} onChange={(e) => setExperiment(e.target.value as Experiment)}>
            {config.experiments.map((x) => <option key={x.id} value={x.id}>{MODE_LABELS[x.id] ?? EXPERIMENT_LABELS[x.id] ?? x.id}</option>)}
          </select>
        </label>
        <label className="block text-xs font-medium text-muted-foreground">
          Query rewrite (ChronoLegal)
          <select className={`${FIELD} mt-1.5`} value={rewrite} disabled={confirming} onChange={(e) => setRewrite(e.target.value as RewriteMode)}>
            {(['off', 'replay', 'llm'] as RewriteMode[]).filter((m) => config.rewrite_options.includes(m)).map((m) => (
              <option key={m} value={m} disabled={m === 'replay' && replayable.length === 0}>{REWRITE_TEXT[m]}</option>
            ))}
          </select>
        </label>
      </div>

      {rewrite === 'replay' && (
        <label className="block max-w-md text-xs font-medium text-muted-foreground">
          Rewrites from
          <select className={`${FIELD} mt-1.5`} value={replayRun} disabled={confirming} onChange={(e) => setReplayRun(e.target.value)}>
            <option value="">Choose a run…</option>
            {replayable.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
          </select>
        </label>
      )}

      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span className="font-medium">Cutoffs</span>
        {[...config.cutoffs.map((k) => `Recall@${k}`), `MRR@${config.mrr_cutoff}`].map((m) => (
          <span key={m} className="rounded-full border border-border bg-muted/40 px-2.5 py-0.5 text-foreground">{m}</span>
        ))}
        <span>— fixed by the benchmark runner.</span>
        <span className="ml-auto inline-flex items-center gap-1.5">
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: BM25_COLOR }} aria-hidden="true" />BM25</span>
          vs
          <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: HYBRID_COLOR }} aria-hidden="true" />ChronoLegal hybrid</span>
        </span>
      </div>

      <section aria-label="What will be tested" className={`rounded-xl border p-4 ${confirming ? 'border-legal-gold bg-legal-gold/5' : 'border-border bg-muted/20'}`}>
        <p className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-muted-foreground">
          {confirming ? 'Confirm this benchmark' : 'What will be tested'}
        </p>
        <dl className="grid gap-x-6 gap-y-1.5 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {facts.map(([k, v]) => (
            <div key={k} className="flex items-baseline justify-between gap-3 border-b border-border/60 py-1">
              <dt className="text-xs text-muted-foreground">{k}</dt>
              <dd className="text-right tabular-nums text-foreground">{v}</dd>
            </div>
          ))}
        </dl>
        {dataset?.description && (
          <p className="mt-3 text-xs leading-relaxed text-muted-foreground"><span className="font-medium text-foreground">About the labels:</span> {dataset.description}</p>
        )}
        {confirming && dataset && (
          <p className="mt-3 text-sm text-foreground">
            This runs {dataset.questions} questions through both systems ({(dataset.questions ?? 0) * 2} retrievals) against the read-only corpus.
            {rewrite === 'llm' && ' LLM rewriting calls the configured LLM provider once per question.'}
          </p>
        )}
      </section>

      {invalid.length > 0 && (
        <details className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs">
          <summary className="cursor-pointer font-medium text-foreground">
            <AlertTriangle className="mr-1 inline h-3.5 w-3.5 text-amber-600" aria-hidden="true" />
            {invalid.length} dataset{invalid.length === 1 ? '' : 's'} cannot be run (placeholder or unknown passage IDs, or no questions)
          </summary>
          <ul className="mt-2 space-y-2">
            {invalid.map((d) => (
              <li key={d.id}><span className="font-mono">{d.id}</span>
                <ul className="mt-1 list-disc pl-5 text-muted-foreground">{(d.errors.length ? d.errors : ['No questions.']).map((e, i) => <li key={i}>{e}</li>)}</ul>
              </li>
            ))}
          </ul>
        </details>
      )}

      {problems.length > 0 && (
        <ul className="text-xs text-muted-foreground" aria-live="polite">{problems.map((p) => <li key={p}>• {p}</li>)}</ul>
      )}
      {start.isError && (
        <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {describeActionError(start.error, 'start')}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" size="lg" disabled={!canStart} loading={start.isPending}
          className="gap-2 bg-legal-navy px-6 text-base text-white hover:bg-legal-navy-light">
          {confirming ? <Check className="h-4 w-4" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
          {activeRun ? 'A benchmark is running…' : confirming ? 'Confirm and start' : 'Start Benchmark'}
        </Button>
        {confirming && !start.isPending && (
          <Button type="button" variant="secondary" onClick={() => setConfirming(false)}>Back</Button>
        )}
      </div>
    </form>
  )
}

const STEPS: { state: BenchmarkRun['state']; label: string }[] = [
  { state: 'queued', label: 'Queued' },
  { state: 'running', label: 'Running' },
  { state: 'finalizing', label: 'Finalizing' },
  { state: 'completed', label: 'Completed' },
]

function Steps({ state }: { state: BenchmarkRun['state'] }) {
  const at = STEPS.findIndex((s) => s.state === state)
  return (
    <ol className="flex flex-wrap items-center gap-2 text-xs" aria-label="Run state">
      {STEPS.map((s, i) => (
        <li key={s.state} className="flex items-center gap-2" aria-current={i === at ? 'step' : undefined}>
          <span className={`inline-flex h-6 items-center gap-1 rounded-full border px-2.5 ${
            i < at ? 'border-legal-navy/30 bg-legal-navy/10 text-foreground' : i === at ? 'border-legal-gold bg-legal-gold/15 font-semibold text-foreground' : 'border-border text-muted-foreground'}`}>
            {i < at && <Check className="h-3 w-3" aria-hidden="true" />}
            {i === at && <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />}
            {s.label}
          </span>
          {i < STEPS.length - 1 && <span className="h-px w-4 bg-border" aria-hidden="true" />}
        </li>
      ))}
    </ol>
  )
}

/** A run in progress: real state, progress and live (provisional) metrics from the server. */
export function ActiveRun({ run, canCancel }: { run: BenchmarkRun; canCancel: boolean }) {
  const qc = useQueryClient()
  const now = useNow(true)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const cancel = useMutation({
    mutationFn: () => benchmarksApi.cancel(run.id),
    onSettled: () => qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] }),
  })
  const p = run.progress
  const qTotal = p.questions_total ?? null
  const qDone = p.questions_done ?? null
  const systems = p.systems ?? []
  const pct = p.total ? Math.round((p.done / p.total) * 100) : 0
  // Questions run in order, each through every system in turn (runner.run_benchmark).
  const current = run.state === 'running' && qTotal !== null && qDone !== null && qDone < qTotal ? qDone + 1 : null
  const currentSystem = run.state === 'running' && systems.length && p.done < p.total ? systems[p.done % systems.length] : null
  const elapsed = elapsedSeconds(run.started_at ?? run.created_at, null, now)

  return (
    <section aria-labelledby="active-h" aria-live="polite" className="rounded-2xl border-2 border-legal-gold/60 bg-card p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="active-h" className="font-serif text-lg font-semibold text-foreground">Benchmark in progress — {experimentLabel(run)}</h2>
          <p className="font-mono text-[11px] text-muted-foreground break-all">run {run.id}</p>
        </div>
        <Steps state={run.state} />
      </div>

      <div className="mt-4 grid gap-3 text-sm sm:grid-cols-4">
        <div><p className="text-xs text-muted-foreground">Now</p>
          <p className="font-medium text-foreground">
            {run.state === 'queued' ? 'Waiting to start' : run.state === 'finalizing' ? 'Writing results and re-checking the corpus'
              : current ? `Question ${current} of ${qTotal}` : 'Running'}
          </p>
          {currentSystem && <p className="text-xs text-muted-foreground">{systemLabel(currentSystem)} retrieving</p>}
        </div>
        <div><p className="text-xs text-muted-foreground">Questions completed</p>
          <p className="font-serif text-xl font-semibold tabular-nums">{qDone ?? '—'}{qTotal !== null ? <span className="text-sm text-muted-foreground"> / {qTotal}</span> : null}</p></div>
        <div><p className="text-xs text-muted-foreground">Retrievals</p>
          <p className="font-serif text-xl font-semibold tabular-nums">{p.done}<span className="text-sm text-muted-foreground"> / {p.total}</span></p></div>
        <div><p className="text-xs text-muted-foreground">Elapsed</p>
          <p className="font-serif text-xl font-semibold tabular-nums">{formatDuration(elapsed)}</p></div>
      </div>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Benchmark progress">
        <div className="h-full rounded-full bg-legal-gold transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>

      {run.live && run.live.systems.length > 0 ? (
        <div className="mt-5">
          <p className="mb-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Live, provisional:</span> measured over the {run.live.questions} question{run.live.questions === 1 ? '' : 's'} both
            systems have finished so far. Final results replace these when the run completes.
          </p>
          <SystemColumns summary={run.live} />
        </div>
      ) : (
        <p className="mt-4 text-xs text-muted-foreground">Metrics appear after the first question has been run by both systems.</p>
      )}

      {canCancel && run.state !== 'finalizing' && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          {!confirmCancel ? (
            <Button type="button" variant="secondary" size="sm" onClick={() => setConfirmCancel(true)} className="gap-1.5">
              <Square className="h-3.5 w-3.5" aria-hidden="true" /> Cancel run
            </Button>
          ) : (
            <>
              <span className="text-xs text-foreground">Stop after the retrieval in progress? No final results will be saved.</span>
              <Button type="button" variant="destructive" size="sm" loading={cancel.isPending} onClick={() => cancel.mutate()}>Stop the run</Button>
              <Button type="button" variant="ghost" size="sm" onClick={() => setConfirmCancel(false)}>Keep running</Button>
            </>
          )}
          {cancel.isError && <span role="alert" className="text-xs text-destructive">{describeActionError(cancel.error, 'cancel')}</span>}
        </div>
      )}
    </section>
  )
}

const ENDED_TEXT: Partial<Record<BenchmarkRun['state'], string>> = {
  failed: 'The latest run failed',
  cancelled: 'The latest run was cancelled',
  interrupted: 'The latest run was interrupted',
}

/** A run that ended without results; shows only what the server genuinely saved. */
export function RunOutcome({ run }: { run: BenchmarkRun }) {
  if (!ENDED_TEXT[run.state]) return null
  const qTotal = run.progress.questions_total
  return (
    <section role="alert" className="rounded-2xl border border-destructive/30 bg-destructive/5 p-5 text-sm">
      <p className="font-medium text-destructive">{ENDED_TEXT[run.state]} <span className="font-mono text-[11px] text-muted-foreground">({run.id})</span></p>
      {run.error && <p className="mt-1 text-foreground/80">{run.error}</p>}
      {run.integrity && run.integrity.unchanged === false && (
        <p className="mt-1 text-xs text-foreground/80">Corpus fingerprint {short(run.integrity.before)} before, {short(run.integrity.after)} after.</p>
      )}
      {run.live && run.live.systems.length > 0 && (
        <div className="mt-4">
          <p className="mb-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Partial, not final results:</span> {run.live.questions}
            {qTotal ? ` of ${qTotal}` : ''} questions were finished by both systems before the run stopped.
          </p>
          <SystemColumns summary={run.live} />
        </div>
      )}
    </section>
  )
}

/** Integrity line for a completed run started in the app. */
export function IntegrityNote({ run }: { run: BenchmarkRun }) {
  const i = run.integrity ?? run.config?.integrity
  if (!i || i.unchanged === null) return null
  return (
    <p className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
      <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
      {i.unchanged ? 'Corpus unchanged during the run' : 'Corpus changed during the run'} — fingerprint <span className="font-mono">{short(i.before, 16)}</span>
    </p>
  )
}
