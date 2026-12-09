// @vitest-environment jsdom
// Three-way benchmark on the Benchmarks page: Quick (default) / Extended,
// real progress from the server's counts, the results table, the charts'
// values, the per-question ranks, and a reading that names whichever system
// actually scored best (here BM25 wins Recall@10). Only HTTP is mocked.
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ComponentType } from 'react'
import { bestOf, readResults, runSeconds, threeWayRows } from '@/features/benchmarks/threeWayModel'
import type { SystemSummary } from '@/features/benchmarks/api'

const api = vi.hoisted(() => ({
  config: vi.fn(), corpus: vi.fn(), datasets: vi.fn(), runs: vi.fn(), run: vi.fn(), questions: vi.fn(), start: vi.fn(), cancel: vi.fn(), download: vi.fn(),
}))
vi.mock('@/features/benchmarks/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/benchmarks/api')>()),
  benchmarksApi: api,
}))

const QUICK_IDS = ['ak02', 'ak07', 'ak12', 'x01', 'dk02', 'dk11']
const CONFIG = {
  can_run: true, experiments: [{ id: 'end_to_end', description: 'A' }], systems: ['bm25', 'dense', 'hybrid'],
  rewrite_options: ['off'], cutoffs: [5, 10], mrr_cutoff: 10, active_run_id: null, can_cancel: true,
  presets: [
    { id: 'quick', label: 'Quick', dataset_id: 'retrieval_2026-10-12', question_ids: QUICK_IDS, systems: ['bm25', 'dense', 'hybrid'], trials: 1, rewrite: 'off' },
    { id: 'extended', label: 'Extended', dataset_id: 'retrieval_2026-10-12', question_ids: null, systems: ['bm25', 'dense', 'hybrid'], trials: 1, rewrite: 'off' },
  ],
}
const DATASETS = [{ id: 'retrieval_2026-10-12', valid: true, errors: [], name: 'r', version: '1', sha256: 'd'.repeat(64), questions: 30, labelled_passages: 98 }]
const sys = (system: string, r10: number, mrr: number, hits: number, mean: number, med: number): SystemSummary => ({
  system, questions: 6, 'recall@5': r10, 'recall@10': r10, 'mrr@10': mrr, 'questions_with_hit@10': hits,
  candidate_recall: null, candidates_mean: null, latency_ms_mean: mean, latency_ms_median: med, latency_ms_p95: med, latency_ms_max: med,
})
// BM25 has the best Recall@10 here; ChronoLegal the best MRR@10; the reading must say so.
const SYSTEMS = [sys('bm25', 0.7, 0.6, 5, 6.2, 5.9), sys('dense', 0.55, 0.65, 5, 120.4, 118), sys('hybrid', 0.65, 0.833, 5, 330.2, 310)]
const DONE = {
  id: 'quick-1', state: 'completed', source: 'app', created_at: '2026-12-09T10:00:00Z', started_at: '2026-12-09T10:00:00Z',
  finished_at: '2026-12-09T10:00:07.400Z', progress: { done: 18, total: 18, questions_done: 6, questions_total: 6 },
  request: { dataset_id: 'retrieval_2026-10-12', experiment: 'end_to_end', systems: ['bm25', 'dense', 'hybrid'], rewrite: 'off', trials: 1, preset: 'quick', question_ids: QUICK_IDS },
  error: null, summary: { systems: SYSTEMS, comparisons: [] },
  retrievals: { bm25: { ok: 6, failed: 0 }, dense: { ok: 6, failed: 0 }, hybrid: { ok: 6, failed: 0 } },
  files: ['aggregate_metrics.csv', 'per_question.csv', 'run_config.json', 'report.md'],
}
const q = (id: string, ranks: [number | null, number | null, number | null]) => ({
  question_id: id, question: `Question ${id}?`, case_id: null, relevant_ids: ['a__chunk_1', 'a__chunk_2'], label_notes: null, relevant: [],
  systems: (['bm25', 'dense', 'hybrid'] as const).map((s, i) => ({
    system: s, metrics: { 'recall@10': ranks[i] ? 0.5 : 0, 'rr@10': ranks[i] ? 1 / ranks[i]! : 0 }, first_relevant_rank: ranks[i],
    latency_ms: 1, candidates: null, rewritten_query: null, timings: {}, ranked: [],
  })),
})
const QUESTIONS = [q('ak02', [1, 2, 1]), q('ak12', [null, null, null])]

let Page: ComponentType
function renderPage(url = '/benchmarks') {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}><Page /></MemoryRouter>
    </QueryClientProvider>,
  )
}
beforeAll(async () => { await import('./BenchmarksPage') }, 30_000)
beforeEach(async () => {
  Object.values(api).forEach((f) => f.mockReset())
  api.config.mockResolvedValue(CONFIG)
  api.corpus.mockResolvedValue({ collection: 'c', passages: 1362, sha256: 'a'.repeat(64), judgments: [] })
  api.datasets.mockResolvedValue(DATASETS)
  api.questions.mockResolvedValue(QUESTIONS)
  Page = (await import('./BenchmarksPage')).default
})
afterEach(cleanup)

