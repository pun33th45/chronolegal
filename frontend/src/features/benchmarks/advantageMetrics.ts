// One definition of every compared metric — which direction is better, its
// unit, and a one-sentence explanation — and pure calculations over a run's
// measured values. Nothing here knows any benchmark number: every value comes
// from the selected run's summary or per-question results.

import type { QuestionEvidence, SystemSummary } from './api'
import { pairOf } from './math'
import { outcome } from './QuestionEvidence'

export type Direction = 'higher' | 'lower'
/** share: 0–1 fraction (differences in percentage points); score: 0–1 score
 * (differences as score points); ms: milliseconds. */
export type MetricKind = 'share' | 'score' | 'ms'
export type MetricKey = 'recall@5' | 'recall@10' | 'mrr@10' | 'latency_ms_median' | 'latency_ms_p95'

export interface MetricDef {
  key: MetricKey
  label: string
  direction: Direction
  kind: MetricKind
  /** One short sentence a non-specialist can follow. */
  explain: string
  /** Completes "ChronoLegal …" / "BM25 …" when that system is better. */
  claim: string
}

export const METRICS: readonly MetricDef[] = [
  { key: 'recall@5', label: 'Recall@5', direction: 'higher', kind: 'share',
    explain: 'Share of the labelled relevant passages that appear in the first 5 results.',
    claim: 'retrieved a larger share of labelled relevant passages in the top 5' },
  { key: 'recall@10', label: 'Recall@10', direction: 'higher', kind: 'share',
    explain: 'Share of the labelled relevant passages that appear in the first 10 results.',
    claim: 'retrieved a larger share of labelled relevant passages in the top 10' },
  { key: 'mrr@10', label: 'MRR@10', direction: 'higher', kind: 'score',
    explain: 'How early the first relevant passage appears: 1 means always first, 0.5 means second on average.',
    claim: 'ranked relevant passages earlier, as measured by MRR@10' },
  { key: 'latency_ms_median', label: 'Median retrieval time', direction: 'lower', kind: 'ms',
    explain: 'Typical time to find and rank passages for one question (retrieval only, no answer generation).',
    claim: 'retrieved faster for a typical question (median)' },
  { key: 'latency_ms_p95', label: 'p95 retrieval time', direction: 'lower', kind: 'ms',
    explain: '95% of questions finished retrieval within this time.',
    claim: 'retrieved faster for the slowest 5% of questions (p95)' },
] as const

export const QUALITY_KEYS: MetricKey[] = METRICS.filter((m) => m.direction === 'higher').map((m) => m.key)

/** A measured value, or null when it is missing or not a finite number —
 * never 0 as a stand-in. */
