// @vitest-environment jsdom
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/services/api', () => ({ default: http }))
vi.mock('recharts', async () => {
  const React = await import('react')
  const Pass = ({ children }: { children?: ReactNode }) => React.createElement('div', null, children)
  const Nothing = () => null
  return { ResponsiveContainer: Pass, ScatterChart: Pass, Scatter: Pass, CartesianGrid: Nothing, LabelList: Nothing, Tooltip: Nothing,
    XAxis: Nothing, YAxis: Nothing, ZAxis: Nothing, BarChart: Pass, Bar: Pass, Cell: Nothing, Legend: Nothing, ReferenceLine: Nothing }
})
afterEach(cleanup)

const comparison = (key: string, metric: string, diff: number, lo: number, hi: number, verdict: string, higher = true, baseline = 'bm25') => ({
  metric, key, baseline, candidate: 'hybrid', higher_is_better: higher, n: 30, mean_difference: diff, ci_low: lo, ci_high: hi,
  wins: 12, losses: 4, ties: 14, verdict,
})
const agg = (system: string, r10: number, ndcg: number, med: number) => ({
  system, questions: 30, 'recall@5': r10 - 0.05, 'recall@10': r10, 'mrr@10': ndcg, 'ndcg@10': ndcg, candidate_recall: r10 + 0.1,
  candidates_mean: 20, errors: 0, latency_ms_median: med, latency_ms_p95: med * 1.4, latency_ms_mean: med,
})
const ablationRun = {
  id: 'run-a', suite: 'ablation', state: 'completed', created_at: '2026-10-26T12:00:00Z', progress: { done: 120, total: 120 }, request: {}, error: null,
  files: ['results.json', 'report.md'],
  config: { dataset: { name: 'v2', version: '2', questions: 30, sha256: 'abcdef123456' }, labels: { human_reviewed: false },
    corpus: { passages: 1362, judgments: { a: 1 }, sha256: '0123456789ab' }, settings: { TOP_K_RETRIEVAL: 6 }, integrity: { unchanged: true } },
  results: {
    suite: 'ablation', configs: ['bm25', 'dense', 'hybrid_fusion', 'hybrid'],
    config_labels: { bm25: 'A · BM25 only', dense: 'B · Dense (LegalBERT) only', hybrid_fusion: 'C · Hybrid + fusion, no rerank', hybrid: 'D · Full ChronoLegal (hybrid + rerank)' },
    questions: 30, trials: 3,
    aggregates: [agg('bm25', 0.53, 0.6, 50), agg('dense', 0.45, 0.5, 120), agg('hybrid_fusion', 0.6, 0.65, 150), agg('hybrid', 0.68, 0.8, 330)],
    winners: { 'recall@10': ['hybrid'], 'ndcg@10': ['hybrid'], latency_ms_median: ['bm25'] },
    comparisons: [comparison('ndcg@10', 'nDCG@10', 0.2, 0.08, 0.31, 'better'), comparison('latency_ms', 'Median latency (ms)', 280, 250, 300, 'worse', false)],
    by_category: [{ category: 'paraphrased', questions: 15, systems: { bm25: { 'ndcg@10': 0.4 }, dense: { 'ndcg@10': 0.5 }, hybrid_fusion: { 'ndcg@10': 0.6 }, hybrid: { 'ndcg@10': 0.7 } } }],
    per_question: [], errors: [],
  },
  wins: [comparison('ndcg@10', 'nDCG@10', 0.2, 0.08, 0.31, 'better')],
}

function setup(routes: Record<string, unknown>) {
  http.get.mockImplementation(async (url: string) => {
    if (url in routes) return { data: routes[url] }
    throw Object.assign(new Error('not found'), { response: { status: 404, data: { detail: 'Unknown run' } } })
  })
}
const config = (can_run: boolean) => ({ can_run, suites: [], ablation_configs: [], judge_models: ['openai/gpt-oss-120b'], max_trials: 5, busy: null, metric_definitions: {} })

