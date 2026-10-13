import type { ReactNode } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { Skeleton } from '@/components/ui/Skeleton'
import { ErrorState } from '@/components/ui/ErrorState'
import type { QuestionEvidence, SystemSummary } from './api'
import {
  compareMetric, improvementRows, METRICS, metricValue, questionCategories, type MetricKey,
} from './advantageMetrics'
import { AXIS, BM25_COLOR, GRID, HYBRID_COLOR, LABEL, TableToggle, TipBox } from './Charts'
import { formatMs, formatScore, pairOf } from './math'

const def = (key: MetricKey) => METRICS.find((m) => m.key === key)!

function ChartPanel({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <figure className="flex min-w-0 flex-col rounded-xl border border-border p-4">
      <figcaption className="mb-2">
        <span className="block text-sm font-semibold text-foreground">{title}</span>
        <span className="block text-xs text-muted-foreground">{subtitle}</span>
      </figcaption>
      {children}
    </figure>
  )
}

function CannotCompute({ what }: { what: string }) {
  return <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">{what} cannot be computed: the run did not record the values it needs.</p>
}

// ─── A. Retrieval quality ────────────────────────────────────────────────────

export function QualityComparisonChart({ systems }: { systems: SystemSummary[] }) {
  const { baseline, candidate } = pairOf(systems)
  const keys: MetricKey[] = ['recall@5', 'recall@10', 'mrr@10']
  const data = keys.map((k) => ({ metric: def(k).label, bm25: metricValue(baseline, k), hybrid: metricValue(candidate, k) }))
  const missing = data.filter((d) => d.bm25 === null || d.hybrid === null).map((d) => d.metric)
  if (missing.length === data.length) return <CannotCompute what="The retrieval-quality chart" />
  const desc = data.map((d) => `${d.metric}: BM25 ${formatScore(d.bm25)}, ChronoLegal ${formatScore(d.hybrid)}`).join('; ')
  return (
    <>
      <div className="h-64 sm:h-72" role="img" aria-label={`Retrieval quality, 0 to 1, higher is better. ${desc}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 24, right: 8, bottom: 0, left: 0 }} barGap={3} barCategoryGap="24%">
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="metric" tickLine={false} axisLine={false} tick={{ ...AXIS, fontSize: 13 }} />
            <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickLine={false} axisLine={false} tick={AXIS} width={44} />
            <Tooltip cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }} content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null
              const r = payload[0].payload as (typeof data)[number]
              return <TipBox title={String(label)} rows={[['BM25', formatScore(r.bm25), BM25_COLOR], ['ChronoLegal', formatScore(r.hybrid), HYBRID_COLOR]]} />
            }} />
            <Legend verticalAlign="top" height={28} iconType="square" wrapperStyle={{ fontSize: 13 }} />
            <Bar dataKey="bm25" name="BM25" fill={BM25_COLOR} radius={[4, 4, 0, 0]} maxBarSize={60}>
              <LabelList dataKey="bm25" position="top" formatter={(v: number | null) => (v === null ? '' : formatScore(v))} style={{ ...LABEL, fontSize: 12 }} />
            </Bar>
            <Bar dataKey="hybrid" name="ChronoLegal" fill={HYBRID_COLOR} radius={[4, 4, 0, 0]} maxBarSize={60}>
              <LabelList dataKey="hybrid" position="top" formatter={(v: number | null) => (v === null ? '' : formatScore(v))} style={{ ...LABEL, fontSize: 12 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="text-[11px] text-muted-foreground">Full 0–1 scale; higher is better.{missing.length ? ` Not measured: ${missing.join(', ')}.` : ''}</p>
      <TableToggle label="retrieval quality">
        <table className="w-full text-left text-xs"><thead className="text-muted-foreground"><tr><th className="py-1 pr-3 font-medium">Metric</th><th className="py-1 pr-3 font-medium">BM25</th><th className="py-1 font-medium">ChronoLegal</th></tr></thead>
          <tbody>{data.map((d) => <tr key={d.metric} className="border-t border-border"><td className="py-1 pr-3">{d.metric}</td><td className="py-1 pr-3 tabular-nums">{formatScore(d.bm25)}</td><td className="py-1 tabular-nums">{formatScore(d.hybrid)}</td></tr>)}</tbody>
        </table>
      </TableToggle>
    </>
  )
}

// ─── B. Improvement over BM25 ────────────────────────────────────────────────

function niceMax(v: number) {
  const steps = [0.05, 0.1, 0.2, 0.25, 0.5, 1]
  return steps.find((s) => s >= v) ?? 1
}

export function ImprovementChart({ systems }: { systems: SystemSummary[] }) {
  const rows = improvementRows(systems)
  if (!rows.length) return <CannotCompute what="The improvement chart" />
  const m = niceMax(Math.max(...rows.map((r) => Math.abs(r.value)), 0.01))
  const desc = rows.map((r) => `${r.label} ${r.text}`).join('; ')
  return (
    <>
      <div style={{ height: rows.length * 56 + 48 }} role="img" aria-label={`ChronoLegal minus BM25 on each quality metric. ${desc}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ top: 8, right: 72, bottom: 4, left: 8 }}>
            <CartesianGrid horizontal={false} stroke={GRID} />
            <XAxis type="number" domain={[-m, m]} tickLine={false} axisLine={false} tick={AXIS} tickFormatter={(v: number) => `${v > 0 ? '+' : ''}${v}`} />
            <YAxis type="category" dataKey="label" width={80} tickLine={false} axisLine={false} tick={{ ...AXIS, fontSize: 13 }} />
            <ReferenceLine x={0} stroke="hsl(var(--muted-foreground))" />
            <Tooltip cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null
              const r = payload[0].payload as (typeof rows)[number]
              return <TipBox title={r.label} rows={[['ChronoLegal − BM25', r.text]]} />
            }} />
            <Bar dataKey="value" radius={3} maxBarSize={26}>
              {rows.map((r) => <Cell key={r.label} fill={r.positive ? HYBRID_COLOR : BM25_COLOR} />)}
              <LabelList dataKey="text" position="right" style={{ ...LABEL, fontSize: 12, fill: 'hsl(var(--foreground))' }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="text-[11px] text-muted-foreground">
        Difference on each metric’s 0–1 scale (ChronoLegal minus BM25). Recall is labelled in percentage points (pp), MRR as a score difference.
        Gold to the right: ChronoLegal higher; navy to the left: BM25 higher.
      </p>
    </>
  )
}

