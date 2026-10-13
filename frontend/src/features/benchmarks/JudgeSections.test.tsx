// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import type { BenchmarkRun, QuestionEvidence, SystemSummary } from './api'
import { AdvantagesSection } from './Advantages'
import { GraphicalAnalysis, LatencyTradeoffChart, QuestionOutcomeChart } from './GraphicalAnalysis'
import { ResultsMeaning } from './ResultsMeaning'

// Recharts needs real layout; in jsdom render chart containers and the
// value labels' data instead, so the tests can see what each chart plots.
vi.mock('recharts', async () => {
  const React = await import('react')
  const Pass = ({ children }: { children?: ReactNode }) => React.createElement('div', null, children)
  const Chart = ({ children, data }: { children?: ReactNode; data?: unknown[] }) =>
    React.createElement('div', { 'data-testid': 'chart', 'data-rows': JSON.stringify(data ?? []) }, children)
  const Nothing = () => null
  return {
    ResponsiveContainer: Pass, BarChart: Chart, Bar: Pass, CartesianGrid: Nothing, Cell: Nothing, LabelList: Nothing,
    Legend: Nothing, ReferenceLine: Nothing, Tooltip: Nothing, XAxis: Nothing, YAxis: Nothing,
  }
})
afterEach(cleanup)

type V = { r5: number | null; r10: number | null; mrr: number | null; med: number | null; p95: number | null }
const sys = (system: string, v: V): SystemSummary => ({
  system, questions: 30, 'recall@5': v.r5, 'recall@10': v.r10, 'mrr@10': v.mrr, 'questions_with_hit@10': null,
  candidate_recall: null, candidates_mean: null, latency_ms_mean: null, latency_ms_median: v.med, latency_ms_p95: v.p95, latency_ms_max: null,
})
const RUN_A = [sys('bm25', { r5: 0.475, r10: 0.546, mrr: 0.618, med: 72, p95: 92 }), sys('hybrid', { r5: 0.629, r10: 0.679, mrr: 0.811, med: 456, p95: 759 })]
const RUN_B = [sys('bm25', { r5: 0.6, r10: 0.7, mrr: 0.8, med: 50, p95: 60 }), sys('hybrid', { r5: 0.5, r10: 0.7, mrr: 0.7, med: 400, p95: 500 })]

const rowsOf = (el: HTMLElement) => JSON.parse(el.getAttribute('data-rows') ?? '[]')

describe('Where ChronoLegal Outperforms BM25', () => {
  it('lists only strict wins with both values, the gap and the relative change', () => {
    render(<AdvantagesSection systems={RUN_A} />)
    const list = screen.getByRole('list', { name: /ChronoLegal is better than BM25/ })
    expect(list.querySelectorAll('li')).toHaveLength(3)
    expect(screen.getByText('+15.4 pp')).toBeTruthy()
    expect(screen.getByText('+13.3 pp')).toBeTruthy()
    expect(screen.getByText('+0.193')).toBeTruthy()
    expect(screen.getByText('+32.4% relative to BM25')).toBeTruthy()
    expect(list.textContent).not.toMatch(/retrieval time/) // latency is not an advantage here
    expect(screen.getByText(/BM25 is better on: Median retrieval time/)).toBeTruthy()
  })
  it('shows a neutral message when ChronoLegal wins nothing', () => {
    render(<AdvantagesSection systems={RUN_B} />)
    expect(screen.queryByRole('list')).toBeNull()
    expect(screen.getByText(/not ahead of BM25 on any measured metric/)).toBeTruthy()
  })
})

