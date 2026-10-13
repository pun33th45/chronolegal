import { describe, expect, it } from 'vitest'
import type { Comparison, QuestionEvidence, SystemSummary } from './api'
import { plainConclusion, questionTally } from './conclusion'

const sys = (system: string, r5: number, r10: number, mrr: number, med: number, questions = 30): SystemSummary => ({
  system, questions, 'recall@5': r5, 'recall@10': r10, 'mrr@10': mrr, 'questions_with_hit@10': null,
  candidate_recall: null, candidates_mean: null, latency_ms_mean: med, latency_ms_median: med, latency_ms_p95: med, latency_ms_max: med,
})
const cmp = (metric: Comparison['metric'], b: number, c: number): Comparison => ({
  metric, baseline: 'bm25', candidate: 'hybrid', baseline_value: b, candidate_value: c,
  difference_pp: (c - b) * 100, relative_change_pct: null, better: c > b ? 'hybrid' : c < b ? 'bm25' : 'tie',
})
const summary = (b: [number, number, number], c: [number, number, number], q = 30) => ({
  systems: [sys('bm25', ...b, 15, q), sys('hybrid', ...c, 365, q)],
  comparisons: [cmp('Recall@5', b[0], c[0]), cmp('Recall@10', b[1], c[1]), cmp('MRR@10', b[2], c[2])],
})
const question = (b: number, h: number, brr = b, hrr = h) => ({
  systems: [{ system: 'bm25', metrics: { 'recall@10': b, 'rr@10': brr } }, { system: 'hybrid', metrics: { 'recall@10': h, 'rr@10': hrr } }],
}) as unknown as QuestionEvidence

describe('plainConclusion', () => {
  it('calls ChronoLegal better only when it is higher on some metric and lower on none', () => {
    const c = plainConclusion(summary([0.474, 0.569, 0.7], [0.604, 0.654, 0.811]))!
    expect(c.kind).toBe('chronolegal')
    expect(c.chronolegalBetter[1]).toBe('ChronoLegal found more of the relevant passages in its top 10 (65% vs 57%).')
    expect(c.bm25Better).toEqual([])
    expect(c.tradeoffs[0]).toMatch(/^ChronoLegal is slower: median 365/)
  })

  it('reports BM25 as better when it is', () => {
    const c = plainConclusion(summary([0.474, 0.569, 0.7], [0.427, 0.445, 0.675]))!
    expect(c.kind).toBe('bm25')
    expect(c.headline).toBe('BM25 retrieved relevant passages better than ChronoLegal on this dataset.')
    expect(c.chronolegalBetter).toEqual([])
  })

  it('reports a split as mixed, never as a win', () => {
    const c = plainConclusion(summary([0.474, 0.569, 0.8], [0.6, 0.65, 0.7]))!
    expect(c.kind).toBe('mixed')
    expect(c.bm25Better[0]).toMatch(/BM25 placed the first relevant passage higher/)
  })

  it('says neither when all metrics are equal', () => {
    expect(plainConclusion(summary([0.5, 0.6, 0.7], [0.5, 0.6, 0.7]))!.kind).toBe('tie')
  })

  it('always lists what is untested, and flags a small sample as preliminary', () => {
    const c = plainConclusion(summary([0.5, 0.6, 0.7], [0.6, 0.7, 0.8]))!
    expect(c.untested[0]).toMatch(/not evaluated for this run/)
    expect(c.untested[1]).toMatch(/Only 30 labelled questions, so these results are preliminary/)
    expect(plainConclusion(summary([0.5, 0.6, 0.7], [0.6, 0.7, 0.8], 200))!.untested[1]).not.toMatch(/preliminary/)
  })

  it('adds per-question counts when the question-level results are available', () => {
    // same rule as the question table: Recall@10 first, then reciprocal rank
    const qs = [question(0, 1), question(0.5, 0.5, 0.2, 1), question(1, 0), question(0.5, 0.5), question(0, 0)]
    expect(questionTally(qs)).toEqual({ chronolegal: 2, bm25: 1, equal: 1, missed: 1, incomplete: 0 })
    const c = plainConclusion(summary([0.5, 0.6, 0.7], [0.6, 0.7, 0.8]), qs)!
    expect(c.chronolegalBetter).toContain('Question by question, ChronoLegal did better on 2 of 30.')
    expect(c.bm25Better).toContain('Question by question, BM25 did better on 1 of 30.')
    expect(c.tradeoffs).toContain('On 1 of 30 questions neither system found any relevant passage in its top 10.')
  })
})