// ─── C. Per-question outcomes ────────────────────────────────────────────────

export function QuestionOutcomeChart({ questions, loading, error, onRetry, datasetName }: {
  questions?: QuestionEvidence[]; loading?: boolean; error?: boolean; onRetry?: () => void; datasetName?: string | null
}) {
  if (loading) return <Skeleton className="h-56 rounded-lg" />
  if (error) return <ErrorState variant="banner" description="Couldn't load the per-question results." onRetry={onRetry} />
  const c = questionCategories(questions)
  if (!c) return <CannotCompute what="The per-question chart" />
  const data = [
    { label: 'ChronoLegal wins', n: c.chronolegal, color: HYBRID_COLOR },
    { label: 'BM25 wins', n: c.bm25, color: BM25_COLOR },
    { label: 'Ties', n: c.tie, color: 'hsl(var(--muted-foreground))' },
    { label: 'Both missed', n: c.missed, color: 'hsl(var(--border))' },
    ...(c.incomplete ? [{ label: 'Incomplete', n: c.incomplete, color: 'hsl(var(--destructive))' }] : []),
  ]
  const desc = data.map((d) => `${d.label}: ${d.n}`).join(', ')
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-[1fr_auto] sm:items-center">
        <div style={{ height: data.length * 44 + 24 }} role="img" aria-label={`Per-question outcomes of ${c.total} questions: ${desc}.`}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} layout="vertical" margin={{ top: 4, right: 40, bottom: 4, left: 8 }}>
              <XAxis type="number" hide domain={[0, c.total]} allowDecimals={false} />
              <YAxis type="category" dataKey="label" width={118} tickLine={false} axisLine={false} tick={{ ...AXIS, fontSize: 13 }} />
              <Tooltip cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }} content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const r = payload[0].payload as (typeof data)[number]
                return <TipBox title={r.label} rows={[['Questions', `${r.n} of ${c.total}`]]} />
              }} />
              <Bar dataKey="n" radius={3} maxBarSize={24}>
                {data.map((d) => <Cell key={d.label} fill={d.color} />)}
                <LabelList dataKey="n" position="right" style={{ ...LABEL, fontSize: 13, fill: 'hsl(var(--foreground))' }} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
        <dl className="text-xs sm:w-40">
          <dt className="text-muted-foreground">Questions evaluated</dt><dd className="font-serif text-2xl font-semibold tabular-nums text-foreground">{c.total}</dd>
          <dt className="mt-2 text-muted-foreground">Dataset</dt><dd className="break-words text-foreground">{datasetName ?? '—'}</dd>
        </dl>
      </div>
      <p className="text-[11px] text-muted-foreground">
        Each question counts once: the system with the higher Recall@10 wins, then the earlier first relevant passage; “Both missed” means
        neither system had a labelled relevant passage in its top 10.
      </p>
    </>
  )
}

