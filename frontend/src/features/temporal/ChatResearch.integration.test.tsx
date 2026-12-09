// @vitest-environment jsdom
// Research Chat end to end in the page with REAL backend records (temporal
// answer + claim verification exported from the backend): the SSE stream as
// the backend sends it, the verified answer replacing the draft, "【n】"
// citation markers rendered as [n], and both panels surviving a reload from
// the saved conversation (message.analysis). Only fetch/the API are mocked.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import temporal from './__fixtures__/rudul_temporal_answer.json'
import verification from './__fixtures__/rudul_verification.json'

const api = vi.hoisted(() => ({ getConversation: vi.fn(), getConversations: vi.fn() }))
vi.mock('@/services/api', () => ({
  BASE_URL: '/api/v1',
  casesApi: { getSummary: vi.fn() },
  chatApi: { getConversations: api.getConversations, getConversation: api.getConversation, deleteConversation: vi.fn() },
  feedbackApi: { submit: vi.fn() },
}))

const citation = { rank: 1, case_id: temporal.case_id, case_name: temporal.case_name,
  chunk_id: `${temporal.case_id}__chunk_9`, content: 'acquitted … released …', similarity_score: 0.9 }

const savedMessages = (id: string, withAnalysis: boolean) => ({
  id, title: 'q', messages: [
    { id: 'u', conversation_id: id, role: 'user', content: temporal.question, citations: null, token_count: null, latency_ms: null, created_at: '2026-12-01' },
    { id: 'a', conversation_id: id, role: 'assistant', content: verification.verified_answer, citations: [citation],
      token_count: null, latency_ms: null, created_at: '2026-12-01',
      analysis: withAnalysis ? { temporal, verification } : null },
  ],
})

async function renderChat(url: string) {
  const { default: ChatPage } = await import('@/pages/ChatPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}>
        <Routes><Route path="/chat" element={<ChatPage />} /><Route path="/chat/:conversationId" element={<ChatPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeAll(async () => { await import('@/pages/ChatPage') }, 30_000)
beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
  api.getConversations.mockReset().mockResolvedValue([])
  api.getConversation.mockReset().mockImplementation(async (id: string) => savedMessages(id, true))
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Research Chat with temporal reasoning and claim verification', () => {
  it('streams the answer, then shows the verified answer, the claim check and the temporal card', async () => {
    let release!: () => void
    const held = new Promise<void>((r) => { release = r })
    const events = [
      { type: 'status', content: 'retrieving' },
      { type: 'citation', citations: [citation] },
      { type: 'temporal', temporal },
      { type: 'status', content: 'generating' },
      { type: 'text', content: verification.original_answer },
      { type: 'status', content: 'verifying' },
      { type: 'verification', verification },
    ]
    const enc = new TextEncoder()
    const parts = events.map((e) => enc.encode(`data: ${JSON.stringify(e)}\n\n`))
    let i = 0
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, body: { getReader: () => ({
      read: async () => {
        if (i < parts.length) return { done: false, value: parts[i++] }
        await held
        return { done: true, value: undefined }
      },
    }) } })))
    await renderChat('/chat')
    const box = await screen.findByRole('textbox', undefined, { timeout: 10_000 })
    await waitFor(() => expect((box as HTMLTextAreaElement).disabled).toBe(false))
    fireEvent.change(box, { target: { value: temporal.question } })
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Send question' })) })

    // Verification is collapsed by default; open it from beneath the answer.
    const toggle = await screen.findByRole('button', { name: 'Show verification' })
    expect(screen.queryByTestId('verification-summary')).toBeNull()
    // The verified answer replaced the streamed draft: the fabricated claim is gone from the body.
    const article = screen.getByRole('article', { name: 'Answer' })
    expect(within(article).queryByText(/compensation of Rs\. 5 lakhs/)).toBeNull()
    fireEvent.click(toggle)
    const summary = screen.getByTestId('verification-summary')
    // "【1】" from the model becomes an interactive citation chip for source 1.
    expect(document.body.textContent).not.toContain('【1】')
    expect(within(article).getAllByRole('button', { name: /^Source 1:/ }).length).toBeGreaterThan(0)
    // No verification text inside the answer body.
    expect(article.textContent).not.toMatch(/only partly supported|Evidence check:/)
    expect(summary.textContent).toMatch(/3 of 4\s*claims supported/)
    expect(within(article).getByTestId('removed-claims').textContent).toMatch(/1 unsupported claim was removed/)
    expect(summary.textContent).toContain('computed duration matches the evidence dates')
    expect(within(article).getByText('Temporal')).toBeTruthy()
    release()
  })

  it('shows both panels again after a reload, from the saved message', async () => {
    await renderChat('/chat/conv-1')
    fireEvent.click(await screen.findByRole('button', { name: 'Show verification' }, { timeout: 10_000 }))
    const summary = screen.getByTestId('verification-summary')
    expect(summary.textContent).toMatch(/3 of 4\s*claims supported/)
    expect(screen.getByText('Temporal')).toBeTruthy()
    const link = screen.getByRole('link', { name: /View in graph/ }) as HTMLAnchorElement
    expect(link.getAttribute('href')).toBe(`/cases/${temporal.case_id}?tab=events&highlight=${temporal.events.map((e: { event_id: string }) => e.event_id).join(',')}`)
  })

  it('old messages saved without analysis still render normally', async () => {
    api.getConversation.mockImplementation(async (id: string) => savedMessages(id, false))
    await renderChat('/chat/conv-2')
    await screen.findByText(/That is a period of 5,248 days/, undefined, { timeout: 10_000 })
    expect(screen.queryByTestId('verification-summary')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Show verification' })).toBeNull()
    expect(screen.queryByRole('link', { name: /View in graph/ })).toBeNull()
  })
})

