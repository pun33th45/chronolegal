// @vitest-environment jsdom
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ComponentType, ReactNode } from 'react'

const api = vi.hoisted(() => ({
  config: vi.fn(), corpus: vi.fn(), datasets: vi.fn(), runs: vi.fn(), run: vi.fn(), questions: vi.fn(), start: vi.fn(), cancel: vi.fn(), download: vi.fn(),
}))
vi.mock('@/features/benchmarks/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/features/benchmarks/api')>()),
  benchmarksApi: api,
}))
// Recharts needs real layout; in jsdom render the chart containers only.
vi.mock('recharts', async () => {
  const React = await import('react')
  const Pass = ({ children }: { children?: ReactNode }) => React.createElement('div', null, children)
  const Nothing = () => null
  return {
    ResponsiveContainer: Pass, BarChart: Pass, Bar: Pass, CartesianGrid: Nothing, Cell: Nothing, LabelList: Nothing,
    Legend: Nothing, ReferenceLine: Nothing, Tooltip: Nothing, XAxis: Nothing, YAxis: Nothing,
  }
})

const CONFIG = {
  can_run: true, experiments: [{ id: 'end_to_end', description: 'A: end to end' }], systems: ['bm25', 'hybrid'],
  rewrite_options: ['off', 'llm', 'replay'], cutoffs: [5, 10], mrr_cutoff: 10, active_run_id: null, can_cancel: true,
}
const CORPUS = { collection: 'legal_documents', passages: 238, sha256: 'a'.repeat(64), judgments: [{ case_id: 'a', case_name: 'Arnesh Kumar v. State of Bihar', passages: 52 }] }
const DATASETS = [{ id: 'set1', valid: true, errors: [], name: 'demo-set', version: '1', sha256: 'd'.repeat(64), questions: 30, labelled_passages: 100, description: 'Labels assigned by X.' }]
const sys = (system: string, r5: number, r10: number, mrr: number, med: number) => ({
  system, questions: 30, 'recall@5': r5, 'recall@10': r10, 'mrr@10': mrr, 'questions_with_hit@10': 24,
  candidate_recall: 1, candidates_mean: 238, latency_ms_mean: med, latency_ms_median: med, latency_ms_p95: med * 1.3, latency_ms_max: med * 2,
})
const COMPLETED = {
  id: 'run-1', state: 'completed', source: 'app', created_at: '2026-10-12T10:00:00Z', finished_at: '2026-10-12T10:02:00Z',
  progress: { done: 60, total: 60 }, request: { dataset_id: 'set1', experiment: 'end_to_end', rewrite: 'off' }, error: null,
  summary: {
    systems: [sys('bm25', 0.474, 0.569, 0.7, 9.3), sys('hybrid', 0.663, 0.777, 0.811, 202.7)],
    comparisons: [
      { metric: 'Recall@5', baseline: 'bm25', candidate: 'hybrid', baseline_value: 0.474, candidate_value: 0.663, difference_pp: 18.9, relative_change_pct: 39.9, better: 'hybrid' },
      { metric: 'Recall@10', baseline: 'bm25', candidate: 'hybrid', baseline_value: 0.569, candidate_value: 0.777, difference_pp: 20.8, relative_change_pct: 36.6, better: 'hybrid' },
      { metric: 'MRR@10', baseline: 'bm25', candidate: 'hybrid', baseline_value: 0.7, candidate_value: 0.811, difference_pp: 11.1, relative_change_pct: 15.9, better: 'hybrid' },
    ],
  },
  config: {
    corpus: { collection: 'legal_documents', passages: 238, judgments: { a: 52 }, sha256: 'x'.repeat(64) },
    dataset: { name: 'demo-set', version: '1', sha256: 'y'.repeat(64), questions: 30 },
  },
  files: ['aggregate_metrics.csv', 'per_question.csv', 'run_config.json', 'report.md'],
}
const QUESTIONS = [{
  question_id: 'q1', question: 'What safeguards apply on arrest?', case_id: null, relevant_ids: ['a__chunk_1'], label_notes: 'note',
  relevant: [{ passage_id: 'a__chunk_1', text: 'relevant text' }],
  systems: [
    { system: 'bm25', metrics: { 'recall@5': 0, 'recall@10': 0, 'rr@10': 0 }, first_relevant_rank: null, latency_ms: 9, candidates: 238, rewritten_query: null, timings: {}, ranked: [] },
    { system: 'hybrid', metrics: { 'recall@5': 1, 'recall@10': 1, 'rr@10': 1 }, first_relevant_rank: 1, latency_ms: 200, candidates: 12, rewritten_query: null, timings: {}, ranked: [] },
  ],
}]

