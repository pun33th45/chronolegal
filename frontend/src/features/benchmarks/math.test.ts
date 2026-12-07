import { describe, expect, it } from 'vitest'
import type { QuestionEvidence } from './api'
import type { Comparison, SystemSummary } from './api'
import {
  better, differencePp, elapsedSeconds, formatMs, formatPct, formatPp, latencySentence, latestCompleted, pairOf,
  relativeChangePct, verdict,
} from './math'
import { recallAt10Improvement } from './math'
import { outcome } from './QuestionEvidence'

const s = (system: string, median: number | null): SystemSummary => ({
  system, questions: 30, 'recall@5': 0.5, 'recall@10': 0.5, 'mrr@10': 0.5, 'questions_with_hit@10': 20, candidate_recall: null,
  candidates_mean: null, latency_ms_mean: median, latency_ms_median: median, latency_ms_p95: median, latency_ms_max: median,
})
const c = (metric: Comparison['metric'], b: number, h: number): Comparison => ({
  metric, baseline: 'bm25', candidate: 'hybrid', baseline_value: b, candidate_value: h, difference_pp: differencePp(b, h),
  relative_change_pct: relativeChangePct(b, h), better: h > b ? 'hybrid' : b > h ? 'bm25' : 'tie',
})
const summary = (pairs: [number, number][]) => ({
  systems: [s('bm25', 10), s('hybrid', 200)],
  comparisons: (['Recall@5', 'Recall@10', 'MRR@10'] as const).map((m, i) => c(m, ...pairs[i])),
})

describe('measured conclusion', () => {
  it('ChronoLegal only when higher on at least one metric and lower on none', () => {
    expect(verdict(summary([[0.4, 0.6], [0.5, 0.7], [0.6, 0.8]]))?.kind).toBe('chronolegal')
    expect(verdict(summary([[0.4, 0.6], [0.5, 0.5], [0.6, 0.6]]))?.kind).toBe('chronolegal')
    expect(verdict(summary([[0.4, 0.6], [0.5, 0.7], [0.6, 0.8]]))?.headline).toBe('ChronoLegal retrieved more relevant passages on this benchmark dataset.')
  })
  it('BM25 when BM25 is higher and ChronoLegal is higher on nothing', () => {
    const v = verdict(summary([[0.474, 0.427], [0.569, 0.445], [0.7, 0.675]]))
    expect(v?.kind).toBe('bm25')
    expect(v?.headline).toBe('BM25 performed better on this benchmark dataset.')
    expect(v?.losses.map((x) => x.metric)).toEqual(['Recall@5', 'Recall@10', 'MRR@10'])
  })
  it('mixed when each system wins somewhere', () => {
    const v = verdict(summary([[0.4, 0.6], [0.5, 0.4], [0.6, 0.6]]))
    expect(v?.kind).toBe('mixed')
    expect(v?.headline).toBe('ChronoLegal improved some retrieval metrics, while BM25 performed better on others.')
  })
  it('neither when all tie, and nothing when there is nothing to compare', () => {
    expect(verdict(summary([[0.5, 0.5], [0.5, 0.5], [0.5, 0.5]]))?.headline).toBe('Neither system demonstrated a retrieval-quality advantage on this dataset.')
    expect(verdict({ systems: [s('bm25', 10)], comparisons: [] })).toBeNull()
  })
  it('latency is reported separately and only from measured medians', () => {
    expect(latencySentence([s('bm25', 9.3), s('hybrid', 202.7)])).toBe('ChronoLegal was 22× slower than BM25 (median 203 ms vs 9.3 ms per question) — lower latency is better.')
    expect(latencySentence([s('bm25', 200), s('hybrid', 100)])).toMatch(/^ChronoLegal was 2\.0× faster/)
    expect(latencySentence([s('bm25', null), s('hybrid', 100)])).toBeNull()
  })
  it('elapsed time from the server timestamps', () => {
    expect(elapsedSeconds('2026-10-12T10:00:00Z', '2026-10-12T10:01:05Z')).toBe(65)
    expect(elapsedSeconds(null)).toBeNull()
  })
})

