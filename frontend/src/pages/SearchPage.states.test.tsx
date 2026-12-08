// @vitest-environment jsdom
// Search page: idle, loading, error + retry, no results and the debug toggle.
// The API is mocked per test; nothing reaches a server or an LLM.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { SearchResult } from '@/types'

const api = vi.hoisted(() => ({ search: vi.fn(), filters: vi.fn() }))
vi.mock('@/services/api', () => ({ searchApi: { search: api.search, filters: api.filters } }))

const RESULT = {
  case_id: 'c1', case_name: 'Rudul Sah v. State of Bihar and Another', court: 'Supreme Court of India',
  judges: null, judgment_date: '1983-08-01', acts: null,
  chunk_content: 'The petitioner asked for compensation for his illegal detention in prison.',
  similarity_score: 0.6123, relevance_score: 0.9871, rank: 1, highlights: [], chunk_id: 'c1__chunk_39', page_number: null,
} satisfies SearchResult
const response = (results: SearchResult[]) => ({
  query: 'compensation for illegal detention', rewritten_query: 'compensation for illegal detention under Indian law',
  results, total_results: results.length, search_type: 'hybrid', latency_ms: 812,
})

beforeAll(async () => {
  await import('./SearchPage')
}, 30_000)
beforeEach(() => {
  localStorage.clear()
  api.search.mockReset().mockResolvedValue(response([RESULT]))
  api.filters.mockReset().mockResolvedValue({ courts: ['Supreme Court of India'], judges: [], acts: [], decision_types: [] })
})
afterEach(cleanup)

async function renderAt(url: string) {
  const { default: SearchPage } = await import('./SearchPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]}>
        <SearchPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Search states', () => {
  it('idle page offers example searches that run a real search', async () => {
    await renderAt('/search')
    expect(screen.getByText('Search across every judgment in your library')).toBeTruthy()
    expect(api.search).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'compensation for illegal detention' }))
    await screen.findByRole('link', { name: RESULT.case_name })
    expect(api.search.mock.calls[0][0].query).toBe('compensation for illegal detention')
  })

  it('shows a skeleton while searching, then cards with passage reference and marked query words', async () => {
    let resolve!: (v: unknown) => void
    api.search.mockReturnValue(new Promise((r) => { resolve = r }))
    await renderAt('/search?q=compensation+for+illegal+detention')
    expect(screen.getByLabelText('Searching').getAttribute('aria-busy')).toBe('true')
    resolve(response([RESULT]))
    const card = (await screen.findByRole('link', { name: RESULT.case_name })).closest('article')!
    expect(screen.queryByLabelText('Searching')).toBeNull()
    expect(within(card).getByText('Passage 40')).toBeTruthy()
    expect([...card.querySelectorAll('mark')].map((m) => m.textContent)).toEqual(['compensation', 'illegal', 'detention'])
    expect(within(card).getByRole('link', { name: /Open passage/ }).getAttribute('href')).toBe(
      `/cases/c1/source?passage=39&name=${encodeURIComponent(RESULT.case_name)}`,
    )
  })

  it('raw scores and the query rewrite stay hidden until the debug switch is on', async () => {
    await renderAt('/search?q=compensation+for+illegal+detention')
    await screen.findByRole('link', { name: RESULT.case_name })
    expect(screen.queryByTestId('raw-scores')).toBeNull()
    expect(screen.queryByText(/0\.9871/)).toBeNull()
    expect(screen.queryByText(/under Indian law/)).toBeNull()
    expect(screen.getByText('High')).toBeTruthy() // the band is always shown
    fireEvent.click(screen.getByRole('switch', { name: 'Show scores' }))
    expect(screen.getByTestId('raw-scores').textContent).toContain('rerank 0.9871 · cosine 0.6123')
    expect(screen.getByTestId('search-debug').textContent).toContain('under Indian law')
    expect(localStorage.getItem('chronolegal-search-scores')).toBe('1')
  })

  it('a failed search shows an error with a retry that searches again', async () => {
    api.search.mockRejectedValueOnce(new Error('network'))
    await renderAt('/search?q=compensation+for+illegal+detention')
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('Unable to search the knowledge base right now.')).toBeTruthy()
    fireEvent.click(within(alert).getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByRole('link', { name: RESULT.case_name })).toBeTruthy()
    expect(api.search).toHaveBeenCalledTimes(2)
  })

  it('no results offers clearing the filters and asking in chat', async () => {
    api.search.mockResolvedValue(response([]))
    await renderAt('/search?q=kesavananda+basic+structure&court=Supreme+Court+of+India')
    expect(await screen.findByText('No passages matched')).toBeTruthy()
    const ask = screen.getByRole('link', { name: /Ask Legal AI Chat/ })
    expect(ask.getAttribute('href')).toBe('/chat?q=kesavananda+basic+structure')
    api.search.mockResolvedValue(response([RESULT]))
    fireEvent.click(screen.getByRole('button', { name: /Clear filters/ }))
    await screen.findByRole('link', { name: RESULT.case_name })
    expect(api.search.mock.calls.slice(-1)[0][0].filters).toEqual({})
  })
})

