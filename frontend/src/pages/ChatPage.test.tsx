// @vitest-environment jsdom
// Case-scoped research ("Research in Chat" from a judgment page): the case id
// from the URL is validated, shown, sent on every turn, and kept in the URL
// across follow-ups, refreshes and "New Research". Mocked API and stream only.
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const CASE = 'upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_631c2d20'
const OTHER = 'upload_other-judgment'
const NAME = 'Rudul Sah v. State of Bihar and Another'

const api = vi.hoisted(() => ({
  getSummary: vi.fn(),
  getConversations: vi.fn(),
  getConversation: vi.fn(),
  feedback: vi.fn(),
  refreshSession: vi.fn(),
  getPassage: vi.fn(),
  listCases: vi.fn(),
}))
vi.mock('@/services/api', () => ({
  BASE_URL: '/api/v1',
  casesApi: { getSummary: api.getSummary, getPassage: api.getPassage, list: api.listCases },
  chatApi: { getConversations: api.getConversations, getConversation: api.getConversation, deleteConversation: vi.fn() },
  feedbackApi: { submit: api.feedback },
  refreshSession: api.refreshSession,
}))

const summary = (case_id: string, case_name: string, chunk_count = 40) => ({
  id: 'x', case_id, case_name, court: 'Supreme Court of India', judges: null, judgment_date: '1983-08-01', acts: null,
  decision_type: null, summary: null, citation_count: 0, chunk_count, is_embedded: true, source_file: null, created_at: '2026-10-01',
})

const citation = { rank: 1, case_id: CASE, case_name: NAME, chunk_id: `${CASE}__chunk_3`, content: 'The State must pay compensation…',
  similarity_score: 0.91, source_type: 'user_upload' }

/** A fake SSE response; `hold` keeps the stream open until released. */
function sse(events: object[], hold?: Promise<void>) {
  const enc = new TextEncoder()
  const parts = events.map((e) => enc.encode(`data: ${JSON.stringify(e)}\n\n`))
  let i = 0
  return {
    ok: true,
    status: 200,
    body: {
      getReader: () => ({
        read: async () => {
          if (i < parts.length) return { done: false, value: parts[i++] }
          if (hold) await hold
          return { done: true, value: undefined }
        },
      }),
    },
  }
}
const answer = (convId = 'conv-1') => [
  { type: 'status', content: 'retrieving' },
  { type: 'citation', citations: [citation] },
  { type: 'text', content: 'The court awarded compensation [1].' },
  { type: 'done', conversation_id: convId },
]

let fetchMock: ReturnType<typeof vi.fn>
const bodies = () => fetchMock.mock.calls.map((c) => JSON.parse((c[1] as RequestInit).body as string))

function Where() {
  const loc = useLocation()
  return <output data-testid="location">{loc.pathname + loc.search}</output>
}

async function renderChat(url: string) {
  const { default: ChatPage } = await import('./ChatPage')
  const page = <><ChatPage /><Where /></>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/chat" element={page} />
          <Route path="/chat/:conversationId" element={page} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
const location = () => screen.getByTestId('location').textContent ?? ''
const box = () => screen.getByRole('textbox') as HTMLTextAreaElement

async function ask(text: string) {
  await waitFor(() => expect(box().disabled).toBe(false))
  fireEvent.change(box(), { target: { value: text } })
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Send question' })) })
}

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
  api.getSummary.mockReset().mockImplementation(async (id: string) =>
    id === CASE ? summary(CASE, NAME) : id === OTHER ? summary(OTHER, 'Other Party v. Union of India') : Promise.reject({ response: { status: 404 } }))
  api.getConversations.mockReset().mockResolvedValue([])
  api.getConversation.mockReset().mockImplementation(async (id: string) => ({
    id, title: 'q', messages: [
      { id: 'm1', conversation_id: id, role: 'user', content: 'What compensation was awarded?', citations: null, token_count: null, latency_ms: null, created_at: '2026-10-26' },
      { id: 'm2', conversation_id: id, role: 'assistant', content: 'The court awarded compensation [1].', citations: [citation], token_count: null, latency_ms: null, created_at: '2026-10-26' },
    ],
  }))
  api.feedback.mockReset().mockResolvedValue({})
  api.refreshSession.mockReset().mockResolvedValue(null)
  api.getPassage.mockReset().mockRejectedValue({ response: { status: 404 } }) // falls back to the citation preview
  api.listCases.mockReset().mockResolvedValue([summary(CASE, NAME), summary(OTHER, 'Other Party v. Union of India')])
  fetchMock = vi.fn(async () => sse(answer()))
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./ChatPage')
}, 30_000)

