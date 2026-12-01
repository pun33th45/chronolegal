import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, Download, Loader2, Play, Square, Trophy } from 'lucide-react'
import api from '@/services/api'
import { cn } from '@/utils/cn'
import { ACTIVE, describeError, suitesApi, SYSTEM_LABEL, type Comparison, type SuiteId, type SuiteRun } from './api'

export const pct = (v: number | null | undefined, d = 0) => (v == null ? '—' : `${(v * 100).toFixed(d)}%`)
export const score = (v: number | null | undefined) => (v == null ? '—' : v.toFixed(3))
export const ms = (v: number | null | undefined) => (v == null ? '—' : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`)
export const sysLabel = (s: string) => SYSTEM_LABEL[s] ?? s

/** Difference in the metric's own unit: pp for shares, ms for latency, score otherwise. */
export function formatDiff(c: Comparison, v = c.mean_difference): string {
  if (c.key === 'latency_ms') return `${v > 0 ? '+' : ''}${Math.round(v)} ms`
  if (c.key.startsWith('recall') || ['judge_correct', 'appropriate_refusal', 'answered'].includes(c.key))
    return `${v > 0 ? '+' : ''}${(v * 100).toFixed(1)} pp`
  return `${v > 0 ? '+' : ''}${v.toFixed(3)}`
}

const VERDICT_TEXT: Record<Comparison['verdict'], string> = {
  better: 'Clearly better',
  worse: 'Clearly worse',
  inconclusive: 'No clear difference',
  insufficient_data: 'Too few questions',
}

export function VerdictBadge({ verdict }: { verdict: Comparison['verdict'] }) {
  return (
    <span className={cn('inline-flex rounded-full px-2 py-0.5 text-[11px] font-medium',
      verdict === 'better' && 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300',
      verdict === 'worse' && 'bg-destructive/10 text-destructive',
      (verdict === 'inconclusive' || verdict === 'insufficient_data') && 'bg-muted text-muted-foreground')}>
      {VERDICT_TEXT[verdict]}
    </span>
  )
}

/** Paired comparisons with their uncertainty — losses and ties included. */
export function ComparisonTable({ comparisons, caption }: { comparisons: Comparison[]; caption: string }) {
  if (!comparisons.length) return <p className="text-sm text-muted-foreground">No paired comparison in this run.</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-border text-left text-xs text-muted-foreground">
            <th className="py-2 pr-3 font-medium">Measure</th>
            <th className="py-2 pr-3 font-medium">Compared with</th>
            <th className="py-2 pr-3 text-right font-medium">ChronoLegal difference</th>
            <th className="py-2 pr-3 text-right font-medium">95% interval</th>
            <th className="py-2 pr-3 text-right font-medium">Questions better / worse / same</th>
            <th className="py-2 font-medium">Verdict</th>
          </tr>
        </thead>
        <tbody>
          {comparisons.map((c) => (
            <tr key={`${c.metric}-${c.baseline}`} className="border-b border-border/60">
              <td className="py-2 pr-3 text-foreground">{c.metric}{c.higher_is_better ? '' : ' (lower is better)'}</td>
              <td className="py-2 pr-3 text-muted-foreground">{sysLabel(c.baseline)}</td>
              <td className="py-2 pr-3 text-right tabular-nums text-foreground">{formatDiff(c)}</td>
              <td className="py-2 pr-3 text-right tabular-nums text-muted-foreground">{formatDiff(c, c.ci_low)} to {formatDiff(c, c.ci_high)}</td>
              <td className="py-2 pr-3 text-right tabular-nums text-muted-foreground">
                {c.higher_is_better ? `${c.wins} / ${c.losses} / ${c.ties}` : `${c.losses} / ${c.wins} / ${c.ties}`} (n={c.n})
              </td>
              <td className="py-2"><VerdictBadge verdict={c.verdict} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** "Where ChronoLegal wins" — only clear, measured wins from this run. */
export function WinsSummary({ wins, emptyText }: { wins: Comparison[]; emptyText?: string }) {
  return (
    <section aria-labelledby="wins-heading" className="rounded-xl border border-legal-gold/40 bg-legal-gold/5 p-4">
      <h3 id="wins-heading" className="flex items-center gap-2 font-serif text-lg font-semibold text-foreground">
        <Trophy className="h-4 w-4 text-legal-gold" aria-hidden="true" /> Where ChronoLegal wins
      </h3>
      <p className="mt-1 text-xs text-muted-foreground">
        Only measures where the whole 95% interval favours ChronoLegal, from at least 10 paired questions. Everything else,
        including losses and latency, is in the full comparison below.
      </p>
      {wins.length ? (
        <ul className="mt-3 space-y-1.5 text-sm" aria-label="Clear wins">
          {wins.map((c) => (
            <li key={`${c.metric}-${c.baseline}`} className="flex flex-wrap items-baseline gap-x-2">
              <CheckCircle2 className="h-3.5 w-3.5 flex-shrink-0 translate-y-0.5 text-legal-gold" aria-hidden="true" />
              <span className="font-medium text-foreground">{c.metric}</span>
              <span className="text-muted-foreground">vs {sysLabel(c.baseline)}:</span>
              <span className="tabular-nums text-foreground">{formatDiff(c)}</span>
              <span className="text-xs tabular-nums text-muted-foreground">
                (95% interval {formatDiff(c, c.ci_low)} to {formatDiff(c, c.ci_high)}, {c.n} questions)
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-sm text-foreground">{emptyText ?? 'No measure in this run shows a clear ChronoLegal win.'}</p>
      )}
    </section>
  )
}

const FILE_LABELS: Record<string, string> = {
  'results.json': 'Full results (JSON)', 'run_config.json': 'Run configuration', 'per_question.csv': 'Per question (CSV)',
  'aggregate_metrics.csv': 'Aggregates (CSV)', 'latency_breakdown.json': 'Latency by stage', 'rewrites.json': 'Query rewrites',
  'review_packet.csv': 'Blinded review packet', 'review_template.csv': 'Grading template', 'human_grades.csv': 'Human grades',
  'report.md': 'Report (Markdown)',
}

export function Downloads({ suite, run }: { suite: SuiteId; run: SuiteRun }) {
  const [error, setError] = useState<string | null>(null)
  if (!run.files?.length) return null
  return (
    <div className="flex flex-wrap items-center gap-2" aria-label="Downloads">
      {run.files.map((f) => (
        <button key={f} type="button" onClick={() => suitesApi.download(suite, run.id, f).catch((e) => setError(describeError(e)))}
          className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-1 text-xs text-muted-foreground hover:text-foreground">
          <Download className="h-3 w-3" aria-hidden="true" /> {FILE_LABELS[f] ?? f}
        </button>
      ))}
      {error && <span role="alert" className="text-xs text-destructive">{error}</span>}
    </div>
  )
}

interface Dataset { id: string; name?: string; questions?: number; valid: boolean }

/** Run controls, progress and the run picker for one suite. The run executes
 * on the server; this only polls its status, so the page never blocks. */
export function SuitePanel({
  suite, canRun, busy, runs, selected, onSelect, options,
}: {
  suite: SuiteId
  canRun: boolean
  busy: string | null
  runs: SuiteRun[]
  selected: SuiteRun | undefined
  onSelect: (id: string | undefined) => void
  options?: (set: (o: Record<string, unknown>) => void, value: Record<string, unknown>) => React.ReactNode
}) {
  const qc = useQueryClient()
  const datasets = useQuery({ queryKey: ['benchmarks', 'datasets'], queryFn: () => api.get<Dataset[]>('/benchmarks/datasets').then((r) => r.data) })
  const valid = (datasets.data ?? []).filter((d) => d.valid)
  const [opts, setOpts] = useState<Record<string, unknown>>({})
  const datasetId = (opts.dataset_id as string) || valid[valid.length - 1]?.id
  const start = useMutation({
    mutationFn: () => suitesApi.start(suite, { ...opts, dataset_id: datasetId }),
    onSuccess: (run) => { qc.invalidateQueries({ queryKey: ['suites'] }); onSelect(run.id) },
  })
  const active = selected && ACTIVE.includes(selected.state)
  const cancel = useMutation({ mutationFn: () => suitesApi.cancel(suite, selected!.id), onSuccess: () => qc.invalidateQueries({ queryKey: ['suites'] }) })
  const p = selected?.progress

  return (
    <div className="space-y-3 rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-muted-foreground">
          Run
          <select value={selected?.id ?? ''} onChange={(e) => onSelect(e.target.value || undefined)}
            className="mt-1 block rounded-md border border-border bg-background px-2 py-1.5 text-sm text-foreground">
            <option value="">{runs.length ? 'Choose a previous run…' : 'No runs yet'}</option>
            {runs.map((r) => (
              <option key={r.id} value={r.id}>{r.id} · {r.state}</option>
            ))}
          </select>
        </label>
        {canRun && (
          <>
            <label className="text-xs text-muted-foreground">
              Dataset
              <select value={datasetId ?? ''} onChange={(e) => setOpts((o) => ({ ...o, dataset_id: e.target.value }))}
                className="mt-1 block rounded-md border border-border bg-background px-2 py-1.5 text-sm text-foreground">
                {valid.map((d) => <option key={d.id} value={d.id}>{d.name ?? d.id} ({d.questions} questions)</option>)}
              </select>
            </label>
            {options?.((o) => setOpts((prev) => ({ ...prev, ...o })), opts)}
            <button type="button" onClick={() => start.mutate()} disabled={!!busy || start.isPending || !datasetId}
              className="inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground disabled:opacity-50">
              {start.isPending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
              Run
            </button>
          </>
        )}
        {canRun && active && (
          <button type="button" onClick={() => cancel.mutate()} disabled={cancel.isPending}
            className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-sm text-muted-foreground hover:text-foreground">
            <Square className="h-3.5 w-3.5" aria-hidden="true" /> Cancel
          </button>
        )}
      </div>
      {!canRun && <p className="text-xs text-muted-foreground">Only administrators can start runs; you can view every run.</p>}
      {busy && canRun && !active && <p className="text-xs text-muted-foreground">{busy}</p>}
      {start.isError && <p role="alert" className="text-sm text-destructive">{describeError(start.error)}</p>}
      {selected && active && (
        <div role="status" aria-live="polite" className="space-y-1">
          <p className="text-sm text-foreground">{p?.label ?? selected.phase ?? 'Running'}{p?.total ? ` · ${p.done} of ${p.total}` : ''}</p>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
            <div className="h-full bg-primary transition-all" style={{ width: p?.total ? `${Math.min(100, (p.done / p.total) * 100)}%` : '15%' }} />
          </div>
        </div>
      )}
      {selected && ['failed', 'cancelled', 'interrupted'].includes(selected.state) && (
        <p role="alert" className="text-sm text-destructive">
          This run is {selected.state}: {selected.error ?? 'no details'}. Its results are not shown as complete.
        </p>
      )}
    </div>
  )
}