describe('Search filters', () => {
  it('a year range is sent as whole years; a reversed range is refused', async () => {
    await renderAt('/search?q=compensation+for+illegal+detention')
    await screen.findByRole('link', { name: RESULT.case_name })
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }))
    const sheet = await screen.findByRole('dialog', { name: 'Filters' })
    const from = within(sheet).getByLabelText('From year')
    const to = within(sheet).getByLabelText('To year')
    fireEvent.change(from, { target: { value: '1995' } })
    fireEvent.change(to, { target: { value: '1980' } })
    expect(within(sheet).getByText(/“from” year is after the “to” year/)).toBeTruthy()
    expect((within(sheet).getByRole('button', { name: /Apply and search/ }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.change(from, { target: { value: '1980' } })
    fireEvent.change(to, { target: { value: '1990' } })
    fireEvent.click(within(sheet).getByRole('button', { name: /Apply and search/ }))
    await screen.findByRole('link', { name: RESULT.case_name })
    expect(api.search.mock.calls.slice(-1)[0][0].filters).toEqual({ date_from: '1980-01-01', date_to: '1990-12-31' })
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('narrows the results shown to one judgment without a new search', async () => {
    Element.prototype.hasPointerCapture ??= () => false
    Element.prototype.scrollIntoView ??= () => {}
    const OTHER = { ...RESULT, case_id: 'c2', case_name: 'D.K. Basu v. State of West Bengal', chunk_id: 'c2__chunk_4', relevance_score: 0.5 }
    api.search.mockResolvedValue(response([RESULT, OTHER]))
    await renderAt('/search?q=compensation+for+illegal+detention')
    await screen.findByRole('link', { name: OTHER.case_name })
    fireEvent.click(screen.getByRole('button', { name: /Filters/ }))
    const sheet = await screen.findByRole('dialog', { name: 'Filters' })
    const pick = within(sheet).getByRole('combobox', { name: 'Show passages from one judgment' })
    fireEvent.keyDown(pick, { key: 'Enter' })
    fireEvent.keyDown(await screen.findByRole('option', { name: OTHER.case_name }), { key: 'Enter' })
    fireEvent.keyDown(document.activeElement ?? document.body, { key: 'Escape' })
    expect(await screen.findByText(/Showing/)).toBeTruthy()
    expect(screen.queryByRole('link', { name: RESULT.case_name })).toBeNull()
    expect(screen.getByRole('link', { name: OTHER.case_name })).toBeTruthy()
    expect(screen.getByLabelText('Rank 2')).toBeTruthy() // keeps its rank in the full list
    expect(api.search).toHaveBeenCalledTimes(1)
  })
})