let Page: ComponentType

function renderPage(url = '/benchmarks') {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}><Page /></MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(async () => {
  Object.values(api).forEach((f) => f.mockReset())
  api.config.mockResolvedValue(CONFIG)
  api.corpus.mockResolvedValue(CORPUS)
  api.datasets.mockResolvedValue(DATASETS)
  api.questions.mockResolvedValue(QUESTIONS)
  Page = (await import('./BenchmarksPage')).default
})
afterEach(cleanup)

const RUNNING = {
  ...COMPLETED, id: 'run-2', state: 'running', summary: null, finished_at: null, started_at: '2026-10-12T10:00:00Z',
  progress: { done: 15, total: 60, questions_done: 7, questions_total: 30, systems: ['bm25', 'hybrid'] },
  live: { questions: 7, systems: [sys('bm25', 0.5, 0.6, 0.71, 9), sys('hybrid', 0.4, 0.45, 0.6, 200)], comparisons: [] },
}

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./BenchmarksPage')
}, 30_000)

describe('BenchmarksPage', () => {
  it('empty: Run benchmark is the primary action and no scores are shown', async () => {
    api.runs.mockResolvedValue([])
    renderPage()
    expect(await screen.findByText('No benchmark results yet')).toBeTruthy()
    expect(screen.queryByText('Side-by-side results')).toBeNull()
    expect(screen.getByRole('button', { name: /Run benchmark/ })).toBeTruthy()
  }, 20_000)

  it('error: offers a retry', async () => {
    api.runs.mockRejectedValue(new Error('down'))
    renderPage()
    expect(await screen.findByText("Couldn't load benchmarks")).toBeTruthy()
    expect(screen.getByText(/backend did not respond/)).toBeTruthy() // no HTTP response at all
    expect(screen.getByRole('button', { name: /Try Again/ })).toBeTruthy()
  }, 20_000)

  it('error: says which failure it was, from the actual response', async () => {
    api.runs.mockRejectedValue({ response: { status: 404, data: { detail: 'Not Found' } } })
    renderPage()
    expect(await screen.findByText(/does not have the benchmarks API/)).toBeTruthy()
  }, 20_000)

  it('error: shows the backend message for a server error', async () => {
    api.config.mockRejectedValue({ response: { status: 500, data: { detail: 'Vector store unavailable' } } })
    api.runs.mockResolvedValue([])
    renderPage()
    expect(await screen.findByText('The benchmark service returned an error (500): Vector store unavailable')).toBeTruthy()
  }, 20_000)

  it('run: one click sends exactly one request with the default settings', async () => {
    api.runs.mockResolvedValue([])
    const queued = { ...RUNNING, state: 'queued', live: null, progress: { ...RUNNING.progress, done: 0, questions_done: 0 } }
    api.start.mockImplementation(async () => {
      api.runs.mockResolvedValue([queued]) // as the server would list it from now on
      return queued
    })
    renderPage()
    const btn = await screen.findByRole('button', { name: /Run benchmark/ })
    await waitFor(() => expect((btn as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(btn)
    await waitFor(() => expect(api.start).toHaveBeenCalledTimes(1))
    expect(api.start.mock.calls[0][0]).toEqual({ dataset_id: 'set1', experiment: 'end_to_end', systems: ['bm25', 'hybrid'], rewrite: 'off' })
    expect(await screen.findByText(/Benchmark in progress/)).toBeTruthy() // the active panel at once
  }, 20_000)

  it('more options: the full form still reviews and confirms before starting', async () => {
    api.runs.mockResolvedValue([])
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: /More options/ }))
    fireEvent.click(await screen.findByRole('button', { name: /Start Benchmark/ }))
    expect(api.start).not.toHaveBeenCalled() // the first click only opens the confirmation
    expect(screen.getByText('Confirm this benchmark')).toBeTruthy()
    expect(screen.getByText(/runs 30 questions through both systems \(60 retrievals\)/)).toBeTruthy()
  }, 20_000)

  it('run: refuses datasets that failed validation', async () => {
    api.runs.mockResolvedValue([])
    api.datasets.mockResolvedValue([{ id: 'tmpl', valid: false, errors: ['placeholder passage id'], questions: 1 }])
    renderPage()
    expect(await screen.findByText(/No labelled dataset passed validation/)).toBeTruthy()
    expect((screen.getByRole('button', { name: /Run benchmark/ }) as HTMLButtonElement).disabled).toBe(true)
  }, 20_000)

  it('running: real progress, live provisional metrics, no final results, cancel', async () => {
    api.runs.mockResolvedValue([RUNNING])
    api.cancel.mockResolvedValue({ ...RUNNING, cancel_requested: true })
    renderPage()
    expect(await screen.findByRole('progressbar', { name: 'Benchmark progress' })).toBeTruthy()
    expect(screen.getByText('Question 8 of 30')).toBeTruthy()
    expect(screen.getByText('ChronoLegal retrieving')).toBeTruthy() // 15 done = q1-7 both + q8 BM25; q8 ChronoLegal is next
    expect(screen.getByText(/Live, provisional:/)).toBeTruthy()
    expect(screen.getAllByText('0.710').length).toBeGreaterThan(0) // live MRR as sent by the server
    expect(screen.queryByText(/Measured conclusion/)).toBeNull()
    expect(screen.queryByRole('button', { name: /Run benchmark/ })).toBeNull() // no second run
    fireEvent.click(screen.getByRole('button', { name: /Cancel run/ }))
    expect(api.cancel).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: /Stop the run/ }))
    await waitFor(() => expect(api.cancel).toHaveBeenCalledWith('run-2'))
  }, 20_000)

  it('finalizing: says so, without inventing progress', async () => {
    api.runs.mockResolvedValue([{ ...RUNNING, state: 'finalizing', progress: { ...RUNNING.progress, done: 60, questions_done: 30 } }])
    renderPage()
    expect(await screen.findByText('Writing results and re-checking the corpus')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Cancel run/ })).toBeNull()
  }, 20_000)

  it('failed: a run that fails while watched shows its error and labels partial metrics as partial', async () => {
    api.runs.mockResolvedValueOnce([RUNNING]).mockResolvedValue([{ ...RUNNING, state: 'failed', error: 'RuntimeError: model missing' }])
    renderPage()
    expect(await screen.findByText(/The latest run failed/, {}, { timeout: 6000 })).toBeTruthy()
    expect(screen.getByText('RuntimeError: model missing')).toBeTruthy()
    expect(screen.getByText(/Partial, not final results:/)).toBeTruthy()
  }, 20_000)

  it('completed: headline numbers, a plain table, details on demand, and a measured conclusion', async () => {
    api.runs.mockResolvedValue([COMPLETED])
    api.run.mockResolvedValue(COMPLETED)
    renderPage('/benchmarks?run=run-1')
    expect(await screen.findByText('ChronoLegal retrieved relevant passages better than BM25 on this dataset.')).toBeTruthy()
    // A. headline numbers
    expect(screen.getByText('Questions tested')).toBeTruthy()
    expect(screen.getAllByText('78%').length).toBeGreaterThan(0) // ChronoLegal Recall@10
    // B. plain table: Recall@5, Recall@10, MRR@10 and latency from the run
    const table = screen.getByRole('table', { name: /BM25 baseline compared with ChronoLegal/ })
    expect(within(table).getByText('Relevant passages in the top 5')).toBeTruthy()
    expect(within(table).getByText('Relevant passages retrieved')).toBeTruthy()
    expect(within(table).getByText('First relevant passage ranked early')).toBeTruthy()
    expect(within(table).getByText('66%')).toBeTruthy() // ChronoLegal Recall@5 0.663
    expect(within(table).getByText('0.811')).toBeTruthy() // ChronoLegal MRR@10
    expect(within(table).queryByText('Pending evaluation')).toBeNull()
    expect(screen.queryByText('0.663')).toBeNull() // technical metrics stay collapsed
    fireEvent.click(screen.getByRole('button', { name: /View technical details/ }))
    expect(screen.getByText('0.663')).toBeTruthy()
    expect(screen.getByText('p95 latency')).toBeTruthy()
    expect(await screen.findByText('What safeguards apply on arrest?')).toBeTruthy()
    // C. conclusion built from the run
    expect(screen.getByText(/ChronoLegal found more of the relevant passages in its top 10 \(78% vs 57%\)/)).toBeTruthy()
    expect(screen.getByText(/ChronoLegal is slower: median/)).toBeTruthy()
    expect(screen.getByText(/not evaluated for this run/)).toBeTruthy()
    expect(screen.getByRole('link', { name: /Presentation mode/ }).getAttribute('href')).toBe('/benchmarks/run-1/present')
  }, 20_000)

  it('completed: BM25 winning is reported as such', async () => {
    const bm25Wins = {
      ...COMPLETED,
      summary: {
        systems: [sys('bm25', 0.474, 0.569, 0.7, 9.3), sys('hybrid', 0.427, 0.445, 0.675, 202.7)],
        comparisons: COMPLETED.summary.comparisons.map((c) => ({ ...c, candidate_value: c.baseline_value - 0.05, difference_pp: -5, relative_change_pct: -7, better: 'bm25' })),
      },
    }
    api.runs.mockResolvedValue([bm25Wins])
    api.run.mockResolvedValue(bm25Wins)
    renderPage('/benchmarks?run=run-1')
    expect(await screen.findByText('BM25 retrieved relevant passages better than ChronoLegal on this dataset.')).toBeTruthy()
    expect(screen.queryByText(/ChronoLegal retrieved relevant passages better/)).toBeNull()
  }, 20_000)

  it('completed: a split result is called mixed, not a win', async () => {
    const mixed = {
      ...COMPLETED,
      summary: { ...COMPLETED.summary, comparisons: COMPLETED.summary.comparisons.map((c, i) => (i === 2 ? { ...c, better: 'bm25' } : c)) },
    }
    api.runs.mockResolvedValue([mixed])
    api.run.mockResolvedValue(mixed)
    renderPage('/benchmarks?run=run-1')
    expect(await screen.findByText('The result is mixed: each system did better on some measures.')).toBeTruthy()
  }, 20_000)

  it('a run that completes is shown without a page refresh', async () => {
    api.runs.mockResolvedValueOnce([RUNNING]).mockResolvedValue([{ ...COMPLETED, id: 'run-2' }])
    api.run.mockResolvedValue({ ...COMPLETED, id: 'run-2' })
    renderPage()
    expect(await screen.findByText('Question 8 of 30')).toBeTruthy()
    expect(await screen.findByText('ChronoLegal retrieved relevant passages better than BM25 on this dataset.', {}, { timeout: 6000 })).toBeTruthy()
    expect(api.run).toHaveBeenCalledWith('run-2')
  }, 20_000)

  it('hides run controls from users who may not run benchmarks', async () => {
    api.config.mockResolvedValue({ ...CONFIG, can_run: false, can_cancel: false })
    api.runs.mockResolvedValue([])
    renderPage()
    expect(await screen.findByText('No benchmark results yet')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Run benchmark/ })).toBeNull()
    expect(screen.getByText(/Only administrators can start a run/)).toBeTruthy()
  }, 20_000)
})

