import { useId, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { QuestionEvidence, SystemSummary } from './api'
import { differencePp, formatMs, formatPp, formatScore, pairOf } from './math'

// ChronoLegal navy (BM25) and gold (ChronoLegal), stepped to pass the dataviz
// palette checks on the light surface (lightness band, chroma, CVD ΔE 26.7,
// normal-vision ΔE 29.8, ≥3:1 contrast). Identity, never status.
export const BM25_COLOR = '#3a5ba0'
export const HYBRID_COLOR = '#b8892a'
export const AXIS = { fontSize: 12, fill: 'hsl(var(--muted-foreground))' }
export const GRID = 'hsl(var(--border))'
export const LABEL = { fontSize: 11, fill: 'hsl(var(--muted-foreground))' }

export function TableToggle({ children, label }: { children: React.ReactNode; label: string }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <div className="mt-2">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((v) => !v)}
        className="text-xs font-medium text-muted-foreground underline decoration-dotted underline-offset-4 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm"
      >
        {open ? 'Hide table' : `Show ${label} as a table`}
      </button>
      {open && (
        <div id={id} className="mt-2 overflow-x-auto">
          {children}
        </div>
      )}
    </div>
  )
}

export function TipBox({ title, rows }: { title: string; rows: [string, string, string?][] }) {
  return (
    <div className="rounded-lg border border-border bg-card px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-semibold text-foreground">{title}</p>
      {rows.map(([k, v, color]) => (
        <p key={k} className="flex items-center gap-2 text-muted-foreground">
          {color && <span className="inline-block h-2 w-2 rounded-sm" style={{ background: color }} aria-hidden="true" />}
          <span>{k}</span>
          <span className="ml-auto font-medium tabular-nums text-foreground">{v}</span>
        </p>
      ))}
    </div>
  )
}

type QualityKey = 'recall@5' | 'recall@10' | 'mrr@10'
const RECALL_KEYS: { key: QualityKey; label: string }[] = [
  { key: 'recall@5', label: 'Recall@5' },
  { key: 'recall@10', label: 'Recall@10' },
]
const MRR_KEYS: { key: QualityKey; label: string }[] = [{ key: 'mrr@10', label: 'MRR@10' }]

/** Recall@5 and Recall@10 for each system (only measured values). */
export function RecallChart({ systems }: { systems: SystemSummary[] }) {
  return <QualityChart systems={systems} metrics={RECALL_KEYS} label="recall" />
}

/** MRR@10 for each system (only measured values). */
export function MrrChart({ systems }: { systems: SystemSummary[] }) {
  return <QualityChart systems={systems} metrics={MRR_KEYS} label="MRR" />
}

