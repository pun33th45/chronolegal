import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Info, Play, Timer } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { cn } from '@/utils/cn'
import { benchmarksApi, describeActionError, type BenchmarkPreset, type BenchmarkRun, type DatasetInfo, type QuestionEvidence } from './api'
import { formatMs, formatScore } from './math'
import {
  bestOf, questionRows, readResults, runSeconds, SYSTEM_INFO, THREE_WAY_ORDER, threeWayRows,
  type ThreeWayRow, type ThreeWaySystem,
} from './threeWayModel'

// ─── Mode chooser + start ────────────────────────────────────────────────────

export function presetQuestionCount(p: BenchmarkPreset, datasets: DatasetInfo[]): number | null {
  if (p.question_ids) return p.question_ids.length
  return datasets.find((d) => d.id === p.dataset_id)?.questions ?? null
}

export function ThreeWayStart({ presets, datasets, disabled }: { presets: BenchmarkPreset[]; datasets: DatasetInfo[]; disabled?: boolean }) {
  const qc = useQueryClient()
  const [mode, setMode] = useState<BenchmarkPreset['id']>('quick')
  const chosen = presets.find((p) => p.id === mode) ?? presets[0]
  const start = useMutation({
    mutationFn: () => benchmarksApi.start({ preset: chosen!.id }),
    onSuccess: (run) => {
      qc.setQueryData<BenchmarkRun[]>(['benchmarks', 'runs'], (old) => [run, ...(old ?? []).filter((r) => r.id !== run.id)])
      qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] })
    },
    onError: (err) => {
      if ((err as { response?: { status?: number } })?.response?.status === 409) qc.invalidateQueries({ queryKey: ['benchmarks', 'runs'] })
    },
  })
  if (!chosen) return null
  const dataset = datasets.find((d) => d.id === chosen.dataset_id)
  const usable = !!dataset?.valid
  return (
    <div className="space-y-4" data-testid="three-way-start">
      <div role="radiogroup" aria-label="Benchmark size" className="grid gap-3 sm:grid-cols-2">
        {presets.map((p) => {
          const n = presetQuestionCount(p, datasets)
          const on = p.id === mode
          return (
            <button key={p.id} type="button" role="radio" aria-checked={on} onClick={() => setMode(p.id)}
              className={cn('rounded-xl border p-4 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                on ? 'border-legal-gold bg-legal-gold/10' : 'border-border bg-card hover:bg-muted/50')}>
              <span className="flex items-center justify-between gap-2">
                <span className="font-semibold text-foreground">{p.id === 'quick' ? 'Quick benchmark' : 'Extended benchmark'}</span>
                {p.id === 'quick' && <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">Default · for demos</span>}
              </span>
              <span className="mt-1 block text-sm text-muted-foreground">
                {n ?? '?'} questions × {p.systems.length} systems = <strong className="text-foreground">{n !== null ? n * p.systems.length : '?'} retrievals</strong>, top 10 each
              </span>
              <span className="mt-1 block text-xs text-muted-foreground">
                {p.id === 'quick' ? 'A small, balanced demonstration sample of the 30-question set.' : 'Every question of the 30-question set.'}
              </span>
            </button>
          )
        })}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => start.mutate()} disabled={disabled || !usable || start.isPending} className="gap-2">
          <Play className="h-4 w-4" aria-hidden="true" /> {start.isPending ? 'Starting…' : 'Start benchmark'}
        </Button>
        <p className="text-xs text-muted-foreground">
          Same questions, same relevance labels, same passages and same top 10 for all three systems. One timed retrieval per question per system, after untimed warm-up. No AI query rewriting.
        </p>
      </div>
      {!usable && <p className="text-xs text-destructive">The {chosen.dataset_id} dataset is missing or failed validation, so this benchmark cannot run.</p>}
      {start.isError && <p role="alert" className="text-xs text-destructive">{describeActionError(start.error, 'start')}</p>}
    </div>
  )
}

// ─── What each method does ───────────────────────────────────────────────────

export function MethodCards({ highlight }: { highlight?: boolean }) {
  return (
    <div className="grid gap-3 md:grid-cols-3" aria-label="Retrieval methods compared">
      {THREE_WAY_ORDER.map((k) => (
        <div key={k} className={cn('rounded-xl border p-3', highlight && k === 'hybrid' ? 'border-legal-gold/70 bg-legal-gold/5' : 'border-border')}>
          <p className="flex items-center gap-2 text-sm font-semibold text-foreground">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: SYSTEM_INFO[k].color }} aria-hidden="true" />
            {SYSTEM_INFO[k].name} <span className="font-normal text-muted-foreground">— {SYSTEM_INFO[k].kind}</span>
          </p>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{SYSTEM_INFO[k].what}</p>
        </div>
      ))}
    </div>
  )
}

// ─── Progress (from the server's counts) ─────────────────────────────────────