describe('BenchmarksPage judge-facing sections', () => {
  const OTHER = {
    ...COMPLETED, id: 'run-0', created_at: '2026-10-11T10:00:00Z',
    summary: { systems: [sys('bm25', 0.7, 0.8, 0.9, 9.3), sys('hybrid', 0.6, 0.7, 0.8, 202.7)], comparisons: [] },
  }

  it('shows advantages, charts and meaning for the selected run, and follows a run switch', async () => {
    api.runs.mockResolvedValue([COMPLETED, OTHER])
    api.run.mockImplementation(async (id: string) => (id === OTHER.id ? OTHER : COMPLETED))
    renderPage('/benchmarks?run=run-1')
    // run-1: ChronoLegal ahead on all three quality metrics, computed from its summary.
    expect(await screen.findByText('Where ChronoLegal Outperforms BM25')).toBeTruthy()
    const adv = screen.getByRole('list', { name: /ChronoLegal is better than BM25/ })
    expect(within(adv).getByText('+18.9 pp')).toBeTruthy() // 0.663 − 0.474
    expect(within(adv).getByText('+20.8 pp')).toBeTruthy() // 0.777 − 0.569
    expect(within(adv).getByText('+0.111')).toBeTruthy() // 0.811 − 0.7
    expect(screen.getByText('Graphical analysis')).toBeTruthy()
    expect(screen.getByText('What these results mean')).toBeTruthy()
    expect(screen.getByText(/BM25 remains faster for retrieval on this machine/)).toBeTruthy()
    // The full comparison stays on the page.
    expect(screen.getByText('Side-by-side results')).toBeTruthy()

    // Switch to run-0, where BM25 is ahead: no advantage is invented.
    fireEvent.click(screen.getByRole('button', { name: /View technical details/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'View' }))
    await waitFor(() => expect(screen.getByText(/not ahead of BM25 on any measured metric/)).toBeTruthy())
    expect(screen.queryByRole('list', { name: /ChronoLegal is better than BM25/ })).toBeNull()
    expect(screen.getByText(/BM25 retrieved a larger share of labelled relevant passages in the top 5/)).toBeTruthy()
    expect(screen.getAllByText('run-0').length).toBeGreaterThan(0)
    // The Recall@10 improvement follows the run: here BM25 is ahead, shown as a negative difference.
    expect(screen.getByTestId('recall10-improvement').textContent).toBe('−10.0 pp')
  }, 20_000)
})

