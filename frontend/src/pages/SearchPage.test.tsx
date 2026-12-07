// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { SearchResult } from '@/types'

const result = (rank: number, name: string, relevance: number, similarity: number): SearchResult =>
  ({
    case_id: `case_${rank}`,
    case_name: name,
    court: 'Supreme Court of India',
    judgment_date: '1996-12-18',
    chunk_content: `Passage ${rank}`,
    chunk_id: `case_${rank}__chunk_${rank}`,
    similarity_score: similarity,
    relevance_score: relevance,
    rank,
  }) as SearchResult

// Ordered by relevance_score, as the API sends them — similarity_score runs
// the other way, so a client-side re-sort by it would be caught.
const RESULTS = [
  result(1, 'First Case v. State', 0.97, 0.61),
  result(2, 'Second Case v. State', 0.42, 0.7),
  result(3, 'Third Case v. State', 0.05, 0.88),
]

vi.mock('@/services/api', () => ({
  searchApi: {
    search: vi.fn(async () => ({
      query: 'arrest memo', rewritten_query: null, results: RESULTS,
      total_results: RESULTS.length, search_type: 'hybrid', latency_ms: 5,
    })),
    filters: vi.fn(async () => ({ courts: [], judges: [], acts: [], decision_types: [] })),
  },
}))

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./SearchPage')
}, 30_000)

describe('SearchPage results', () => {
  it('renders results in API order with the band of the score that orders them', async () => {
    const { default: SearchPage } = await import('./SearchPage')
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/search?q=arrest+memo']}>
          <SearchPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findByText('First Case v. State')

    const names = screen.getAllByRole('link', { name: /Case v\. State/ }).map((a) => a.textContent)
    expect(names).toEqual(['First Case v. State', 'Second Case v. State', 'Third Case v. State'])

    const bands = [...document.querySelectorAll('[data-relevance]')].map((e) => e.getAttribute('data-relevance'))
    expect(bands).toEqual(['High', 'Medium', 'Low'])
    expect(within(document.body).queryByText(/% match/)).toBeNull()
  })

  it('does not offer the Hybrid / Semantic / Keyword selector', async () => {
    const { default: SearchPage } = await import('./SearchPage')
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/search']}>
          <SearchPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.queryByRole('option', { name: 'Keyword' })).toBeNull()
    expect(screen.queryByRole('option', { name: 'Hybrid' })).toBeNull()
  })
})

describe('SearchPage query validation (frontend QA fix)', () => {
  it('explains the 3-character minimum instead of sending a query the API rejects', async () => {
    const { searchApi } = await import('@/services/api')
    vi.mocked(searchApi.search).mockClear()
    const { default: SearchPage } = await import('./SearchPage')
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/search?q=ab']}>
          <SearchPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Enter at least 3 characters to search.')).toBeTruthy()
    expect(searchApi.search).not.toHaveBeenCalled()
    expect(screen.queryByText('Unable to search the knowledge base right now.')).toBeNull()
  })
})