async function renderSection(node: ReactNode, url = '/benchmarks') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}>{node}</MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => { http.get.mockReset(); http.post.mockReset() })

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./SuiteSection')
  await import('./Tabs')
}, 30_000)

describe('benchmark suites', () => {
  it('shows nothing measured until a run exists — no sample numbers', async () => {
    setup({ '/benchmark-suites/config': config(true), '/benchmark-suites/ablation/runs': [], '/benchmarks/datasets': [{ id: 'v2', name: 'v2', questions: 30, valid: true }] })
    const { SuiteSection } = await import('./SuiteSection')
    await renderSection(<SuiteSection suite="ablation" />)
    expect(await screen.findByText(/Nothing is shown until a run has measured real results/)).toBeTruthy()
    expect(screen.queryByText(/Where ChronoLegal wins/)).toBeNull()
    expect(screen.getByRole('button', { name: /Run/ })).toBeTruthy()
  }, 20_000)

  it('ablation: winners per metric, clear wins with intervals, and losses (latency) not hidden', async () => {
    setup({ '/benchmark-suites/config': config(false), '/benchmark-suites/ablation/runs': [ablationRun], '/benchmark-suites/ablation/runs/run-a': ablationRun })
    const { SuiteSection } = await import('./SuiteSection')
    await renderSection(<SuiteSection suite="ablation" />, '/benchmarks?tab=ablation&run=run-a')
    const wins = await screen.findByRole('list', { name: 'Clear wins' })
    expect(within(wins).getByText('nDCG@10')).toBeTruthy()
    expect(within(wins).getByText(/30 questions/)).toBeTruthy()
    const table = screen.getByRole('table', { name: /Retrieval ablation results/ })
    expect(within(table).getAllByRole('row')).toHaveLength(5) // header + four configurations
    const bm25Row = within(table).getByRole('row', { name: /A · BM25 only/ })
    expect(within(bm25Row).getByText('best')).toBeTruthy() // fastest median latency is marked for BM25
    const pairs = screen.getByRole('table', { name: /Paired comparisons/ })
    expect(within(pairs).getByText(/Clearly worse/)).toBeTruthy() // latency loss shown
    expect(screen.queryByRole('button', { name: /^Run$/ })).toBeNull() // view-only for members
    expect(screen.getByText(/Only administrators can start runs/)).toBeTruthy()
  }, 20_000)

  it('an incomplete run is reported as such and shows no results', async () => {
    const failed = { ...ablationRun, id: 'run-f', state: 'failed', error: 'TimeoutError: store unavailable', results: null, wins: undefined }
    setup({ '/benchmark-suites/config': config(true), '/benchmark-suites/ablation/runs': [failed], '/benchmark-suites/ablation/runs/run-f': failed, '/benchmarks/datasets': [] })
    const { SuiteSection } = await import('./SuiteSection')
    await renderSection(<SuiteSection suite="ablation" />, '/benchmarks?tab=ablation&run=run-f')
    expect((await screen.findByRole('alert')).textContent).toMatch(/failed: TimeoutError/)
    expect(screen.queryByRole('table')).toBeNull()
  }, 20_000)

  it('answer quality: labels the automated judge and shows human review as pending', async () => {
    const s = (refuse: number, judge: number) => ({ answers: 38, failed: 0, supported_questions: 30, unsupported_questions: 8, refusal_rate_unsupported: refuse,
      false_refusal_rate_supported: 0.1, invalid_citation_rate: 0.01, missing_citation_rate: 0.05, cited_labelled_relevant_rate: 0.5,
      end_to_end_ms_median: 3000, end_to_end_ms_p95: 6000, judge: { answers_judged: 27, judge_failed: 0, correct_rate: judge, correct_or_partial_rate: 0.8,
        completeness_mean: 0.6, citation_support_rate: 0.8, faithfulness_rate: 0.9 } })
    const run = { ...ablationRun, id: 'run-q', suite: 'answer_quality', human_review: { status: 'pending', items: 76 }, wins: [],
      results: { suite: 'answer_quality', questions: { supported: 30, unsupported: 8 }, answers: 76, failed: 0,
        judge: { model: 'openai/gpt-oss-120b', rubric_version: '1' }, systems: { bm25: s(0.25, 0.4), hybrid: s(1, 0.5) }, comparisons: [], per_question: [] } }
    setup({ '/benchmark-suites/config': config(false), '/benchmark-suites/answer_quality/runs': [run], '/benchmark-suites/answer_quality/runs/run-q': run })
    const { SuiteSection } = await import('./SuiteSection')
    await renderSection(<SuiteSection suite="answer_quality" />, '/benchmarks?tab=answer_quality&run=run-q')
    expect(await screen.findByText(/not ground truth/)).toBeTruthy()
    expect(screen.getByText(/Pending: no human grades yet/)).toBeTruthy()
    expect(screen.getByText(/No measure in this run shows a clear ChronoLegal win/)).toBeTruthy()
    const row = screen.getByRole('row', { name: /Refuses unsupported questions/ })
    expect(within(row).getByText('100%')).toBeTruthy()
  }, 20_000)

  it('a suite tab never opens on a run nobody chose', async () => {
    setup({ '/benchmark-suites/config': config(false), '/benchmark-suites/ablation/runs': [ablationRun], '/benchmark-suites/ablation/runs/run-a': ablationRun })
    const { SuiteSection } = await import('./SuiteSection')
    await renderSection(<SuiteSection suite="ablation" />, '/benchmarks?tab=ablation')
    expect(await screen.findByText(/No results shown yet/)).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
    expect(http.get.mock.calls.some(([u]) => u === '/benchmark-suites/ablation/runs/run-a')).toBe(false)
    // The run picker is a styled (Radix) select: open it, then choose the run by keyboard.
    Element.prototype.hasPointerCapture ??= () => false
    Element.prototype.scrollIntoView ??= () => {}
    fireEvent.keyDown(screen.getByRole('combobox', { name: /Run/ }), { key: 'Enter' })
    fireEvent.keyDown(await screen.findByRole('option', { name: /run-a/ }), { key: 'Enter' })
    expect(await screen.findByRole('list', { name: 'Clear wins' })).toBeTruthy()
  }, 20_000)

  it('tabs live in the URL', async () => {
    const { BenchmarkTabs, useBenchmarkTab } = await import('./Tabs')
    function Harness() {
      const [tab, setTab] = useBenchmarkTab()
      const loc = useLocation()
      return <><BenchmarkTabs value={tab} onChange={setTab} /><output data-testid="loc">{loc.search}</output></>
    }
    await renderSection(<Harness />, '/benchmarks?tab=robustness')
    expect(screen.getByRole('tab', { name: 'Efficiency & robustness' }).getAttribute('aria-selected')).toBe('true')
    await act(async () => { fireEvent.click(screen.getByRole('tab', { name: 'Retrieval ablation' })) })
    expect(screen.getByTestId('loc').textContent).toBe('?tab=ablation')
    await act(async () => { fireEvent.click(screen.getByRole('tab', { name: 'Main comparison' })) })
    expect(screen.getByTestId('loc').textContent).toBe('')
  }, 20_000)

  it('changing tab drops the run chosen in the previous tab', async () => {
    const { BenchmarkTabs, useBenchmarkTab } = await import('./Tabs')
    function Harness() {
      const [tab, setTab] = useBenchmarkTab()
      const loc = useLocation()
      return <><BenchmarkTabs value={tab} onChange={setTab} /><output data-testid="loc">{loc.search}</output></>
    }
    await renderSection(<Harness />, '/benchmarks?run=run-1')
    await act(async () => { fireEvent.click(screen.getByRole('tab', { name: 'Retrieval ablation' })) })
    expect(screen.getByTestId('loc').textContent).toBe('?tab=ablation')
  }, 20_000)
})