describe('BenchmarksPage initial state', () => {
  it('opens clean: only the latest run’s stored metadata, no results until chosen', async () => {
    api.runs.mockResolvedValue([{ ...RUNNING, id: 'run-9', state: 'failed', error: 'old failure' }, COMPLETED])
    api.run.mockResolvedValue(COMPLETED)
    renderPage()
    expect(await screen.findByText('Latest completed run')).toBeTruthy()
    expect(screen.queryByText('Side-by-side results')).toBeNull()
    expect(screen.queryByText('Questions tested')).toBeNull()
    expect(screen.queryByText(/The latest run failed/)).toBeNull() // an old failure is not shown as current
    expect(screen.queryByText('old failure')).toBeNull()
    expect(api.run).not.toHaveBeenCalled() // no run's results were even requested
    expect(screen.getByRole('button', { name: /Run benchmark/ })).toBeTruthy()
    // Choosing it opens the full results.
    fireEvent.click(screen.getByRole('button', { name: /View full results/ }))
    expect(await screen.findByText('Side-by-side results')).toBeTruthy()
    expect(api.run).toHaveBeenCalledWith('run-1')
  }, 20_000)

  it('tells a non-administrator plainly, without a retry', async () => {
    const denied = { response: { status: 403, data: { detail: 'Admin access required' } } }
    api.config.mockRejectedValue(denied)
    api.runs.mockRejectedValue(denied)
    renderPage()
    expect(await screen.findByText('Benchmarks are for administrators')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Try Again' })).toBeNull()
  }, 20_000)

  it('a previous run is shown only when explicitly opened', async () => {
    api.runs.mockResolvedValue([COMPLETED])
    api.run.mockResolvedValue(COMPLETED)
    renderPage()
    fireEvent.click(await screen.findByText('Previous runs'))
    fireEvent.click(await screen.findByRole('button', { name: 'View' }))
    expect(await screen.findByText('Side-by-side results')).toBeTruthy()
    expect(api.run).toHaveBeenCalledWith('run-1')
  }, 20_000)
})

describe('Side-by-side Recall@10 Improvement row', () => {
  it('replaces the response-time row and shows both Recall@10 values with the pp difference', async () => {
    api.runs.mockResolvedValue([COMPLETED])
    api.run.mockResolvedValue(COMPLETED)
    renderPage('/benchmarks?run=run-1')
    const table = await screen.findByRole('table', { name: /BM25 baseline compared with ChronoLegal/ })
    const row = within(table).getByRole('row', { name: /Recall@10 Improvement/ })
    expect(within(row).getByText('57%')).toBeTruthy() // BM25 Recall@10 0.569
    expect(within(row).getByText('78%')).toBeTruthy() // ChronoLegal Recall@10 0.777
    expect(within(row).getByTestId('recall10-improvement').textContent).toBe('+20.8 pp') // 0.777 − 0.569
    expect(within(table).queryByText('Median response time')).toBeNull()
    expect(within(table).queryByText('Response time')).toBeNull()
    expect(screen.queryByText('Speed and relevance')).toBeNull() // section removed from the results
  }, 20_000)

  it('shows an unavailable state when a run lacks Recall@10', async () => {
    const missing = { ...COMPLETED, summary: { ...COMPLETED.summary,
      systems: COMPLETED.summary.systems.map((x) => (x.system === 'bm25' ? { ...x, 'recall@10': null } : x)) } }
    api.runs.mockResolvedValue([missing])
    api.run.mockResolvedValue(missing)
    renderPage('/benchmarks?run=run-1')
    const row = await screen.findByRole('row', { name: /Recall@10 Improvement/ })
    expect(within(row).getByText('Not available for this run')).toBeTruthy()
    expect(within(row).queryByTestId('recall10-improvement')).toBeNull()
  }, 20_000)
})
