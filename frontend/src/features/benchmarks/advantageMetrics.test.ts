import { describe, expect, it } from 'vitest'
import type { QuestionEvidence, SystemSummary } from './api'
import {
  advantages, compareAll, compareMetric, formatDifference, improvementRows, meaningStatements, METRICS, metricValue,
  missingMetrics, questionCategories,
} from './advantageMetrics'

type Vals = { r5?: number | null; r10?: number | null; mrr?: number | null; med?: number | null; p95?: number | null }
const sys = (system: string, v: Vals): SystemSummary => ({
  system, questions: 30, 'recall@5': v.r5 ?? null, 'recall@10': v.r10 ?? null, 'mrr@10': v.mrr ?? null,
  'questions_with_hit@10': null, candidate_recall: null, candidates_mean: null, latency_ms_mean: null,
  latency_ms_median: v.med ?? null, latency_ms_p95: v.p95 ?? null, latency_ms_max: null,
})
// The reference values from the brief — used only as test input.
const REFERENCE = [
  sys('bm25', { r5: 0.475, r10: 0.546, mrr: 0.618, med: 72, p95: 92 }),
  sys('hybrid', { r5: 0.629, r10: 0.679, mrr: 0.811, med: 456, p95: 759 }),
]
const byKey = (systems: SystemSummary[]) => Object.fromEntries(compareAll(systems).map((c) => [c.def.key, c]))

describe('metric direction registry', () => {
  it('defines one direction per metric: quality higher, latency lower', () => {
    expect(Object.fromEntries(METRICS.map((m) => [m.key, m.direction]))).toEqual({
      'recall@5': 'higher', 'recall@10': 'higher', 'mrr@10': 'higher', latency_ms_median: 'lower', latency_ms_p95: 'lower',
    })
  })
})

describe('reference run', () => {
  const c = byKey(REFERENCE)
  it('percentage points for recall, score points for MRR', () => {
    expect(c['recall@5'].difference).toBe(15.4)
    expect(c['recall@10'].difference).toBe(13.3)
    expect(c['mrr@10'].difference).toBe(0.193)
    expect(formatDifference(c['recall@5'])).toBe('+15.4 pp')
    expect(formatDifference(c['recall@10'])).toBe('+13.3 pp')
    expect(formatDifference(c['mrr@10'])).toBe('+0.193')
  })
  it('relative improvement is against BM25, not the percentage-point gap', () => {
    expect(c['recall@5'].relativeImprovementPct).toBe(32.4) // 0.154 / 0.475
    expect(c['recall@10'].relativeImprovementPct).toBe(24.4) // 0.133 / 0.546
    expect(c['mrr@10'].relativeImprovementPct).toBe(31.2) // 0.193 / 0.618
  })
  it('advantages are the three quality metrics; latency is not an advantage because BM25 is faster', () => {
    expect(advantages(REFERENCE).map((x) => x.def.key)).toEqual(['recall@5', 'recall@10', 'mrr@10'])
    expect(c.latency_ms_median.status).toBe('bm25')
    expect(c.latency_ms_p95.status).toBe('bm25')
  })
  it('statements: three ChronoLegal claims and one combined BM25-is-faster statement', () => {
    const s = meaningStatements(REFERENCE)
    expect(s.filter((x) => x.who === 'chronolegal').map((x) => x.text)).toEqual([
      'ChronoLegal retrieved a larger share of labelled relevant passages in the top 5 (62.9% vs 47.5%).',
      'ChronoLegal retrieved a larger share of labelled relevant passages in the top 10 (67.9% vs 54.6%).',
      'ChronoLegal ranked relevant passages earlier, as measured by MRR@10 (0.811 vs 0.618).',
    ])
    const bm = s.filter((x) => x.who === 'bm25')
    expect(bm).toHaveLength(1)
    expect(bm[0].text).toBe('BM25 remains faster for retrieval on this machine (median retrieval time 72 ms vs 456 ms; p95 retrieval time 92 ms vs 759 ms for ChronoLegal).')
  })
})

