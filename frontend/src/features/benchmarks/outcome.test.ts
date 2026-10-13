import { describe, expect, it } from 'vitest'
import type { QuestionEvidence } from './api'
import { questionTally } from './conclusion'
import { outcome } from './QuestionEvidence'

const sys = (system: string, r10?: number, rr?: number) => ({
  system, metrics: r10 === undefined ? {} : { 'recall@10': r10, 'rr@10': rr ?? 0 },
})
const q = (...systems: ReturnType<typeof sys>[]) => ({ systems }) as unknown as QuestionEvidence

describe('per-question outcome with missing results', () => {
  it('a missing system is incomplete, never a score of 0', () => {
    expect(outcome(q(sys('bm25', 0.5, 1)))).toBe('incomplete')
    expect(outcome(q(sys('hybrid', 0, 0)))).toBe('incomplete')
  })
  it('a result without the metric is incomplete', () => {
    expect(outcome(q(sys('bm25', 0.5, 1), sys('hybrid')))).toBe('incomplete')
  })
  it('both systems scoring zero is a genuine miss', () => {
    expect(outcome(q(sys('bm25', 0, 0), sys('hybrid', 0, 0)))).toBe('missed')
  })
  it('the tally keeps incomplete questions out of wins, ties and misses', () => {
    const t = questionTally([
      q(sys('bm25', 0.5, 1), sys('hybrid', 1, 1)),
      q(sys('bm25', 1, 1), sys('hybrid', 1, 1)),
      q(sys('bm25', 1, 1)),
    ])
    expect(t).toEqual({ chronolegal: 1, bm25: 0, equal: 1, missed: 0, incomplete: 1 })
  })
})
