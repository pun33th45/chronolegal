// @vitest-environment jsdom
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'

const api = vi.hoisted(() => ({ run: vi.fn(), questions: vi.fn() }))
vi.mock('@/features/benchmarks/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/benchmarks/api')>()),
  benchmarksApi: api,
}))
vi.mock('recharts', async () => {
  const React = await import('react')
  const Pass = ({ children }: { children?: ReactNode }) => React.createElement('div', null, children)
  const Nothing = () => null
  return { ResponsiveContainer: Pass, BarChart: Pass, Bar: Pass, CartesianGrid: Nothing, Cell: Nothing, LabelList: Nothing, Legend: Nothing, ReferenceLine: Nothing, Tooltip: Nothing, XAxis: Nothing, YAxis: Nothing }
})
afterEach(cleanup)

const sys = (system: string, r5: number, r10: number, mrr: number, med: number) => ({
  system, questions: 30, 'recall@5': r5, 'recall@10': r10, 'mrr@10': mrr, 'questions_with_hit@10': 24,
  candidate_recall: null, candidates_mean: null, latency_ms_mean: med, latency_ms_median: med, latency_ms_p95: med * 1.3, latency_ms_max: med * 2,
})
const stats = (correct: number, covered: number, citesOk: number, citesTotal: number) => ({
  answers: 12, correct, partially_correct: 4, incorrect: 2, abstained: 1, failed: 0, required_points_covered: covered, required_points_total: 46,
  citations_total: citesTotal, citations_supported: citesOk, citations_partially_supported: 0, citations_unsupported: 0, citations_invalid: 0,
  claims_total: 40, claims_supported: 32, abstained_with_sufficient_evidence: 0,
})
const run = (systems: unknown[], answer_quality?: unknown) => ({
  id: 'run-1', state: 'completed', source: 'app', created_at: null, progress: { done: 60, total: 60 },
  request: { dataset_id: 'set1', experiment: 'end_to_end', rewrite: 'off' }, error: null,
  summary: { systems, comparisons: [] }, dataset: { name: 'team-questions', version: '1', sha256: 'x', questions: 30 }, answer_quality,
})
const q = (b: number, h: number) => ({ question_id: `q${b}${h}${Math.random()}`, question: '?', systems: [
  { system: 'bm25', metrics: { 'recall@10': b, 'rr@10': b } }, { system: 'hybrid', metrics: { 'recall@10': h, 'rr@10': h } }] })

async function renderPage() {
  const { default: Page } = await import('./BenchmarkHighlightsPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/benchmarks/run-1/highlights']}>
        <Routes><Route path="/benchmarks/:runId/highlights" element={<Page />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => { api.run.mockReset(); api.questions.mockReset() })

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./BenchmarkHighlightsPage')
}, 30_000)

describe('BenchmarkHighlightsPage', () => {
  it('shows only the measures ChronoLegal leads, from the run', async () => {
    api.run.mockResolvedValue(run([sys('bm25', 0.481, 0.527, 0.617, 62), sys('hybrid', 0.629, 0.674, 0.811, 294)], {
      status: 'evaluated', label: 'AI-graded (blind)', sample: { questions: 12 },
      systems: { bm25: stats(5, 17.5, 13, 19), hybrid: stats(5, 27.5, 17, 30) },
    }))
    api.questions.mockResolvedValue([q(0, 1), q(0, 1), q(1, 1)])
    await renderPage()
    expect(await screen.findByText('Where ChronoLegal leads')).toBeTruthy()
    const retrieval = screen.getByRole('list', { name: /Retrieval measures where ChronoLegal leads/ })
    expect(within(retrieval).getByText('+14.8 pp')).toBeTruthy()
    expect(within(retrieval).getByText('+14.7 pp')).toBeTruthy()
    expect(within(retrieval).getByText('+0.194')).toBeTruthy()
    expect(screen.queryByText('Faster retrieval')).toBeNull() // BM25 is faster: not shown
    const answers = screen.getByRole('list', { name: /Answer measures where ChronoLegal leads/ })
    expect(within(answers).getByText('Required points covered')).toBeTruthy()
    expect(within(answers).queryByText('Answer correctness')).toBeNull() // 5 vs 5: a tie is not a lead
    expect(within(answers).queryByText('Citation correctness')).toBeNull() // BM25 higher: not shown
    expect(await screen.findByText(/did better on/)).toBeTruthy()
    expect(screen.getByRole('link', { name: /Full results, including trade-offs/ }).getAttribute('href')).toBe('/benchmarks')
  }, 20_000)

  it('says so plainly when ChronoLegal leads on nothing', async () => {
    api.run.mockResolvedValue(run([sys('bm25', 0.7, 0.8, 0.9, 60), sys('hybrid', 0.6, 0.7, 0.8, 300)]))
    api.questions.mockResolvedValue([])
    await renderPage()
    expect(await screen.findByText(/does not lead BM25 on any measured metric/)).toBeTruthy()
    expect(screen.queryByRole('list')).toBeNull()
  }, 20_000)
})