describe('wins, losses and ties are data-driven', () => {
  it('BM25 better on a quality metric is never an advantage', () => {
    const s = [sys('bm25', { r5: 0.6, r10: 0.5, mrr: 0.5 }), sys('hybrid', { r5: 0.4, r10: 0.7, mrr: 0.5 })]
    expect(compareMetric(METRICS[0], s).status).toBe('bm25')
    expect(advantages(s).map((x) => x.def.key)).toEqual(['recall@10'])
    expect(meaningStatements(s).find((x) => x.who === 'bm25')?.text).toMatch(/^BM25 retrieved a larger share .* top 5/)
  })
  it('a tie is not an advantage and is reported as a tie', () => {
    const s = [sys('bm25', { mrr: 0.5 }), sys('hybrid', { mrr: 0.5 })]
    expect(compareMetric(METRICS[2], s).status).toBe('tie')
    expect(advantages(s)).toEqual([])
    expect(meaningStatements(s).map((x) => x.who)).toEqual(['tie'])
  })
  it('swapping the systems swaps every conclusion (nothing is hardcoded)', () => {
    const swapped = [sys('bm25', { r5: 0.629, r10: 0.679, mrr: 0.811, med: 456, p95: 759 }), sys('hybrid', { r5: 0.475, r10: 0.546, mrr: 0.618, med: 72, p95: 92 })]
    expect(advantages(swapped).map((x) => x.def.key)).toEqual(['latency_ms_median', 'latency_ms_p95'])
    expect(meaningStatements(swapped).filter((x) => x.who === 'chronolegal')).toHaveLength(2)
  })
  it('ChronoLegal faster on latency counts, with time saved relative to BM25', () => {
    const s = [sys('bm25', { med: 200 }), sys('hybrid', { med: 150 })]
    const c = compareMetric(METRICS[3], s)
    expect(c.status).toBe('chronolegal')
    expect(c.relativeImprovementPct).toBe(25)
    expect(formatDifference(c)).toBe('−50 ms')
  })
  it('a zero baseline gives no relative improvement', () => {
    const c = compareMetric(METRICS[0], [sys('bm25', { r5: 0 }), sys('hybrid', { r5: 0.4 })])
    expect(c.status).toBe('chronolegal')
    expect(c.relativeImprovementPct).toBeNull()
  })
})

describe('missing or invalid values', () => {
  it('null, NaN and Infinity are missing, never 0', () => {
    expect(metricValue(sys('x', { r5: null }), 'recall@5')).toBeNull()
    expect(metricValue({ ...sys('x', {}), 'recall@5': Number.NaN }, 'recall@5')).toBeNull()
    expect(metricValue({ ...sys('x', {}), 'recall@5': Number.POSITIVE_INFINITY }, 'recall@5')).toBeNull()
    expect(metricValue(undefined, 'recall@5')).toBeNull()
  })
  it('a metric missing for either system is not compared or claimed', () => {
    const s = [sys('bm25', { r5: 0.4, r10: null }), sys('hybrid', { r5: 0.5, r10: 0.9 })]
    expect(compareMetric(METRICS[1], s)).toMatchObject({ status: 'missing', difference: null, relativeImprovementPct: null })
    expect(advantages(s).map((x) => x.def.key)).toEqual(['recall@5'])
    expect(missingMetrics(s).map((m) => m.key)).toContain('recall@10')
    expect(meaningStatements(s).some((x) => x.text.includes('top 10'))).toBe(false)
  })
  it('the improvement chart only plots measured quality metrics, losses included', () => {
    const s = [sys('bm25', { r5: 0.5, r10: 0.6, mrr: null }), sys('hybrid', { r5: 0.4, r10: 0.7, mrr: 0.8 })]
    const rows = improvementRows(s)
    expect(rows.map((r) => [r.label, r.text, r.positive])).toEqual([['Recall@5', '−10.0 pp', false], ['Recall@10', '+10.0 pp', true]])
    expect(rows[0].value).toBeCloseTo(-0.1)
  })
})

describe('per-question categories', () => {
  const q = (b10?: number, brr?: number, h10?: number, hrr?: number) => ({
    systems: [
      ...(b10 === undefined ? [] : [{ system: 'bm25', metrics: { 'recall@10': b10, 'rr@10': brr } }]),
      ...(h10 === undefined ? [] : [{ system: 'hybrid', metrics: { 'recall@10': h10, 'rr@10': hrr } }]),
    ],
  }) as unknown as QuestionEvidence
  it('are mutually exclusive and sum to the number of questions', () => {
    const qs = [q(0.5, 1, 1, 1), q(1, 1, 0.5, 1), q(1, 1, 1, 1), q(0, 0, 0, 0), q(0.5, 0.5, 0.5, 1), q(1, 1)]
    const c = questionCategories(qs)!
    expect(c).toEqual({ chronolegal: 2, bm25: 1, tie: 1, missed: 1, incomplete: 1, total: 6 })
    expect(c.chronolegal + c.bm25 + c.tie + c.missed + c.incomplete).toBe(c.total)
  })
  it('no questions → nothing to chart', () => {
    expect(questionCategories([])).toBeNull()
    expect(questionCategories(undefined)).toBeNull()
  })
})
