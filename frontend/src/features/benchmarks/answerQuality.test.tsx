// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { answerMeasures, answerSentences, answerStatus, rate, type AnswerQuality, type AnswerSystemStats } from './answerQuality'
import { AnswerQualityTable, CodeVersionNote, MeasurementStatus } from './Measurements'
import type { BenchmarkRun } from './api'

afterEach(cleanup)

const stats = (over: Partial<AnswerSystemStats> = {}): AnswerSystemStats => ({
  answers: 12, correct: 4, partially_correct: 4, incorrect: 2, abstained: 2, failed: 0,
  required_points_covered: 20, required_points_total: 40, citations_total: 30, citations_supported: 24,
  citations_partially_supported: 3, citations_unsupported: 3, citations_invalid: 0, claims_total: 50, claims_supported: 45,
  abstained_with_sufficient_evidence: 1, ...over,
})
const evaluated = (bm25: Partial<AnswerSystemStats>, hybrid: Partial<AnswerSystemStats>, questions = 12): AnswerQuality => ({
  status: 'evaluated', label: 'AI-graded (blind), human review pending', sample: { questions, selection: 'first 3 per judgment' },
  systems: { bm25: stats(bm25), hybrid: stats(hybrid) }, human_review: 'pending',
})

describe('answer-quality status', () => {
  it('missing evaluation is pending, never evaluated', () => {
    expect(answerStatus(undefined)).toBe('pending')
    expect(answerStatus(null)).toBe('pending')
    expect(answerStatus({ status: 'pending', reason: 'not run' })).toBe('pending')
  })
  it('a tiny sample is insufficient data even if the file says evaluated', () => {
    expect(answerStatus(evaluated({}, {}, 3))).toBe('insufficient_data')
    expect(answerStatus(evaluated({}, {}, 12))).toBe('evaluated')
  })
  it('an evaluation missing a system is failed', () => {
    expect(answerStatus({ status: 'evaluated', sample: { questions: 12 }, systems: { bm25: stats() } })).toBe('failed')
  })
})

describe('answer measures', () => {
  it('a rate with no denominator is not measurable, not zero', () => {
    expect(rate(0, 0)).toBeNull()
    const m = answerMeasures(evaluated({ citations_total: 0, citations_supported: 0 }, {}))
    expect(m.find((x) => x.key === 'citations')?.bm25).toBeNull()
    expect(m.find((x) => x.key === 'citations')?.better).toBeNull()
  })
  it('the better system comes from the numbers — BM25 can win', () => {
    const m = answerMeasures(evaluated({ correct: 6 }, { correct: 3 }))
    expect(m.find((x) => x.key === 'correct')?.better).toBe('bm25')
    expect(m.find((x) => x.key === 'abstained')?.better).toBeNull() // abstentions are reported, not ranked
  })
  it('the conclusion lists losses as well as wins', () => {
    const s = answerSentences(evaluated({ correct: 6, claims_supported: 40 }, { correct: 3, claims_supported: 48 }))
    expect(s.bm25.some((x) => x.includes('answer correctness'))).toBe(true)
    expect(s.chronolegal.some((x) => x.includes('evidence faithfulness'))).toBe(true)
    expect(s.notes.some((x) => x.startsWith('Abstentions'))).toBe(true)
  })
  it('nothing is concluded from a pending evaluation', () => {
    expect(answerSentences({ status: 'pending' })).toEqual({ chronolegal: [], bm25: [], notes: [] })
  })
})

const run = (over: Partial<BenchmarkRun> = {}): BenchmarkRun => ({
  id: 'r1', state: 'completed', source: 'cli', created_at: null, progress: { done: 60, total: 60 },
  request: { dataset_id: 'set', experiment: 'end_to_end', rewrite: 'off' } as BenchmarkRun['request'], error: null,
  summary: { systems: [
    { system: 'bm25', questions: 30, 'recall@5': 0.4, 'recall@10': 0.5, 'mrr@10': 0.7, 'questions_with_hit@10': 20, candidate_recall: 1, candidates_mean: 1311, latency_ms_mean: 60, latency_ms_median: 55, latency_ms_p95: 70, latency_ms_max: 80 },
    { system: 'hybrid', questions: 30, 'recall@5': 0.5, 'recall@10': 0.6, 'mrr@10': 0.8, 'questions_with_hit@10': 25, candidate_recall: 0.6, candidates_mean: 20, latency_ms_mean: 420, latency_ms_median: 418, latency_ms_p95: 600, latency_ms_max: 700 },
  ], comparisons: [] } as unknown as BenchmarkRun['summary'],
  ...over,
})

describe('dashboard rendering', () => {
  it('shows pending answer and citation quality without any score', () => {
    render(<MeasurementStatus run={run({ answer_quality: { status: 'pending', reason: 'No answer-quality evaluation has been run for this retrieval run.' } })} />)
    expect(screen.getAllByText('Pending evaluation')).toHaveLength(2)
    expect(screen.getAllByText('Evaluated')).toHaveLength(2) // retrieval and latency
    cleanup()
    render(<AnswerQualityTable aq={{ status: 'pending', reason: 'No answer-quality evaluation has been run for this retrieval run.' }} />)
    expect(screen.queryByText(/%/)).toBeNull()
  })
  it('an older backend without answer_quality is pending, not zero', () => {
    render(<AnswerQualityTable aq={undefined} />)
    expect(screen.getByText('Pending evaluation')).toBeTruthy()
    expect(screen.queryByText(/0%/)).toBeNull()
  })
  it('renders measured answer results with sample size and status', () => {
    render(<AnswerQualityTable aq={evaluated({ correct: 3 }, { correct: 6 })} />)
    expect(screen.getByText('Evaluated')).toBeTruthy()
    expect(screen.getByText(/12 questions/)).toBeTruthy()
    expect(screen.getByText('6 of 12')).toBeTruthy()
  })
  it('warns when the run used older code than the files on disk', () => {
    render(<CodeVersionNote run={run({ config: { code: { process_started: 'x', files: {}, modified_after_process_start: ['app/services/ai/lexical_index.py'], code_matches_disk: false } } })} />)
    expect(screen.getByRole('note').textContent).toContain('lexical_index.py')
    cleanup()
    render(<CodeVersionNote run={run()} />)
    expect(screen.getByText(/did not record which retrieval code/)).toBeTruthy()
  })
})

describe('pointer to evaluated runs', () => {
  it('a pending run lists runs that have an evaluation, without copying their scores', () => {
    const onSelect = vi.fn()
    const other = { ...run(), id: 'set_v2--exp_A', dataset: { name: 'team-questions', version: '2', sha256: 'x', questions: 30 } } as BenchmarkRun
    render(<AnswerQualityTable aq={{ status: 'pending', reason: 'No answer-quality evaluation has been run for this retrieval run.' }}
      evaluatedRuns={[other]} onSelectRun={onSelect} />)
    expect(screen.getByText('Pending evaluation')).toBeTruthy()
    expect(screen.getByText('set_v2--exp_A')).toBeTruthy()
    expect(screen.queryByText(/%/)).toBeNull() // no score shown for the pending run
    fireEvent.click(screen.getByRole('button', { name: 'View this run' }))
    expect(onSelect).toHaveBeenCalledWith('set_v2--exp_A')
  })
})
