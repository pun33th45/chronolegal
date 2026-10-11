import { describe, expect, it } from 'vitest'
import { RELEVANCE_CUTOFFS, relevanceBand } from './relevance'

describe('relevanceBand', () => {
  it('maps the reranker score onto High / Medium / Low at the cut-offs', () => {
    expect(relevanceBand(0.97)).toBe('High')
    expect(relevanceBand(RELEVANCE_CUTOFFS.high)).toBe('High')
    expect(relevanceBand(0.79)).toBe('Medium')
    expect(relevanceBand(RELEVANCE_CUTOFFS.medium)).toBe('Medium')
    expect(relevanceBand(0.19)).toBe('Low')
    expect(relevanceBand(0)).toBe('Low')
  })

  it('shows no band when the API sends no relevance score', () => {
    expect(relevanceBand(undefined)).toBeNull()
    expect(relevanceBand(null)).toBeNull()
  })
})