describe('graphical analysis', () => {
  it('plots exactly the selected run’s values', () => {
    const { rerender } = render(<GraphicalAnalysis systems={RUN_A} questions={[]} datasetName="set" />)
    // No questions: chart C shows "cannot be computed", so three charts render.
    const [quality, improvement, latency] = screen.getAllByTestId('chart')
    expect(rowsOf(quality)).toEqual([
      { metric: 'Recall@5', bm25: 0.475, hybrid: 0.629 }, { metric: 'Recall@10', bm25: 0.546, hybrid: 0.679 }, { metric: 'MRR@10', bm25: 0.618, hybrid: 0.811 },
    ])
    expect(rowsOf(improvement).map((r: { text: string }) => r.text)).toEqual(['+15.4 pp', '+13.3 pp', '+0.193'])
    expect(rowsOf(latency)).toEqual([{ stat: 'Median', bm25: 72, hybrid: 456 }, { stat: 'p95', bm25: 92, hybrid: 759 }])
    // Another run: the charts follow it.
    rerender(<GraphicalAnalysis systems={RUN_B} questions={[]} datasetName="set" />)
    const [q2, i2] = screen.getAllByTestId('chart')
    expect(rowsOf(q2)[0]).toEqual({ metric: 'Recall@5', bm25: 0.6, hybrid: 0.5 })
    expect(rowsOf(i2).map((r: { text: string }) => r.text)).toEqual(['−10.0 pp', '±0.0 pp', '−0.100'])
  })
  it('says a chart cannot be computed instead of drawing zeros', () => {
    const empty = [sys('bm25', { r5: null, r10: null, mrr: null, med: null, p95: null }), sys('hybrid', { r5: null, r10: null, mrr: null, med: null, p95: null })]
    render(<GraphicalAnalysis systems={empty} questions={undefined} datasetName="set" />)
    expect(screen.getByText(/retrieval-quality chart cannot be computed/)).toBeTruthy()
    expect(screen.getByText(/improvement chart cannot be computed/)).toBeTruthy()
    expect(screen.getByText(/per-question chart cannot be computed/)).toBeTruthy()
    expect(screen.getByText(/latency chart cannot be computed/)).toBeTruthy()
    expect(screen.queryAllByTestId('chart')).toHaveLength(0)
  })
  it('latency: linear, lower is better, retrieval only, and states BM25’s speed advantage', () => {
    render(<LatencyTradeoffChart systems={RUN_A} />)
    expect(screen.getByText(/Lower is better\. Linear scale from 0/)).toBeTruthy()
    expect(screen.getByText(/answer generation is not\s+included/)).toBeTruthy()
    expect(screen.getByText(/BM25 is 6\.3× faster at the median/)).toBeTruthy()
  })
  it('per-question chart: categories from the results, with count and dataset', () => {
    const q = (b: number, h: number) => ({ systems: [{ system: 'bm25', metrics: { 'recall@10': b, 'rr@10': b } }, { system: 'hybrid', metrics: { 'recall@10': h, 'rr@10': h } }] }) as unknown as QuestionEvidence
    render(<QuestionOutcomeChart questions={[q(0, 1), q(1, 0), q(1, 1), q(0, 0), q(0, 0.5)]} datasetName="team-questions" />)
    expect(rowsOf(screen.getByTestId('chart')).map((r: { label: string; n: number }) => [r.label, r.n])).toEqual([
      ['ChronoLegal wins', 2], ['BM25 wins', 1], ['Ties', 1], ['Both missed', 1],
    ])
    expect(screen.getByText('team-questions')).toBeTruthy()
    expect(screen.getByText('5')).toBeTruthy()
  })
  it('per-question chart: loading and error states', () => {
    const onRetry = vi.fn()
    const { rerender } = render(<QuestionOutcomeChart loading />)
    expect(screen.queryByTestId('chart')).toBeNull()
    rerender(<QuestionOutcomeChart error onRetry={onRetry} />)
    expect(screen.getByText("Couldn't load the per-question results.")).toBeTruthy()
  })
})

describe('What these results mean', () => {
  const run = (systems: SystemSummary[], answer_quality?: BenchmarkRun['answer_quality']): BenchmarkRun => ({
    id: 'run-xyz', state: 'completed', source: 'app', created_at: null, progress: { done: 60, total: 60 },
    request: { dataset_id: 'set1', experiment: 'end_to_end', rewrite: 'off' } as BenchmarkRun['request'], error: null,
    summary: { systems, comparisons: [] } as unknown as BenchmarkRun['summary'],
    config: { dataset: { name: 'team-questions', version: '2', sha256: 'd'.repeat(64), questions: 30 },
      corpus: { collection: 'c', passages: 1311, judgments: {}, sha256: '9ceda6227f8b02c6' + '0'.repeat(48) } },
    answer_quality,
  })
  it('generates statements from the run and shows what they apply to', () => {
    render(<ResultsMeaning run={run(RUN_A)} />)
    expect(screen.getByText(/ChronoLegal ranked relevant passages earlier/)).toBeTruthy()
    expect(screen.getByText(/BM25 remains faster for retrieval on this machine/)).toBeTruthy()
    expect(screen.getByText('team-questions · version 2')).toBeTruthy()
    expect(screen.getByText('1311 passages', { exact: false })).toBeTruthy()
    expect(screen.getByText('9ceda6227f8b…')).toBeTruthy()
    expect(screen.getByText('run-xyz')).toBeTruthy()
    expect(screen.getByText(/not to every legal research query/)).toBeTruthy()
    expect(screen.getByText(/evaluates retrieval quality only/)).toBeTruthy() // answer quality pending
  })
  it('omits claims the run does not support', () => {
    render(<ResultsMeaning run={run(RUN_B)} />)
    expect(screen.queryByText(/ChronoLegal retrieved a larger share/)).toBeNull()
    expect(screen.getByText(/BM25 retrieved a larger share of labelled relevant passages in the top 5/)).toBeTruthy()
    expect(screen.getByText(/Both systems measured the same Recall@10/)).toBeTruthy()
  })
})