describe('ChatPage research scope', () => {
  it('reads the case from the URL, loads the judgment and shows an unambiguous scope', async () => {
    await renderChat(`/chat?case=${CASE}&name=${encodeURIComponent('Rudul Sah')}`)
    const bar = screen.getByRole('status', { name: 'Research scope' })
    expect(bar.textContent).toMatch(/Case-scoped research/i)
    expect(bar.textContent).toMatch(/Loading the selected judgment/)
    expect(box().disabled).toBe(true) // not ready until the judgment is confirmed
    await waitFor(() => expect(bar.textContent).toContain(NAME)) // the real name, not the URL label
    expect(api.getSummary).toHaveBeenCalledWith(CASE)
    expect(box().placeholder).toBe(`Ask about ${NAME}…`)
    expect(screen.getByRole('link', { name: /View judgment/ }).getAttribute('href')).toBe(`/cases/${CASE}`)
    expect(screen.getByText('Summarize the court’s decision.')).toBeTruthy()
    expect(screen.queryByText('Explain Article 21 of the Indian Constitution.')).toBeNull()
  }, 20_000)

  it('sends the case id on every turn and keeps it in the URL after the first answer', async () => {
    await renderChat(`/chat?case=${CASE}&name=${encodeURIComponent(NAME)}`)
    await ask('What compensation was awarded?')
    await waitFor(() => expect(location()).toBe(`/chat/conv-1?case=${CASE}&name=${encodeURIComponent(NAME).replace(/%20/g, '+')}`))
    await ask('Who was held liable?')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(bodies().map((b) => b.filters)).toEqual([{ case_id: CASE }, { case_id: CASE }])
    expect(bodies()[1].conversation_id).toBe('conv-1')
  }, 20_000)

  it('keeps the scope after a refresh of a conversation URL', async () => {
    await renderChat(`/chat/conv-1?case=${CASE}`) // a fresh page load, no name in the URL
    await waitFor(() => expect(screen.getByRole('status', { name: 'Research scope' }).textContent).toContain(NAME))
    await ask('Who was held liable?')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(bodies()[0]).toMatchObject({ conversation_id: 'conv-1', filters: { case_id: CASE } })
  }, 20_000)

  it('"New Research" starts a new conversation in the same scope', async () => {
    await renderChat(`/chat/conv-1?case=${CASE}`)
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: /New Research/ })) })
    expect(location()).toBe(`/chat?case=${CASE}`)
    await ask('Summarize the court’s decision.')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(bodies()[0]).toMatchObject({ conversation_id: null, filters: { case_id: CASE } })
  }, 20_000)

  it('"Exit case research" is the only way out of the scope, and then says Global research', async () => {
    await renderChat(`/chat?case=${CASE}`)
    await waitFor(() => expect(box().disabled).toBe(false))
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: /Exit case research/ })) })
    expect(location()).toBe('/chat')
    expect(screen.getByRole('status', { name: 'Research scope' }).textContent).toMatch(/Global research/i)
    await ask('Explain Article 21.')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(bodies()[0].filters).toBeUndefined()
  }, 20_000)

  it('a different case id gives a different scope', async () => {
    await renderChat(`/chat?case=${OTHER}`)
    await waitFor(() => expect(screen.getByRole('status', { name: 'Research scope' }).textContent).toContain('Other Party v. Union of India'))
    await ask('What was held?')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(bodies()[0].filters).toEqual({ case_id: OTHER })
  }, 20_000)

  it('no case id means explicit global research', async () => {
    await renderChat('/chat')
    expect(screen.getByRole('status', { name: 'Research scope' }).textContent).toMatch(/Global research.*all indexed judgments/i)
    expect(api.getSummary).not.toHaveBeenCalled()
    await ask('Explain Article 21.')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(bodies()[0].filters).toBeUndefined()
  }, 20_000)

  it.each([
    ['an unknown judgment', `/chat?case=upload_missing&name=Ghost`, /could not be found/],
    ['a malformed case id', `/chat?case=${encodeURIComponent('../../x')}`, /does not name a valid judgment/],
    ['a judgment with nothing indexed', `/chat?case=upload_empty`, /no indexed passages/],
  ])('%s shows an error and never searches', async (_label, url, message) => {
    api.getSummary.mockImplementation(async (id: string) =>
      id === 'upload_empty' ? summary(id, 'Empty v. Case', 0) : Promise.reject({ response: { status: 404 } }))
    await renderChat(url)
    const alert = await screen.findByRole('alert', { name: 'Research scope' })
    expect(alert.textContent).toMatch(message)
    expect(box().disabled).toBe(true)
    expect(screen.queryByText('Explain Article 21 of the Indian Constitution.')).toBeNull() // no global starters
    fireEvent.change(box(), { target: { value: 'anything' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(fetchMock).not.toHaveBeenCalled()
  }, 20_000)

  it('shows the server’s refusal of a scoped request instead of an answer', async () => {
    fetchMock.mockResolvedValueOnce({ ok: false, status: 404, json: async () => ({ detail: 'The selected judgment was not found, so case-scoped research cannot run.' }) })
    await renderChat(`/chat?case=${CASE}`)
    await ask('What was held?')
    expect(await screen.findByText(/case-scoped research cannot run/)).toBeTruthy()
    expect(api.getConversation).not.toHaveBeenCalled()
  }, 20_000)

  it('ignores a second submit while a question is in flight', async () => {
    let release!: () => void
    fetchMock.mockImplementation(async () => sse(answer(), new Promise<void>((r) => { release = r })))
    await renderChat(`/chat?case=${CASE}`)
    await ask('First question')
    fireEvent.change(box(), { target: { value: 'Second question' } })
    fireEvent.keyDown(box(), { key: 'Enter' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    await act(async () => { release() })
  }, 20_000)

  it('streams the answer with its citations, then shows the saved message', async () => {
    let release!: () => void
    fetchMock.mockImplementation(async () => sse(answer(), new Promise<void>((r) => { release = r })))
    await renderChat(`/chat?case=${CASE}`)
    await ask('What compensation was awarded?')
    expect(await screen.findByText(/The court awarded compensation/)).toBeTruthy() // mid-stream
    expect(screen.getByText('Retrieved passages')).toBeTruthy()
    await act(async () => { release() })
    await waitFor(() => expect(api.getConversation).toHaveBeenCalledWith('conv-1'))
    expect(await screen.findByRole('article', { name: 'Answer' })).toBeTruthy() // the persisted assistant message
    expect(screen.getByText('Retrieved passages')).toBeTruthy()
  }, 20_000)
})

describe('ChatPage requests and feedback (frontend QA fixes)', () => {
  it('loads a new conversation by its id, never as /chat/conversations/null', async () => {
    await renderChat('/chat')
    await ask('What compensation was awarded?')
    await waitFor(() => expect(api.getConversation).toHaveBeenCalledWith('conv-1'))
    expect(await screen.findByRole('article', { name: 'Answer' })).toBeTruthy()
    const ids = api.getConversation.mock.calls.map((c) => c[0])
    expect(ids.every((id) => typeof id === 'string' && id !== 'null')).toBe(true)
  }, 20_000)

  it('feedback sends the question the answer responds to, not the answer text', async () => {
    await renderChat('/chat/conv-1')
    await screen.findByRole('article', { name: 'Answer' })
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Helpful answer' })) })
    expect(api.feedback).toHaveBeenCalledWith({ query: 'What compensation was awarded?', message_id: 'm2', is_helpful: true })
    expect(screen.getByRole('button', { name: 'Helpful answer' }).getAttribute('aria-pressed')).toBe('true')
  }, 20_000)

  it('a failed feedback submission is undone, not silently kept', async () => {
    api.feedback.mockRejectedValueOnce(new Error('network'))
    await renderChat('/chat/conv-1')
    await screen.findByRole('article', { name: 'Answer' })
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Unhelpful answer' })) })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Unhelpful answer' }).getAttribute('aria-pressed')).toBe('false'))
  }, 20_000)

  it('shows a validation error list as readable text, not [object Object]', async () => {
    fetchMock.mockResolvedValueOnce({ ok: false, status: 422, json: async () => ({ detail: [{ loc: ['body', 'message'], msg: 'String should have at most 2000 characters' }] }) })
    await renderChat('/chat')
    await ask('A question')
    expect(await screen.findByText('String should have at most 2000 characters')).toBeTruthy()
    expect(screen.queryByText(/object Object/)).toBeNull()
  }, 20_000)

  it('renews an expired session once and retries the question', async () => {
    fetchMock.mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({ detail: 'Could not validate credentials' }) })
    api.refreshSession.mockResolvedValueOnce('renewed-token')
    await renderChat('/chat')
    await ask('What compensation was awarded?')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(api.refreshSession).toHaveBeenCalledTimes(1)
    const auth = (fetchMock.mock.calls[1][1] as RequestInit).headers as Record<string, string>
    expect(auth.Authorization).toBe('Bearer renewed-token')
    expect(await screen.findByRole('article', { name: 'Answer' })).toBeTruthy()
  }, 20_000)

  it('asks the user to sign in again when the session cannot be renewed', async () => {
    fetchMock.mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({ detail: 'Could not validate credentials' }) })
    await renderChat('/chat')
    await ask('What compensation was awarded?')
    expect(await screen.findByText('Your session has expired. Please sign in again.')).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  }, 20_000)
})