function QualityChart({ systems, metrics, label: what }: { systems: SystemSummary[]; metrics: { key: QualityKey; label: string }[]; label: string }) {
  const { baseline, candidate } = pairOf(systems)
  const data = metrics.map(({ key, label }) => ({
    metric: label,
    bm25: baseline?.[key] ?? null,
    hybrid: candidate?.[key] ?? null,
  }))
  const desc = data
    .map((d) => `${d.metric}: BM25 ${formatScore(d.bm25)}, ChronoLegal ${formatScore(d.hybrid)}`)
    .join('; ')
  return (
    <figure>
      <div className="h-60 sm:h-64" role="img" aria-label={`${what} by system (0 to 1, higher is better). ${desc}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 22, right: 8, bottom: 0, left: -12 }} barGap={2} barCategoryGap="22%">
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="metric" tickLine={false} axisLine={false} tick={AXIS} />
            <YAxis domain={[0, 1]} ticks={[0, 0.25, 0.5, 0.75, 1]} tickLine={false} axisLine={false} tick={AXIS} width={40} />
            <Tooltip
              cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }}
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null
                const row = payload[0].payload as (typeof data)[number]
                const rows: [string, string, string?][] = []
                if (row.bm25 !== null) rows.push(['BM25', formatScore(row.bm25), BM25_COLOR])
                if (row.hybrid !== null) rows.push(['ChronoLegal', formatScore(row.hybrid), HYBRID_COLOR])
                if (row.bm25 !== null && row.hybrid !== null) rows.push(['Difference', formatPp(differencePp(row.bm25, row.hybrid))])
                return <TipBox title={String(label)} rows={rows} />
              }}
            />
            <Legend verticalAlign="top" height={28} iconType="square" wrapperStyle={{ fontSize: 12 }} />
            {baseline && (
              <Bar dataKey="bm25" name="BM25" fill={BM25_COLOR} radius={[4, 4, 0, 0]} maxBarSize={56}>
                <LabelList dataKey="bm25" position="top" formatter={(v: number) => formatScore(v)} style={LABEL} />
              </Bar>
            )}
            {candidate && (
              <Bar dataKey="hybrid" name="ChronoLegal" fill={HYBRID_COLOR} radius={[4, 4, 0, 0]} maxBarSize={56}>
                <LabelList dataKey="hybrid" position="top" formatter={(v: number) => formatScore(v)} style={LABEL} />
              </Bar>
            )}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <TableToggle label={what}>
        <table className="w-full text-left text-xs">
          <thead className="text-muted-foreground">
            <tr><th className="py-1 pr-3 font-medium">Metric</th><th className="py-1 pr-3 font-medium">BM25</th><th className="py-1 pr-3 font-medium">ChronoLegal</th><th className="py-1 font-medium">Difference</th></tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.metric} className="border-t border-border">
                <td className="py-1 pr-3">{d.metric}</td>
                <td className="py-1 pr-3 tabular-nums">{formatScore(d.bm25)}</td>
                <td className="py-1 pr-3 tabular-nums">{formatScore(d.hybrid)}</td>
                <td className="py-1 tabular-nums">{d.bm25 !== null && d.hybrid !== null ? formatPp(differencePp(d.bm25, d.hybrid)) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableToggle>
    </figure>
  )
}

/** Median and p95 latency per system, on a log scale (values span ms to s). */
export function LatencyChart({ systems }: { systems: SystemSummary[] }) {
  const { baseline, candidate } = pairOf(systems)
  const data = [
    { stat: 'Median', bm25: baseline?.latency_ms_median ?? null, hybrid: candidate?.latency_ms_median ?? null },
    { stat: 'p95', bm25: baseline?.latency_ms_p95 ?? null, hybrid: candidate?.latency_ms_p95 ?? null },
  ]
  const values = data.flatMap((d) => [d.bm25, d.hybrid]).filter((v): v is number => typeof v === 'number' && v > 0)
  const min = values.length ? Math.max(0.1, Math.min(...values) / 2) : 1
  const max = values.length ? Math.max(...values) * 3 : 10
  const desc = data.map((d) => `${d.stat}: BM25 ${formatMs(d.bm25)}, ChronoLegal ${formatMs(d.hybrid)}`).join('; ')
  return (
    <figure>
      <div className="h-56 sm:h-64" role="img" aria-label={`Latency per question, logarithmic scale. ${desc}`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 22, right: 8, bottom: 0, left: -4 }} barGap={2} barCategoryGap="30%">
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="stat" tickLine={false} axisLine={false} tick={AXIS} />
            <YAxis scale="log" domain={[min, max]} allowDataOverflow tickLine={false} axisLine={false} tick={AXIS} width={52}
              tickFormatter={(v: number) => formatMs(v)} />
            <Tooltip
              cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }}
              content={({ active, payload, label }) => {
                if (!active || !payload?.length) return null
                const row = payload[0].payload as (typeof data)[number]
                const rows: [string, string, string?][] = []
                if (row.bm25 !== null) rows.push(['BM25', formatMs(row.bm25), BM25_COLOR])
                if (row.hybrid !== null) rows.push(['ChronoLegal', formatMs(row.hybrid), HYBRID_COLOR])
                return <TipBox title={`${label} latency`} rows={rows} />
              }}
            />
            <Legend verticalAlign="top" height={28} iconType="square" wrapperStyle={{ fontSize: 12 }} />
            {baseline && (
              <Bar dataKey="bm25" name="BM25" fill={BM25_COLOR} radius={[4, 4, 0, 0]} maxBarSize={56}>
                <LabelList dataKey="bm25" position="top" formatter={(v: number) => formatMs(v)} style={LABEL} />
              </Bar>
            )}
            {candidate && (
              <Bar dataKey="hybrid" name="ChronoLegal" fill={HYBRID_COLOR} radius={[4, 4, 0, 0]} maxBarSize={56}>
                <LabelList dataKey="hybrid" position="top" formatter={(v: number) => formatMs(v)} style={LABEL} />
              </Bar>
            )}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="text-[11px] text-muted-foreground">Lower is better. Logarithmic scale — each gridline step is a multiple, so small and large latencies stay visible.</p>
      <TableToggle label="latency">
        <table className="w-full text-left text-xs">
          <thead className="text-muted-foreground">
            <tr><th className="py-1 pr-3 font-medium">Statistic</th><th className="py-1 pr-3 font-medium">BM25</th><th className="py-1 font-medium">ChronoLegal</th></tr>
          </thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.stat} className="border-t border-border">
                <td className="py-1 pr-3">{d.stat}</td>
                <td className="py-1 pr-3 tabular-nums">{formatMs(d.bm25)}</td>
                <td className="py-1 tabular-nums">{formatMs(d.hybrid)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableToggle>
    </figure>
  )
}

/** Per question: Recall@10 of ChronoLegal minus BM25 (right = ChronoLegal better). */
export function QuestionDeltaChart({ questions }: { questions: QuestionEvidence[] }) {
  const rows = questions
    .map((q) => {
      const b = q.systems.find((s) => s.system.startsWith('bm25'))?.metrics['recall@10']
      const h = q.systems.find((s) => s.system.startsWith('hybrid'))?.metrics['recall@10']
      return b === undefined || h === undefined ? null : { id: q.question_id, question: q.question, bm25: b, hybrid: h, delta: differencePp(b, h) }
    })
    .filter((r): r is NonNullable<typeof r> => r !== null)
    .sort((a, b) => b.delta - a.delta)
  if (rows.length === 0) return null
  const up = rows.filter((r) => r.delta > 0).length
  const down = rows.filter((r) => r.delta < 0).length
  return (
    <figure>
      <div style={{ height: Math.max(200, rows.length * 18 + 40) }} role="img"
        aria-label={`Per-question Recall@10 difference, ChronoLegal minus BM25: ChronoLegal better on ${up}, BM25 better on ${down}, tied on ${rows.length - up - down} of ${rows.length} questions.`}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 4 }}>
            <CartesianGrid horizontal={false} stroke={GRID} />
            <XAxis type="number" domain={[-100, 100]} ticks={[-100, -50, 0, 50, 100]} tickLine={false} axisLine={false} tick={AXIS}
              tickFormatter={(v: number) => `${v > 0 ? '+' : ''}${v}`} />
            <YAxis type="category" dataKey="id" width={44} tickLine={false} axisLine={false} tick={{ ...AXIS, fontSize: 11 }} interval={0} />
            <ReferenceLine x={0} stroke="hsl(var(--muted-foreground))" />
            <Tooltip
              cursor={{ fill: 'hsl(var(--muted))', opacity: 0.5 }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const r = payload[0].payload as (typeof rows)[number]
                return <TipBox title={`${r.id}: ${r.question}`} rows={[
                  ['BM25 Recall@10', formatScore(r.bm25), BM25_COLOR],
                  ['ChronoLegal Recall@10', formatScore(r.hybrid), HYBRID_COLOR],
                  ['Difference', formatPp(r.delta)],
                ]} />
              }}
            />
            <Bar dataKey="delta" radius={2} maxBarSize={12}>
              {rows.map((r) => <Cell key={r.id} fill={r.delta >= 0 ? HYBRID_COLOR : BM25_COLOR} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="mt-1 text-[11px] text-muted-foreground">
        Recall@10 difference in percentage points per question. Gold bars (right): ChronoLegal found more of the labelled
        relevant passages; navy bars (left): BM25 did. ChronoLegal better on {up}, BM25 better on {down}, tied on {rows.length - up - down}.
      </figcaption>
    </figure>
  )
}