export function ThreeWayProgress({ run }: { run: BenchmarkRun }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(t)
  }, [])
  const p = run.progress
  const qDone = p.questions_done ?? 0
  const qTotal = p.questions_total ?? 0
  const pct = p.total ? Math.round((p.done / p.total) * 100) : 0
  const secs = runSeconds(run, now)
  const warming = run.phase === 'warming_up' || (run.state === 'running' && p.done === 0)
  return (
    <div className="space-y-2" data-testid="three-way-progress">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span className="font-medium text-foreground">
          {run.state === 'queued' ? 'Starting…' : run.state === 'finalizing' ? 'Saving results…'
            : warming ? 'Loading indexes and warming up models (not timed)…'
              : `Question ${Math.min(qDone + 1, qTotal)} of ${qTotal}`}
        </span>
        <span className="tabular-nums text-muted-foreground">
          {qDone} of {qTotal} questions complete · {p.done} of {p.total} retrievals{secs !== null && ` · ${secs.toFixed(1)} s`}
        </span>
      </div>
      <div role="progressbar" aria-label="Benchmark progress" aria-valuemin={0} aria-valuemax={p.total} aria-valuenow={p.done}
        aria-valuetext={`${p.done} of ${p.total} retrievals`} className="h-2.5 overflow-hidden rounded-full bg-muted">
        <div className="h-full rounded-full bg-legal-gold transition-[width] duration-300 motion-reduce:transition-none" style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

// ─── Results ─────────────────────────────────────────────────────────────────

function BarChart({ title, rows, value, format, max, best, note }: {
  title: string; rows: ThreeWayRow[]; value: (r: ThreeWayRow) => number | null; format: (v: number | null) => string
  max: number; best: ThreeWaySystem[]; note?: string
}) {
  return (
    <figure className="min-w-0 rounded-xl border border-border p-3">
      <figcaption className="mb-2 text-sm font-semibold text-foreground">{title}</figcaption>
      <ul className="space-y-[2px]">
        {rows.map((r) => {
          const v = value(r)
          const w = v !== null && max > 0 ? Math.max(1.5, (v / max) * 100) : 0
          const info = SYSTEM_INFO[r.system]
          return (
            <li key={r.system} className="grid grid-cols-[7.5rem_1fr] items-center gap-2 py-1 text-xs" title={`${info.name}: ${format(v)}`}>
              <span className={cn('truncate', r.system === 'hybrid' ? 'font-semibold text-foreground' : 'text-muted-foreground')}>{info.name}</span>
              <span className="flex min-w-0 items-center gap-2">
                <span className="h-4 rounded-r" style={{ width: `${w}%`, background: info.color, maxWidth: 'calc(100% - 4.5rem)' }} aria-hidden="true" />
                <span className={cn('shrink-0 tabular-nums', best.includes(r.system) ? 'font-semibold text-foreground' : 'text-muted-foreground')}>
                  {format(v)}{best.includes(r.system) && <span className="sr-only"> (best)</span>}
                </span>
              </span>
            </li>
          )
        })}
      </ul>
      {note && <p className="mt-2 text-[11px] text-muted-foreground">{note}</p>}
    </figure>
  )
}

const RANK_TEXT = (r: number | null | undefined) => (r === undefined ? '—' : r === null ? 'none in top 10' : `#${r}`)

export function ThreeWayResults({ run, questions, questionsLoading }: { run: BenchmarkRun; questions?: QuestionEvidence[]; questionsLoading?: boolean }) {
  const rows = threeWayRows(run.summary?.systems ?? [], run.retrievals)
  const quick = run.request?.preset === 'quick'
  const n = rows[0]?.questions ?? 0
  const secs = runSeconds(run)
  const bestR = bestOf(rows, 'recall10', true)
  const bestM = bestOf(rows, 'mrr10', true)
  const bestH = bestOf(rows, 'hits', true)
  const fastMed = bestOf(rows, 'latencyMedian', false)
  const fastMean = bestOf(rows, 'latencyMean', false)
  const maxLat = Math.max(0, ...rows.map((r) => r.latencyMedian ?? 0))
  const qRows = questions ? questionRows(questions) : []
  const cell = (on: boolean) => cn('px-3 py-2.5 text-right tabular-nums', on && 'font-semibold text-foreground')
  return (
    <div className="space-y-5" data-testid="three-way-results">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className={cn('rounded-full px-2.5 py-0.5 text-xs font-medium', quick ? 'bg-legal-gold/15 text-foreground' : 'bg-muted text-foreground')}>
          {quick ? `Quick benchmark · demonstration sample of ${n} questions` : `Extended benchmark · ${n} questions`}
        </span>
        <span className="text-xs text-muted-foreground">
          {n * rows.length} retrievals measured{secs !== null && <> · total run time <strong className="text-foreground">{secs.toFixed(1)} s</strong></>} · measured {run.finished_at ? new Date(run.finished_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : ''}
        </span>
      </div>

      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full min-w-[44rem] text-sm">
          <caption className="sr-only">Retrieval results for the three systems on the same questions</caption>
          <thead className="bg-muted/50 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-3 py-2 text-left font-medium">System</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Recall@10</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">MRR@10</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Hit@10</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Avg latency</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Median latency</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Retrievals OK / failed</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.system} data-system={r.system} className={cn('border-t border-border', r.system === 'hybrid' && 'bg-legal-gold/5')}>
                <th scope="row" className="px-3 py-2.5 text-left font-normal">
                  <span className="flex items-center gap-2">
                    <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: SYSTEM_INFO[r.system].color }} aria-hidden="true" />
                    <span className={cn('text-foreground', r.system === 'hybrid' && 'font-semibold')}>{SYSTEM_INFO[r.system].name}</span>
                    <span className="text-xs text-muted-foreground">{SYSTEM_INFO[r.system].kind}</span>
                  </span>
                </th>
                <td className={cell(bestR.includes(r.system))}>{formatScore(r.recall10)}</td>
                <td className={cell(bestM.includes(r.system))}>{formatScore(r.mrr10)}</td>
                <td className={cell(bestH.includes(r.system))}>{r.hits ?? '—'} / {r.questions}</td>
                <td className={cell(fastMean.includes(r.system))}>{formatMs(r.latencyMean)}</td>
                <td className={cell(fastMed.includes(r.system))}>{formatMs(r.latencyMedian)}</td>
                <td className="px-3 py-2.5 text-right tabular-nums text-muted-foreground">
                  {r.ok ?? '—'} / <span className={cn((r.failed ?? 0) > 0 && 'font-semibold text-destructive')}>{r.failed ?? '—'}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="-mt-3 text-xs text-muted-foreground">
        Bold marks the best value in each column (ties all bold). Recall@10: share of the labelled relevant passages found in the top 10. MRR@10: 1 ÷ rank of the first relevant passage, averaged. Hit@10: questions with at least one relevant passage in the top 10. Latency: retrieval only, per question, no answer generation.
      </p>

      <div className="grid gap-3 md:grid-cols-3">
        <BarChart title="Recall@10 (higher is better)" rows={rows} value={(r) => r.recall10} format={formatScore} max={1} best={bestR} />
        <BarChart title="MRR@10 (higher is better)" rows={rows} value={(r) => r.mrr10} format={formatScore} max={1} best={bestM} />
        <BarChart title="Median latency (lower is faster)" rows={rows} value={(r) => r.latencyMedian} format={formatMs} max={maxLat} best={fastMed}
          note="ChronoLegal does more work per question (two retrievers, fusion and a cross-encoder), so it is expected to be slower." />
      </div>

      <div className="rounded-xl border border-border bg-surface-sunken/40 p-4" data-testid="three-way-reading">
        <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-foreground"><Info className="h-4 w-4" aria-hidden="true" /> What the measured numbers show</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-foreground/90">
          {readResults(rows, n, quick).map((s) => <li key={s}>{s}</li>)}
        </ul>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-semibold text-foreground">Question by question — rank of the first relevant passage</h3>
        {questionsLoading ? <p className="text-xs text-muted-foreground">Loading…</p> : qRows.length > 0 && (
          <div className="overflow-x-auto rounded-xl border border-border">
            <table className="w-full min-w-[44rem] text-sm" data-testid="three-way-questions">
              <thead className="bg-muted/50 text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2 text-left font-medium">Question</th>
                  {rows.map((r) => <th key={r.system} scope="col" className="px-3 py-2 text-right font-medium">{SYSTEM_INFO[r.system].name}</th>)}
                </tr>
              </thead>
              <tbody>
                {qRows.map((q) => {
                  const ranks = rows.map((r) => q.bySystem[r.system]?.rank ?? null).filter((x): x is number => x !== null)
                  const top = ranks.length ? Math.min(...ranks) : null
                  return (
                    <tr key={q.id} className="border-t border-border align-top">
                      <td className="px-3 py-2 text-xs text-foreground"><span className="text-muted-foreground">{q.id}</span> {q.question} <span className="text-muted-foreground">({q.relevant} relevant)</span></td>
                      {rows.map((r) => {
                        const x = q.bySystem[r.system]
                        return (
                          <td key={r.system} className={cn('px-3 py-2 text-right text-xs tabular-nums', x?.rank != null && x.rank === top ? 'font-semibold text-foreground' : 'text-muted-foreground')}>
                            {RANK_TEXT(x?.rank)}
                            {x?.recall != null && <span className="block text-[11px] font-normal text-muted-foreground">recall {formatScore(x.recall)}</span>}
                          </td>
                        )
                      })}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <p className="flex items-start gap-2 text-xs text-muted-foreground">
        <Timer className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        {quick
          ? 'A live demonstration on a small sample, not a replacement for the full evaluation. The full 30-question benchmark (Extended) and the frozen 78-question held-out results are kept unchanged.'
          : 'The frozen 78-question held-out results are kept unchanged and are reported separately.'}
        {' '}Relevance labels were assigned before these runs and are never changed by them.
      </p>
    </div>
  )
}