describe('ChatPage evidence pane (desktop, A10) and chips while streaming', () => {
  const realMatchMedia = window.matchMedia
  beforeEach(() => {
    // A 1440 px desktop: the side pane (>= 1024 px), but no room to show it empty (< 1600 px).
    window.matchMedia = ((q: string) => ({
      matches: q.includes('min-width: 1024px'), media: q, addEventListener: () => {}, removeEventListener: () => {},
    })) as unknown as typeof window.matchMedia
    // jsdom has no ResizeObserver (the desktop layout measures the answer's timeline).
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })
  afterEach(() => { window.matchMedia = realMatchMedia })

  const chip = () => screen.getByRole('button', { name: /^Source 1: .*Open in evidence panel$/ })
  const pane = () => screen.queryByRole('complementary', { name: 'Evidence panel' })

  async function openFromChip() {
    await renderChat(`/chat/conv-1?case=${CASE}`)
    const c = await screen.findByRole('button', { name: /^Source 1: .*Open in evidence panel$/ })
    c.focus()
    await act(async () => { fireEvent.click(c) })
    return c
  }

  it('moves focus into the pane when it opens, with Close as its first control', async () => {
    await openFromChip()
    const p = pane()!
    expect(p).toBeTruthy()
    await waitFor(() => expect(document.activeElement).toBe(p))
    const first = p.querySelector<HTMLElement>('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')
    expect(first?.getAttribute('aria-label')).toBe('Close evidence panel') // one Tab away
  }, 20_000)

  it('closes on Escape, returns focus to the chip, and does not pass Escape on', async () => {
    const outer = vi.fn()
    document.addEventListener('keydown', outer)
    try {
      const c = await openFromChip()
      await waitFor(() => expect(document.activeElement).toBe(pane()))
      fireEvent.keyDown(pane()!, { key: 'Escape' })
      expect(pane()).toBeNull()
      await waitFor(() => expect(document.activeElement).toBe(c))
      expect(outer).not.toHaveBeenCalled()
    } finally {
      document.removeEventListener('keydown', outer)
    }
  }, 20_000)

  it('Escape from a control inside the pane closes it too', async () => {
    const c = await openFromChip()
    const close = screen.getByRole('button', { name: 'Close evidence panel' })
    close.focus()
    fireEvent.keyDown(close, { key: 'Escape' })
    expect(pane()).toBeNull()
    await waitFor(() => expect(document.activeElement).toBe(c))
  }, 20_000)

  it('a chip on a still-streaming answer is labelled and does not open an empty pane', async () => {
    let release!: () => void
    fetchMock.mockImplementation(async () => sse(answer(), new Promise<void>((r) => { release = r })))
    await renderChat(`/chat?case=${CASE}`)
    await ask('What compensation was awarded?')
    const streamingChip = await screen.findByRole('button', { name: /^Source 1: .*Opens when the answer is complete$/ })
    expect(streamingChip.getAttribute('aria-disabled')).toBe('true')
    await act(async () => { fireEvent.click(streamingChip) })
    expect(pane()).toBeNull()
    await act(async () => { release() })
    // The saved message replaces the streamed copy; its chip opens the passage.
    await waitFor(() => expect(chip().getAttribute('aria-disabled')).toBeNull())
    await act(async () => { fireEvent.click(chip()) })
    expect(pane()?.textContent).toContain('The State must pay compensation')
  }, 20_000)
})