describe('benchmark math', () => {
  it('computes percentage-point differences exactly', () => {
    expect(differencePp(0.474, 0.663)).toBe(18.9)
    expect(differencePp(0.569, 0.445)).toBe(-12.4)
    expect(formatPp(18.9)).toBe('+18.9 pp')
    expect(formatPp(-12.4)).toBe('−12.4 pp')
    expect(formatPp(0)).toBe('±0.0 pp')
  })

  it('gives a relative change only when the baseline is non-zero', () => {
    expect(relativeChangePct(0.5, 0.75)).toBe(50)
    expect(relativeChangePct(0, 0.4)).toBeNull()
    expect(formatPct(null)).toBe('n/a (baseline is 0)')
  })

  it('names the better system and handles ties', () => {
    expect(better(0.4, 0.6)).toBe('candidate')
    expect(better(0.6, 0.4)).toBe('baseline')
    expect(better(0.5, 0.5)).toBe('tie')
  })

  it('formats latency across ms and seconds', () => {
    expect(formatMs(9.29)).toBe('9.3 ms')
    expect(formatMs(202.7)).toBe('203 ms')
    expect(formatMs(3796)).toBe('3.80 s')
    expect(formatMs(null)).toBe('—')
  })

  it('pairs baseline and candidate systems for every experiment', () => {
    const s = (system: string) => ({ system }) as never
    expect(pairOf([s('bm25'), s('hybrid')]).candidate).toEqual({ system: 'hybrid' })
    expect(pairOf([s('bm25@all'), s('hybrid@all')]).baseline).toEqual({ system: 'bm25@all' })
    expect(pairOf([s('bm25')]).candidate).toBeUndefined()
  })

  it('picks the newest completed run with results, never a running or failed one', () => {
    const runs = [
      { id: 'r3', state: 'running', summary: null },
      { id: 'r2', state: 'failed', summary: null },
      { id: 'r1', state: 'completed', summary: { systems: [{ system: 'bm25' }], comparisons: [] } },
    ] as never
    expect(latestCompleted(runs)?.id).toBe('r1')
    expect(latestCompleted([] as never)).toBeUndefined()
  })
})

describe('question outcome', () => {
  const q = (b10: number, brr: number, h10: number, hrr: number) =>
    ({
      systems: [
        { system: 'bm25', metrics: { 'recall@10': b10, 'rr@10': brr } },
        { system: 'hybrid', metrics: { 'recall@10': h10, 'rr@10': hrr } },
      ],
    }) as unknown as QuestionEvidence

  it('uses recall@10, then reciprocal rank', () => {
    expect(outcome(q(0.5, 1, 1, 0.5))).toBe('hybrid')
    expect(outcome(q(1, 1, 0.5, 1))).toBe('bm25')
    expect(outcome(q(0.5, 0.5, 0.5, 1))).toBe('hybrid')
    expect(outcome(q(0.5, 1, 0.5, 1))).toBe('tie')
    expect(outcome(q(0, 0, 0, 0))).toBe('missed')
  })
})


describe('recallAt10Improvement', () => {
  it('is ChronoLegal minus BM25 in percentage points, from the run values', () => {
    expect(recallAt10Improvement({ 'recall@10': 0.5272 }, { 'recall@10': 0.6739 })).toEqual({ baseline: 0.5272, candidate: 0.6739, pp: 14.7 })
    expect(recallAt10Improvement({ 'recall@10': 0.8 }, { 'recall@10': 0.7 })?.pp).toBe(-10) // a loss stays a loss
    expect(recallAt10Improvement({ 'recall@10': 0.5 }, { 'recall@10': 0.5 })?.pp).toBe(0)
  })
  it('is null, never invented, when either value is missing', () => {
    expect(recallAt10Improvement(undefined, { 'recall@10': 0.6 })).toBeNull()
    expect(recallAt10Improvement({ 'recall@10': null }, { 'recall@10': 0.6 })).toBeNull()
    expect(recallAt10Improvement({ 'recall@10': 0.5 }, {})).toBeNull()
    expect(recallAt10Improvement({ 'recall@10': Number.NaN }, { 'recall@10': 0.6 })).toBeNull()
  })
})
