// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import type { BenchmarkRun, LatencyBreakdown, SystemSummary } from './api'
import { formatRatio, latencyRows, rerankPairs, stageRows } from './latencyStats'
import { LatencyPanel } from './Latency'

afterEach(cleanup)

const sys = (system: string, median: number, p95: number, mean: number, q = 0.5): SystemSummary => ({
  system, questions: 30, 'recall@5': q, 'recall@10': q, 'mrr@10': q, 'questions_with_hit@10': 20, candidate_recall: null,
  candidates_mean: null, latency_ms_mean: mean, latency_ms_median: median, latency_ms_p95: p95, latency_ms_max: p95,
})
const SYSTEMS = [sys('bm25', 5.5, 7.8, 5.5, 0.4806), sys('hybrid', 256.4, 330.6, 259.9, 0.6289)]
const t = (median: number, p95 = median) => ({ median, mean: median, p95, n: 90 })
const BREAKDOWN: LatencyBreakdown = {
  bm25: { score: t(5.5, 7.8), total: t(5.5, 7.8) },
  hybrid: {
    rewrite: t(0), embed: t(50.5, 57.9), vector_search: t(7.5, 8.9), lexical: t(9.1, 12.2), candidates: t(57.8, 66.2),
    fusion: t(1.0, 1.5), rerank: t(194.9, 268.5), total: t(256.4, 330.6), rerank_pairs_mean: 13.7,
  },
}

describe('latencyRows', () => {
  it('reports both systems, the absolute difference and the ratio from measured values', () => {
    const rows = latencyRows(SYSTEMS)
    expect(rows.map((r) => r.label)).toEqual(['Median', 'p95', 'Mean'])
    expect(rows[0]).toMatchObject({ bm25: 5.5, chronolegal: 256.4, differenceMs: 250.9, faster: 'BM25' })
    expect(rows[0].ratio).toBeCloseTo(46.6, 1)
    expect(rows[1].differenceMs).toBe(322.8)
  })
  it('says ChronoLegal is faster only when it measured faster', () => {
    const rows = latencyRows([sys('bm25', 300, 400, 300), sys('hybrid', 100, 150, 100)])
    expect(rows[0].faster).toBe('ChronoLegal')
    expect(formatRatio(rows[0].ratio)).toBe('3.0× faster')
    expect(formatRatio(46.6)).toBe('47× slower')
    expect(formatRatio(null)).toBe('—')
  })
  it('is empty without both systems', () => {
    expect(latencyRows([SYSTEMS[1]])).toEqual([])
  })
})

describe('stageRows', () => {
  it('lists stages in pipeline order, hides the aggregate and a zero rewrite, marks the parallel stage', () => {
    const { rows, total } = stageRows(BREAKDOWN, 'hybrid')
    expect(rows.map((r) => r.key)).toEqual(['embed', 'vector_search', 'lexical', 'fusion', 'rerank'])
    expect(total?.median).toBe(256.4)
    expect(rows.find((r) => r.key === 'lexical')?.share).toBeNull()
    expect(rows.find((r) => r.key === 'rerank')?.share).toBeCloseTo(0.76, 2)
    expect(rerankPairs(BREAKDOWN)).toBe(13.7)
  })
  it('falls back to the whole candidate stage for older runs', () => {
    const old: LatencyBreakdown = { hybrid: { candidates: t(72), fusion: t(2), rerank: t(331), total: t(434) } }
    expect(stageRows(old, 'hybrid').rows.map((r) => r.key)).toEqual(['candidates', 'fusion', 'rerank'])
    expect(stageRows(null, 'hybrid')).toEqual({ rows: [], total: null })
  })
})

const run = (over: Partial<BenchmarkRun> = {}): BenchmarkRun => ({
  id: 'r1', state: 'completed', source: 'cli', created_at: '2026-10-26T12:00:00Z', progress: { done: 1, total: 1 },
  request: { experiment: 'end_to_end', trials: 3 }, error: null,
  summary: { systems: SYSTEMS, comparisons: [] }, latency_breakdown: BREAKDOWN,
  config: { measurement: { trials: 3, query_embedding_cache: 'off during the run', cpu: 'AMD64', logical_cpus: 12, torch_threads: 6, power: 'ac' } },
  ...over,
})

describe('LatencyPanel', () => {
  it('shows medians, p95, the difference, the slowdown, quality and the stage breakdown from the run', () => {
    render(<LatencyPanel run={run()} />)
    expect(screen.getByText(/more per question than BM25/)).toBeTruthy()
    expect(screen.getAllByText('47× slower').length).toBeGreaterThan(0)
    expect(screen.getAllByText('+251 ms').length).toBe(2) // sentence and table
    expect(screen.getByText('331 ms')).toBeTruthy() // ChronoLegal p95
    expect(screen.getAllByText('63%').length).toBe(2) // quality alongside: Recall@5 and Recall@10 (same fixture value)
    expect(screen.getByText('Cross-encoder reranking')).toBeTruthy()
    expect(screen.getByText(/in parallel/)).toBeTruthy()
    expect(screen.getByText(/retrieved 3 times per system/)).toBeTruthy()
    expect(screen.getByText(/Query-vector cache: off/)).toBeTruthy()
    expect(screen.queryByText(/ChronoLegal was .* faster/)).toBeNull()
  })
  it('flags older runs that recorded no warm-up and still renders their numbers', () => {
    render(<LatencyPanel run={run({ config: {}, request: {}, latency_breakdown: null })} />)
    expect(screen.getByText(/did not record its warm-up/)).toBeTruthy()
    expect(screen.queryByText('Cross-encoder reranking')).toBeNull()
  })
  it('renders nothing without both systems', () => {
    const { container } = render(<LatencyPanel run={run({ summary: { systems: [SYSTEMS[0]], comparisons: [] } })} />)
    expect(container.textContent).toBe('')
  })
})