describe('ChatPage layout: starters, history, evidence drawer and pin', () => {
  const realMatchMedia = window.matchMedia
  beforeEach(() => {
    localStorage.clear()
    window.matchMedia = ((q: string) => ({
      matches: q.includes('min-width: 1024px') || q.includes('min-width: 768px'), media: q, addEventListener: () => {}, removeEventListener: () => {},
    })) as unknown as typeof window.matchMedia
    vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
  })
  afterEach(() => { window.matchMedia = realMatchMedia })
  const pane = () => screen.queryByRole('complementary', { name: 'Evidence panel' })

  it('offers four typed starters; the temporal one names a real indexed judgment', async () => {
    await renderChat('/chat')
    const list = screen.getByRole('list', { name: 'Research starters' })
    await waitFor(() => expect(list.textContent).toContain(`chronological sequence of events in ${NAME}`))
    for (const kind of ['Factual', 'Temporal', 'Compare', 'Case-specific']) expect(list.textContent).toContain(kind)
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: /Temporal/ })) })
    expect(box().value).toBe(`What is the chronological sequence of events in ${NAME}?`)
    expect(fetchMock).not.toHaveBeenCalled() // a starter fills the box; it never sends
  }, 20_000)

  it('keeps the evidence pane closed until a citation is opened', async () => {
    await renderChat(`/chat/conv-1?case=${CASE}`)
    await screen.findByRole('button', { name: /^Source 1: .*Open in evidence panel$/ })
    expect(pane()).toBeNull()
  }, 20_000)

  it('pins the pane open, remembers it, and keeps Close as its first control', async () => {
    await renderChat(`/chat/conv-1?case=${CASE}`)
    const chip = await screen.findByRole('button', { name: /^Source 1: .*Open in evidence panel$/ })
    await act(async () => { fireEvent.click(chip) })
    const pin = screen.getByRole('button', { name: 'Pin evidence panel open' })
    expect(pin.getAttribute('aria-pressed')).toBe('false')
    await act(async () => { fireEvent.click(pin) })
    expect(localStorage.getItem('chronolegal-evidence-pinned')).toBe('1')
    expect(screen.getByRole('button', { name: 'Unpin evidence panel' }).getAttribute('aria-pressed')).toBe('true')
    const first = pane()!.querySelector<HTMLElement>('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')
    expect(first?.getAttribute('aria-label')).toBe('Close evidence panel')
  }, 20_000)

  it('hides and shows the history column, remembered per browser', async () => {
    await renderChat('/chat')
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Hide conversation history' })) })
    expect(localStorage.getItem('chronolegal-chat-history-hidden')).toBe('1')
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Show conversation history' })) })
    expect(localStorage.getItem('chronolegal-chat-history-hidden')).toBe('0')
  }, 20_000)
})