// ─── D. Latency trade-off ────────────────────────────────────────────────────

export function LatencyTradeoffChart({ systems }: { systems: SystemSummary[] }) {
  const { baseline, candidate } = pairOf(systems)
  const data = [
    { stat: 'Median', bm25: metricValue(baseline, 'latency_ms_median'), hybrid: metricValue(candidate, 'latency_ms_median') },
    { stat: 'p95', bm25: metricValue(baseline, 'latency_ms_p95'), hybrid: metricValue(candidate, 'latency_ms_p95') },
  ]
  if (data.every((d) => d.bm25 === null || d.hybrid === null)) return <CannotCompute what="The latency chart" />
  const median = compareMetric(def('latency_ms_median'), systems)
  const ratio = median.bm25 && median.chronolegal ? median.chronolegal / median.bm25 : null
  const note = ratio === null ? null : ratio > 1
    ? `BM25 is ${ratio.toFixed(1)}× faster at the median.`
    : ratio < 1 ? `ChronoLegal is ${(1 / ratio).toFixed(1)}× faster at the median.` : 'Both have the same median.'
  const desc = data.map((d) => `${d.stat}: BM25 ${formatMs(d.bm25)}, ChronoLegal ${formatMs(d.hybrid)}`).join('; ')
  return (
    <>
      <div className="h-64 sm:h-72" role="img" aria-label={`Retrieval time per question, linear scale, lower is better. ${desc}. ${note ?? ''}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 24, right: 8, bottom: 0, left: 0 }} barGap={3} barCategoryGap="30%">
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="stat" tickLine={false} axisLine={false} tick={{ ...AXIS, fontSize: 13 }} />
            <YAxis domain={[0, 'auto']} tickLine={false} axisLine={false} tick={AXIS} width={56} tickFormatter={(v: number) => formatMs(v)} />
            <Tooltip cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }} content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null
              const r = payload[0].payload as (typeof data)[number]
              return <TipBox title={`${label} retrieval time`} rows={[['BM25', formatMs(r.bm25), BM25_COLOR], ['ChronoLegal', formatMs(r.hybrid), HYBRID_COLOR]]} />
            }} />
            <Legend verticalAlign="top" height={28} iconType="square" wrapperStyle={{ fontSize: 13 }} />
            <Bar dataKey="bm25" name="BM25" fill={BM25_COLOR} radius={[4, 4, 0, 0]} maxBarSize={60}>
              <LabelList dataKey="bm25" position="top" formatter={(v: number | null) => (v === null ? '' : formatMs(v))} style={{ ...LABEL, fontSize: 12 }} />
            </Bar>
            <Bar dataKey="hybrid" name="ChronoLegal" fill={HYBRID_COLOR} radius={[4, 4, 0, 0]} maxBarSize={60}>
              <LabelList dataKey="hybrid" position="top" formatter={(v: number | null) => (v === null ? '' : formatMs(v))} style={{ ...LABEL, fontSize: 12 }} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="text-[11px] text-muted-foreground">
        Lower is better. Linear scale from 0, so the difference is shown at its true size. Retrieval only — answer generation is not
        included. {note}
      </p>
    </>
  )
}

/** The four charts for the selected run, below the results. */
export function GraphicalAnalysis({ systems, questions, questionsLoading, questionsError, onRetryQuestions, datasetName }: {
  systems: SystemSummary[]; questions?: QuestionEvidence[]; questionsLoading?: boolean; questionsError?: boolean
  onRetryQuestions?: () => void; datasetName?: string | null
}) {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <ChartPanel title="A. Retrieval quality" subtitle="Recall@5, Recall@10 and MRR@10 for both systems (higher is better)">
        <QualityComparisonChart systems={systems} />
      </ChartPanel>
      <ChartPanel title="B. ChronoLegal’s difference from BM25" subtitle="Per quality metric; right of zero means ChronoLegal is higher">
        <ImprovementChart systems={systems} />
      </ChartPanel>
      <ChartPanel title="C. Question by question" subtitle="Which system did better on each question">
        <QuestionOutcomeChart questions={questions} loading={questionsLoading} error={questionsError} onRetry={onRetryQuestions} datasetName={datasetName} />
      </ChartPanel>
      <ChartPanel title="D. Speed trade-off" subtitle="Median and p95 retrieval time per question (lower is better)">
        <LatencyTradeoffChart systems={systems} />
      </ChartPanel>
    </div>
  )
}