export function metricValue(s: SystemSummary | undefined, key: MetricKey): number | null {
  const v = s?.[key]
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

export type MetricStatus = 'chronolegal' | 'bm25' | 'tie' | 'missing'

export interface MetricComparison {
  def: MetricDef
  bm25: number | null
  chronolegal: number | null
  status: MetricStatus
  /** ChronoLegal minus BM25 in the metric's natural unit: percentage points for
   * shares, score points for scores, milliseconds for latency. */
  difference: number | null
  /** ChronoLegal minus BM25 on the raw scale (0–1 for shares and scores). */
  rawDifference: number | null
  /** Improvement relative to BM25, in %, in the better direction (positive =
   * ChronoLegal better). null when BM25's value is 0 or missing. */
  relativeImprovementPct: number | null
}

const round = (v: number, places: number) => Math.round(v * 10 ** places) / 10 ** places

export function compareMetric(def: MetricDef, systems: SystemSummary[]): MetricComparison {
  const { baseline, candidate } = pairOf(systems)
  const b = metricValue(baseline, def.key)
  const c = metricValue(candidate, def.key)
  if (b === null || c === null) {
    return { def, bm25: b, chronolegal: c, status: 'missing', difference: null, rawDifference: null, relativeImprovementPct: null }
  }
  const chronoBetter = def.direction === 'higher' ? c > b : c < b
  const bm25Better = def.direction === 'higher' ? b > c : b < c
  const raw = c - b
  const difference = def.kind === 'share' ? round(raw * 100, 1) : def.kind === 'score' ? round(raw, 3) : round(raw, 1)
  const gain = def.direction === 'higher' ? c - b : b - c
  return {
    def, bm25: b, chronolegal: c,
    status: chronoBetter ? 'chronolegal' : bm25Better ? 'bm25' : 'tie',
    difference, rawDifference: raw,
    relativeImprovementPct: b > 0 ? round((gain / b) * 100, 1) : null,
  }
}

export function compareAll(systems: SystemSummary[]): MetricComparison[] {
  return METRICS.map((m) => compareMetric(m, systems))
}

/** Only metrics where ChronoLegal is strictly better (ties and losses excluded). */
export function advantages(systems: SystemSummary[]): MetricComparison[] {
  return compareAll(systems).filter((c) => c.status === 'chronolegal')
}

/** "+15.4 pp", "+0.193", "−384 ms" — the difference in the metric's own unit. */
export function formatDifference(c: Pick<MetricComparison, 'def' | 'difference'>): string {
  if (c.difference === null) return 'not measured'
  const sign = c.difference > 0 ? '+' : c.difference < 0 ? '−' : '±'
  const abs = Math.abs(c.difference)
  if (c.def.kind === 'share') return `${sign}${abs.toFixed(1)} pp`
  if (c.def.kind === 'score') return `${sign}${abs.toFixed(3)}`
  return `${sign}${abs >= 1000 ? `${(abs / 1000).toFixed(2)} s` : `${Math.round(abs)} ms`}`
}

export function formatValue(def: MetricDef, v: number | null): string {
  if (v === null) return 'not measured'
  if (def.kind === 'share') return `${(v * 100).toFixed(1)}%`
  if (def.kind === 'score') return v.toFixed(3)
  return v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${v < 10 ? v.toFixed(1) : Math.round(v)} ms`
}

/** Rows for the improvement chart: every higher-is-better metric with both
 * values measured, plotted as the raw difference on its 0–1 scale (positive
 * or negative — losses are shown too). */
export function improvementRows(systems: SystemSummary[]): { label: string; value: number; text: string; positive: boolean }[] {
  return compareAll(systems)
    .filter((c) => c.def.direction === 'higher' && c.rawDifference !== null)
    .map((c) => ({ label: c.def.label, value: c.rawDifference as number, text: formatDifference(c), positive: (c.rawDifference as number) > 0 }))
}

export interface QuestionCategories {
  chronolegal: number
  bm25: number
  tie: number
  missed: number
  /** Questions missing a result for one system — never folded into another category. */
  incomplete: number
  total: number
}

/** Mutually exclusive per-question categories (the question table's rule:
 * Recall@10, then reciprocal rank); they always sum to the question count. */
export function questionCategories(questions: QuestionEvidence[] | undefined): QuestionCategories | null {
  if (!questions?.length) return null
  const c: QuestionCategories = { chronolegal: 0, bm25: 0, tie: 0, missed: 0, incomplete: 0, total: questions.length }
  for (const q of questions) {
    const o = outcome(q)
    if (o === 'hybrid') c.chronolegal++
    else if (o === 'bm25') c.bm25++
    else if (o === 'missed') c.missed++
    else if (o === 'incomplete') c.incomplete++
    else c.tie++
  }
  return c
}

/** Plain statements supported by the run's measurements, in metric order;
 * ties and missing metrics are reported as such, never as advantages. */
export function meaningStatements(systems: SystemSummary[]): { text: string; who: MetricStatus }[] {
  const out: { text: string; who: MetricStatus }[] = []
  const all = compareAll(systems)
  // BM25 faster on latency: one sentence covering every latency statistic it wins.
  const fasterBm25 = all.filter((c) => c.def.direction === 'lower' && c.status === 'bm25')
  for (const c of all) {
    if (c.status === 'chronolegal') {
      out.push({ who: 'chronolegal', text: `ChronoLegal ${c.def.claim} (${formatValue(c.def, c.chronolegal)} vs ${formatValue(c.def, c.bm25)}).` })
    } else if (c.status === 'bm25') {
      if (c.def.direction === 'lower') {
        if (c !== fasterBm25[0]) continue
        const parts = fasterBm25.map((x) => `${x.def.label.toLowerCase()} ${formatValue(x.def, x.bm25)} vs ${formatValue(x.def, x.chronolegal)}`)
        out.push({ who: 'bm25', text: `BM25 remains faster for retrieval on this machine (${parts.join('; ')} for ChronoLegal).` })
      } else {
        out.push({ who: 'bm25', text: `BM25 ${c.def.claim} (${formatValue(c.def, c.bm25)} vs ${formatValue(c.def, c.chronolegal)}).` })
      }
    } else if (c.status === 'tie') {
      out.push({ who: 'tie', text: `Both systems measured the same ${c.def.label} (${formatValue(c.def, c.bm25)}).` })
    }
  }
  return out
}

export function missingMetrics(systems: SystemSummary[]): MetricDef[] {
  return compareAll(systems).filter((c) => c.status === 'missing').map((c) => c.def)
}
