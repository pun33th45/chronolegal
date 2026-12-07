import { useState } from 'react'
import { CartesianGrid, LabelList, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'
import { AXIS, GRID, LABEL, TableToggle, TipBox } from '@/features/benchmarks/Charts'
import { cn } from '@/utils/cn'
import { CONFIG_COLORS, type AblationResults, type Aggregate } from './api'
import { ComparisonTable, ms, pct, score } from './common'

const METRICS: { key: keyof Aggregate; label: string; fmt: (v: number) => string; higher: boolean; winnerKey: string }[] = [
  { key: 'recall@5', label: 'Recall@5', fmt: (v) => pct(v, 1), higher: true, winnerKey: 'recall@5' },
  { key: 'recall@10', label: 'Recall@10', fmt: (v) => pct(v, 1), higher: true, winnerKey: 'recall@10' },
  { key: 'mrr@10', label: 'MRR@10', fmt: score, higher: true, winnerKey: 'mrr@10' },
  { key: 'ndcg@10', label: 'nDCG@10', fmt: score, higher: true, winnerKey: 'ndcg@10' },
  { key: 'latency_ms_median', label: 'Median latency', fmt: ms, higher: false, winnerKey: 'latency_ms_median' },
  { key: 'latency_ms_p95', label: 'p95 latency', fmt: ms, higher: false, winnerKey: 'latency_ms_p95' },
]
const QUALITY_AXES = [
  { key: 'ndcg@10', label: 'nDCG@10' },
  { key: 'recall@10', label: 'Recall@10' },
  { key: 'mrr@10', label: 'MRR@10' },
] as const

export function AblationView({ results }: { results: AblationResults }) {
  const { aggregates, winners, config_labels: labels } = results
  const [quality, setQuality] = useState<(typeof QUALITY_AXES)[number]['key']>('ndcg@10')
  const qLabel = QUALITY_AXES.find((q) => q.key === quality)!.label
  const points = aggregates.map((a) => ({
    system: a.system, label: labels[a.system] ?? a.system, short: (labels[a.system] ?? a.system).split(' · ')[0],
    x: a.latency_ms_median, y: a[quality] as number,
  }))

  return (
    <div className="space-y-6">
      <section aria-labelledby="abl-table">
        <h3 id="abl-table" className="font-serif text-lg font-semibold text-foreground">Four-way comparison</h3>
        <p className="mb-2 text-xs text-muted-foreground">
          {results.questions} questions, {results.trials} timed trial(s) each, same corpus, labels and rules for every
          configuration. The best value of each measure is marked; latency is retrieval only.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Retrieval ablation results by configuration</caption>
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Configuration</th>
                {METRICS.map((m) => <th key={m.label} className="py-2 pr-3 text-right font-medium">{m.label}</th>)}
                <th className="py-2 pr-3 text-right font-medium">Candidate recall</th>
                <th className="py-2 pr-3 text-right font-medium">Pool size</th>
                <th className="py-2 text-right font-medium">Errors</th>
              </tr>
            </thead>
            <tbody>
              {aggregates.map((a) => (
                <tr key={a.system} className="border-b border-border/60">
                  <th scope="row" className="py-2 pr-3 text-left font-medium text-foreground">
                    <span className="mr-2 inline-block h-2.5 w-2.5 rounded-sm align-middle" style={{ background: CONFIG_COLORS[a.system] }} aria-hidden="true" />
                    {labels[a.system] ?? a.system}
                  </th>
                  {METRICS.map((m) => {
                    const best = (winners[m.winnerKey] ?? []).includes(a.system)
                    return (
                      <td key={m.label} className={cn('py-2 pr-3 text-right tabular-nums', best ? 'font-semibold text-foreground' : 'text-muted-foreground')}>
                        {m.fmt(a[m.key] as number)}
                        {best && <span className="ml-1 text-[10px] font-medium text-legal-gold">best</span>}
                      </td>
                    )
                  })}
                  <td className="py-2 pr-3 text-right tabular-nums text-muted-foreground">{pct(a.candidate_recall, 1)}</td>
                  <td className="py-2 pr-3 text-right tabular-nums text-muted-foreground">{a.candidates_mean?.toFixed(1) ?? '—'}</td>
                  <td className={cn('py-2 text-right tabular-nums', a.errors ? 'text-destructive' : 'text-muted-foreground')}>{a.errors ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="abl-chart" className="rounded-xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 id="abl-chart" className="font-serif text-lg font-semibold text-foreground">Quality versus retrieval latency</h3>
          <div role="radiogroup" aria-label="Quality measure" className="flex gap-1">
            {QUALITY_AXES.map((q) => (
              <button key={q.key} type="button" role="radio" aria-checked={quality === q.key} onClick={() => setQuality(q.key)}
                className={cn('rounded-md px-2 py-1 text-xs', quality === q.key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground')}>
                {q.label}
              </button>
            ))}
          </div>
        </div>
        <p className="text-xs text-muted-foreground">Up is better quality; left is faster. Each point is one configuration.</p>
        <div className="mt-2 h-72" role="img" aria-label={`${qLabel} against median retrieval latency for each configuration`}>
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart margin={{ top: 16, right: 24, bottom: 24, left: 0 }}>
              <CartesianGrid stroke={GRID} strokeDasharray="3 3" />
              <XAxis type="number" dataKey="x" name="Median latency" tick={AXIS} unit=" ms"
                label={{ value: 'Median retrieval latency (ms)', position: 'insideBottom', offset: -12, ...LABEL }} />
              <YAxis type="number" dataKey="y" name={qLabel} tick={AXIS} width={48} domain={[0, 1]}
                tickFormatter={(v: number) => (quality === 'recall@10' ? `${Math.round(v * 100)}%` : v.toFixed(1))} />
              <ZAxis range={[90, 90]} />
              <Tooltip cursor={false} content={({ payload }) => {
                const p = payload?.[0]?.payload as (typeof points)[number] | undefined
                return p ? <TipBox title={p.label} rows={[[qLabel, quality === 'recall@10' ? pct(p.y, 1) : score(p.y), CONFIG_COLORS[p.system]], ['Median latency', ms(p.x)]]} /> : null
              }} />
              {points.map((p) => (
                <Scatter key={p.system} data={[p]} fill={CONFIG_COLORS[p.system]} stroke="hsl(var(--card))" strokeWidth={2} isAnimationActive={false}>
                  <LabelList dataKey="short" position="top" style={{ ...LABEL, fill: 'hsl(var(--foreground))' }} />
                </Scatter>
              ))}
            </ScatterChart>
          </ResponsiveContainer>
        </div>
        <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Legend">
          {points.map((p) => (
            <li key={p.system} className="flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: CONFIG_COLORS[p.system] }} aria-hidden="true" />
              {p.label}
            </li>
          ))}
        </ul>
        <TableToggle label="the chart">
          <table className="w-full text-xs">
            <thead><tr className="text-left text-muted-foreground"><th className="py-1">Configuration</th><th className="py-1 text-right">{qLabel}</th><th className="py-1 text-right">Median latency</th></tr></thead>
            <tbody>{points.map((p) => <tr key={p.system}><td className="py-1">{p.label}</td><td className="py-1 text-right tabular-nums">{quality === 'recall@10' ? pct(p.y, 1) : score(p.y)}</td><td className="py-1 text-right tabular-nums">{ms(p.x)}</td></tr>)}</tbody>
          </table>
        </TableToggle>
      </section>

      <section aria-labelledby="abl-pairs">
        <h3 id="abl-pairs" className="font-serif text-lg font-semibold text-foreground">Full ChronoLegal against each simpler configuration</h3>
        <p className="mb-2 text-xs text-muted-foreground">Paired by question; positive means full ChronoLegal is higher (for latency, slower).</p>
        <ComparisonTable comparisons={results.comparisons} caption="Paired comparisons of full ChronoLegal against each configuration" />
      </section>

      <CategoryBreakdown results={results} />
      <PerQuestion results={results} />
    </div>
  )
}

const CATEGORY_TEXT: Record<string, string> = {
  keyword_heavy: 'Keyword-heavy', paraphrased: 'Paraphrased / semantic', legal_principle: 'Legal principle', multi_passage: 'Needs several passages',
}

function CategoryBreakdown({ results }: { results: AblationResults }) {
  return (
    <section aria-labelledby="abl-cats">
      <h3 id="abl-cats" className="font-serif text-lg font-semibold text-foreground">Which questions benefit from each stage</h3>
      <p className="mb-2 text-xs text-muted-foreground">nDCG@10 by query category (categories assigned by fixed rules before any run; a question can be in several).</p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">nDCG@10 by query category and configuration</caption>
          <thead>
            <tr className="border-b border-border text-left text-xs text-muted-foreground">
              <th className="py-2 pr-3 font-medium">Category</th>
              <th className="py-2 pr-3 text-right font-medium">Questions</th>
              {results.configs.map((c) => <th key={c} className="py-2 pr-3 text-right font-medium">{results.config_labels[c]?.split(' · ')[0] ?? c}</th>)}
            </tr>
          </thead>
          <tbody>
            {results.by_category.map((row) => {
              const vals = results.configs.map((c) => row.systems[c]?.['ndcg@10'])
              const best = Math.max(...vals.filter((v): v is number => v != null))
              return (
                <tr key={row.category} className="border-b border-border/60">
                  <th scope="row" className="py-2 pr-3 text-left font-normal text-foreground">{CATEGORY_TEXT[row.category] ?? row.category}</th>
                  <td className="py-2 pr-3 text-right tabular-nums text-muted-foreground">{row.questions}</td>
                  {vals.map((v, i) => (
                    <td key={results.configs[i]} className={cn('py-2 pr-3 text-right tabular-nums', v === best && row.questions ? 'font-semibold text-foreground' : 'text-muted-foreground')}>
                      {row.questions ? score(v) : '—'}
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function PerQuestion({ results }: { results: AblationResults }) {
  const [open, setOpen] = useState(false)
  return (
    <section aria-labelledby="abl-pq">
      <div className="flex items-center justify-between">
        <h3 id="abl-pq" className="font-serif text-lg font-semibold text-foreground">Per question</h3>
        <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} className="text-xs text-muted-foreground underline underline-offset-4 hover:text-foreground">
          {open ? 'Hide' : `Show all ${results.per_question.length} questions`}
        </button>
      </div>
      {open && (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-xs">
            <caption className="sr-only">nDCG@10 per question and configuration</caption>
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-1.5 pr-2 font-medium">Question</th>
                <th className="py-1.5 pr-2 font-medium">Categories</th>
                {results.configs.map((c) => <th key={c} className="py-1.5 pr-2 text-right font-medium">{results.config_labels[c]?.split(' · ')[0] ?? c} nDCG</th>)}
              </tr>
            </thead>
            <tbody>
              {results.per_question.map((q) => (
                <tr key={q.question_id} className="border-b border-border/50 align-top">
                  <td className="max-w-md py-1.5 pr-2 text-foreground"><span className="font-mono text-muted-foreground">{q.question_id}</span> {q.question}</td>
                  <td className="py-1.5 pr-2 text-muted-foreground">{q.categories.map((c) => CATEGORY_TEXT[c] ?? c).join(', ')}</td>
                  {results.configs.map((c) => {
                    const s = q.systems[c]
                    return <td key={c} className={cn('py-1.5 pr-2 text-right tabular-nums', s?.error ? 'text-destructive' : 'text-foreground')}>{s?.error ? 'error' : score(s?.['ndcg@10'] as number)}</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
