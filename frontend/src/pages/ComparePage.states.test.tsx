// @vitest-environment jsdom
// Compare page: load errors with retry, the not-enough-judgments state, a
// failed comparison with retry, and evidence aligned by the backend's topic
// (Citation.selected_for). API mocked; no LLM call.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Citation, LegalCase } from '@/types'

const api = vi.hoisted(() => ({ list: vi.fn(), get: vi.fn(), compare: vi.fn() }))
vi.mock('@/services/api', () => ({
  casesApi: { list: api.list, get: api.get },
  compareApi: { compare: api.compare },
}))

const kase = (case_id: string, case_name: string) =>
  ({
    id: case_id, case_id, case_name, court: 'Supreme Court of India', judges: ['A'], judgment_date: '1983-08-01',
    acts: null, sections: null, constitutional_provisions: null, core_issue: null, decision_type: null, outcome: null,
    directions: null, directions_kind: null, is_embedded: true, created_at: '2026-10-11T00:00:00Z', chunk_count: 10,
  }) as unknown as LegalCase
const RUDUL = kase('a', 'Rudul Sah v. State of Bihar')
const BASU = kase('b', 'D.K. Basu v. State of West Bengal')
const cite = (case_id: string, n: number, selected_for: string): Citation =>
  ({
    case_id, case_name: case_id === 'a' ? RUDUL.case_name : BASU.case_name, chunk_id: `${case_id}__chunk_${n}`,
    content: `Passage ${n} of ${case_id}`, court: 'Supreme Court of India', judgment_date: '1983-08-01',
    relevance_score: 0.5, rank: n, selected_for,
  }) as unknown as Citation

beforeAll(async () => {
  await import('./ComparePage')
}, 30_000)
beforeEach(() => {
  api.list.mockReset().mockResolvedValue([RUDUL, BASU])
  api.get.mockReset().mockImplementation(async (id: string) => (id === 'a' ? RUDUL : BASU))
  api.compare.mockReset()
})
afterEach(cleanup)

async function renderAt(url = '/compare?a=a&b=b') {
  const { default: ComparePage } = await import('./ComparePage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}>
        <ComparePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('groupByTopic', () => {
  it('orders topics as the backend selects them and keeps unknown ones, last', async () => {
    const { groupByTopic } = await import('./ComparePage')
    const rows = groupByTopic(
      [cite('a', 1, 'title page'), cite('a', 2, 'decision'), cite('a', 3, 'facts')],
      [cite('b', 4, 'facts'), cite('b', 5, 'your question'), cite('b', 6, 'Directions')],
    )
    expect(rows.map((r) => r.key)).toEqual(['facts', 'decision', 'directions', 'your question', 'title page'])
    expect(rows[0].a.map((c) => c.rank)).toEqual([3])
    expect(rows[0].b.map((c) => c.rank)).toEqual([4])
    expect(rows[1].b).toEqual([]) // decision: nothing from B
  })
})

describe('Compare states', () => {
  it('a failed list of judgments shows a retry that reloads it', async () => {
    api.list.mockRejectedValueOnce(new Error('network'))
    await renderAt('/compare')
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('Your judgments could not be loaded')).toBeTruthy()
    fireEvent.click(within(alert).getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByLabelText('Case A')).toBeTruthy()
    expect(api.list).toHaveBeenCalledTimes(2)
  })

  it('with fewer than two indexed judgments it says how many and offers upload', async () => {
    api.list.mockResolvedValue([RUDUL])
    await renderAt('/compare')
    expect(await screen.findByText('Not enough judgments to compare')).toBeTruthy()
    expect(screen.getByText(/your library has 1/)).toBeTruthy()
    expect(screen.getByRole('link', { name: /Upload judgment/ }).getAttribute('href')).toBe('/upload')
  })

  it('a failed detail load is a retry banner, not an endless skeleton', async () => {
    api.get.mockImplementation(async (id: string) => {
      if (id === 'b') throw new Error('network')
      return RUDUL
    })
    await renderAt()
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText(/details of one of these judgments/)).toBeTruthy()
    api.get.mockImplementation(async (id: string) => (id === 'a' ? RUDUL : BASU))
    fireEvent.click(within(alert).getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByRole('table', { name: 'Recorded details of both judgments' })).toBeTruthy()
  })

  it('a failed comparison can be retried', async () => {
    api.compare.mockRejectedValueOnce({ response: { data: { detail: 'The language model is busy.' } } })
    await renderAt()
    await screen.findByRole('table', { name: 'Recorded details of both judgments' })
    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('The language model is busy.')).toBeTruthy()
    api.compare.mockResolvedValueOnce({
      case_a: 'a', case_b: 'b', question: '', answer: '### Facts\nBoth concern detention.', sufficient_context: true,
      citations: [cite('a', 1, 'facts'), cite('b', 2, 'facts'), cite('b', 3, 'directions')], latency_ms: 10,
    })
    fireEvent.click(within(alert).getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByRole('heading', { name: 'Evidence, topic by topic' })).toBeTruthy()
    expect(api.compare).toHaveBeenCalledTimes(2)
  })

  it('evidence rows line up by topic, with a note where one side has none', async () => {
    api.compare.mockResolvedValue({
      case_a: 'a', case_b: 'b', question: '', answer: 'Both concern detention.', sufficient_context: true,
      citations: [cite('a', 1, 'facts'), cite('b', 2, 'facts'), cite('b', 3, 'directions')], latency_ms: 10,
    })
    await renderAt()
    await screen.findByRole('table', { name: 'Recorded details of both judgments' })
    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))
    await screen.findByRole('heading', { name: 'Evidence, topic by topic' })
    const rows = [...document.querySelectorAll('[data-topic]')]
    expect(rows.map((r) => r.getAttribute('data-topic'))).toEqual(['facts', 'directions'])
    expect(within(rows[1] as HTMLElement).getByText(/No directions passage selected from Rudul Sah/)).toBeTruthy()
  })

  it('labels the written comparison as not verified (no claim check exists for it yet)', async () => {
    api.compare.mockResolvedValue({
      case_a: 'a', case_b: 'b', question: '', answer: 'Both concern detention.', sufficient_context: true,
      citations: [cite('a', 1, 'facts')], latency_ms: 10,
    })
    await renderAt()
    await screen.findByRole('table', { name: 'Recorded details of both judgments' })
    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))
    expect(await screen.findByText('Not verified')).toBeTruthy()
    expect(screen.getByText(/has not been checked claim by claim/)).toBeTruthy()
  })

  it('shows both picks, swaps them, and a suggested question fills the field', async () => {
    await renderAt()
    const a = (await screen.findByRole('combobox', { name: 'Case A' })) as HTMLInputElement
    const b = screen.getByRole('combobox', { name: 'Case B' }) as HTMLInputElement
    expect(a.value).toBe('Rudul Sah v. State of Bihar')
    expect(b.value).toBe('D.K. Basu v. State of West Bengal')
    fireEvent.click(screen.getByRole('button', { name: /swap cases/i }))
    expect(a.value).toBe('D.K. Basu v. State of West Bengal')
    expect(b.value).toBe('Rudul Sah v. State of Bihar')
    const chips = within(screen.getByRole('group', { name: 'Suggested questions' })).getAllByRole('button')
    expect(chips).toHaveLength(3)
    fireEvent.click(chips[1])
    expect((screen.getByLabelText(/Comparison question/) as HTMLInputElement).value).toBe(chips[1].textContent)
    expect(chips[1].getAttribute('aria-pressed')).toBe('true')
  })
})