describe('starting a three-way benchmark', () => {
  it('defaults to Quick (6 × 3 = 18 retrievals), offers Extended (30 × 3 = 90) and sends only the preset', async () => {
    api.runs.mockResolvedValue([])
    api.start.mockResolvedValue({ ...DONE, state: 'queued', summary: null, finished_at: null })
    renderPage()
    const group = await screen.findByRole('radiogroup', { name: 'Benchmark size' })
    const [quick, extended] = within(group).getAllByRole('radio')
    expect(quick.getAttribute('aria-checked')).toBe('true')
    expect(quick.textContent).toContain('6 questions × 3 systems = 18 retrievals')
    expect(extended.textContent).toContain('30 questions × 3 systems = 90 retrievals')
    fireEvent.click(screen.getByRole('button', { name: /Start benchmark/ }))
    await waitFor(() => expect(api.start).toHaveBeenCalledWith({ preset: 'quick' }))
    fireEvent.click(extended)
    expect(extended.getAttribute('aria-checked')).toBe('true')
  })

  it('explains the three methods with their labels', async () => {
    api.runs.mockResolvedValue([])
    renderPage()
    const methods = await screen.findByLabelText('Retrieval methods compared')
    for (const s of ['BM25 — Keyword Search', 'Semantic Search — Dense Retrieval', 'ChronoLegal — Hybrid Retrieval + Reranking']) {
      expect(methods.textContent?.replace(/\s+/g, ' ')).toContain(s)
    }
  })
})

describe('a running three-way benchmark', () => {
  it('shows the server-reported progress, not an estimate', async () => {
    api.runs.mockResolvedValue([{ ...DONE, state: 'running', phase: 'measuring', summary: null, finished_at: null,
      progress: { done: 7, total: 18, questions_done: 2, questions_total: 6, systems: ['bm25', 'dense', 'hybrid'] } }])
    renderPage()
    const bar = await screen.findByRole('progressbar', { name: 'Benchmark progress' })
    expect(bar.getAttribute('aria-valuenow')).toBe('7')
    expect(bar.getAttribute('aria-valuemax')).toBe('18')
    expect(screen.getByTestId('three-way-progress').textContent).toContain('2 of 6 questions complete · 7 of 18 retrievals')
    expect(screen.queryByRole('button', { name: /Start benchmark/ })).toBeNull()
  })
})

describe('three-way results', () => {
  it('shows every system, bolds the measured best (BM25 on Recall@10) and says so in the reading', async () => {
    api.runs.mockResolvedValue([DONE])
    api.run.mockResolvedValue(DONE)
    renderPage('/benchmarks?run=quick-1')
    const results = await screen.findByTestId('three-way-results')
    expect(results.textContent).toContain('demonstration sample of 6 questions')
    expect(results.textContent).toContain('18 retrievals measured')
    expect(results.textContent).toContain('7.4 s')
    const row = (s: string) => results.querySelector(`tr[data-system="${s}"]`)!
    expect(row('bm25').textContent).toContain('0.700')
    expect(row('dense').textContent).toContain('0.550')
    expect(row('hybrid').textContent).toContain('0.833')
    expect(row('hybrid').textContent).toContain('6 / 0')
    const bold = (s: string, text: string) => Array.from(row(s).querySelectorAll('td.font-semibold')).some((td) => td.textContent?.includes(text))
    expect(bold('bm25', '0.700')).toBe(true) // best Recall@10
    expect(bold('hybrid', '0.650')).toBe(false)
    expect(bold('hybrid', '0.833')).toBe(true) // best MRR@10
    const reading = screen.getByTestId('three-way-reading').textContent!
    expect(reading).toContain('BM25 scored highest (0.700)')
    expect(reading).toContain('ChronoLegal scored highest (0.833)')
    expect(reading).toMatch(/BM25 was fastest .* ChronoLegal was slowest/)
    expect(reading).toContain('not statistically tested')
    // The two-system cards (which would show only two of three systems) are not shown for this run.
    expect(screen.queryByText('Where ChronoLegal Outperforms BM25')).toBeNull()
  })

  it('lists the rank of the first relevant passage per question for each system, including misses', async () => {
    api.runs.mockResolvedValue([DONE])
    api.run.mockResolvedValue(DONE)
    renderPage('/benchmarks?run=quick-1')
    const table = await screen.findByTestId('three-way-questions')
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows[0].textContent).toContain('#1')
    expect(rows[0].textContent).toContain('#2')
    expect(rows[1].textContent?.match(/none in top 10/g)).toHaveLength(3)
  })
})

describe('three-way model', () => {
  const rows = threeWayRows(SYSTEMS, DONE.retrievals)
  it('orders BM25, Semantic Search, ChronoLegal and keeps ties', () => {
    expect(rows.map((r) => r.system)).toEqual(['bm25', 'dense', 'hybrid'])
    expect(bestOf(rows, 'hits', true)).toEqual(['bm25', 'dense', 'hybrid'])
    expect(bestOf(rows, 'latencyMedian', false)).toEqual(['bm25'])
  })
  it('reports a tie as a tie and flags failed retrievals', () => {
    const tied = threeWayRows([sys('bm25', 0.5, 0.5, 3, 1, 1), sys('dense', 0.5, 0.4, 3, 2, 2), sys('hybrid', 0.4, 0.5, 3, 3, 3)],
      { bm25: { ok: 6, failed: 0 }, dense: { ok: 5, failed: 1 }, hybrid: { ok: 6, failed: 0 } })
    const text = readResults(tied, 6, true).join(' ')
    expect(text).toContain('BM25 and Semantic Search tied for the highest score (0.500)')
    expect(text).toContain('Failed retrievals: Semantic Search 1')
  })
  it('measures run time from start to finish', () => {
    expect(runSeconds(DONE)).toBeCloseTo(7.4, 5)
  })
})
