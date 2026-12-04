// @vitest-environment jsdom
// Regression (REVIEW_FINDINGS C1): saved conversations come back without citation
// `rank` (the backend's conversation schema drops it), which left every [n] marker of a
// reloaded answer unlinked. The payload below has exactly the citation keys
// GET /chat/conversations/{id} returned on 2026-12-04.
import { afterEach, describe, expect, it, vi } from 'vitest'
import api, { chatApi } from './api'

afterEach(() => vi.restoreAllMocks())

const saved = (n: number) => ({
  case_id: 'c1', case_name: 'Rudul Sah v. State of Bihar and Another', chunk_id: `c1__chunk_${n}`,
  content: `passage ${n}`, similarity_score: 0.5, page_number: 2, court: 'Supreme Court of India', date: '1983-08-01',
})

describe('chatApi.getConversation', () => {
  it('numbers saved citations 1..k in stored order, matching the answer markers', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({
      data: { id: 'conv', messages: [
        { id: 'u', role: 'user', content: 'q', citations: null },
        { id: 'a', role: 'assistant', content: 'A [1]. B [3].', citations: [saved(9), saved(4), saved(12)] },
      ] },
    })
    const conv = await chatApi.getConversation('conv')
    const msgs = conv.messages ?? []
    expect(msgs[0].citations).toBeNull()
    expect(msgs[1].citations?.map((c) => [c.rank, c.chunk_id])).toEqual([[1, 'c1__chunk_9'], [2, 'c1__chunk_4'], [3, 'c1__chunk_12']])
  })

  it('keeps ranks the backend does send', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({
      data: { id: 'conv', messages: [{ id: 'a', role: 'assistant', content: 'x', citations: [{ ...saved(1), rank: 4 }, { ...saved(2), rank: 7 }] }] },
    })
    const conv = await chatApi.getConversation('conv')
    expect(conv.messages?.[0].citations?.map((c) => c.rank)).toEqual([4, 7])
  })
})
