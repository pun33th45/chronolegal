// @vitest-environment jsdom
// Dashboard: each section loads, fails and empties on its own, and every
// empty or failed section offers a next step. API mocked; nothing is sent.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

// jsdom has no matchMedia (the search box checks for a coarse pointer).
window.matchMedia ??= ((q: string) => ({
  matches: false, media: q, onchange: null, addListener() {}, removeListener() {},
  addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
})) as unknown as typeof window.matchMedia

const api = vi.hoisted(() => ({ stats: vi.fn(), list: vi.fn(), conversations: vi.fn(), filters: vi.fn(), graph: vi.fn() }))
vi.mock('@/services/api', () => ({
  casesApi: { stats: api.stats, list: api.list },
  chatApi: { getConversations: api.conversations },
  searchApi: { filters: api.filters },
  temporalApi: { graph: api.graph },
}))
// One attempt per section here (the app retries once, after a delay).
vi.mock('@/lib/queryTimeout', () => ({ SECTION_RETRY: false, SECTION_TIMEOUT_MS: 5_000, withTimeout: <T,>(p: Promise<T>) => p }))
vi.mock('@/store/authStore', () => ({ useAuthStore: () => ({ user: { full_name: 'UI Screenshots', username: 'ui' } }) }))

const STATS = {
  total_judgments: 6, courts: 1, earliest_judgment_date: '1979-03-09', latest_judgment_date: '2014-07-02',
  last_indexed_at: '2026-11-02T10:00:00Z', total_passages: 1486,
}
const CASE = {
  id: 'c1', case_id: 'c1', case_name: 'Rudul Sah v. State of Bihar', court: 'Supreme Court of India', judges: null,
  judgment_date: '1983-08-01', acts: null, decision_type: null, summary: null, citation_count: 0, chunk_count: 51,
  is_embedded: true, source_file: null, created_at: '2026-10-27T00:00:00Z',
}

beforeAll(async () => {
  await import('./DashboardPage')
}, 30_000)
beforeEach(() => {
  api.stats.mockReset().mockResolvedValue(STATS)
  api.list.mockReset().mockResolvedValue([CASE])
  api.conversations.mockReset().mockResolvedValue([])
  api.graph.mockReset().mockResolvedValue({
    events: [
      { event_id: 'e1', event_type: 'ACQUITTAL', event_label: 'Acquittal', event_date: '1968-06-03', entities: {} },
      { event_id: 'e2', event_type: 'RELEASE', event_label: 'Release', event_date: '1982-10-16', entities: {} },
    ],
  })
  api.filters.mockReset().mockResolvedValue({ courts: ['Supreme Court of India'], judges: [], acts: [], decision_types: [] })
})
afterEach(cleanup)

async function renderPage() {
  const { default: DashboardPage } = await import('./DashboardPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const section = (name: string) => screen.getByRole('heading', { name }).closest('section') as HTMLElement

describe('Dashboard states', () => {
  it('shows a skeleton per section while loading, then the data', async () => {
    let resolve!: (v: unknown) => void
    api.list.mockReturnValue(new Promise((r) => { resolve = r }))
    await renderPage()
    expect(screen.getByLabelText('Loading recently indexed judgments')).toBeTruthy()
    // Other sections do not wait for the slow one.
    expect(await screen.findByText('No research yet')).toBeTruthy()
    resolve([CASE])
    expect(await within(section('Recently indexed')).findByText('Rudul Sah v. State of Bihar')).toBeTruthy()
    expect(screen.queryByLabelText('Loading recently indexed judgments')).toBeNull()
  })

  it('a failed section shows a retry that reloads only that section', async () => {
    api.list.mockRejectedValueOnce(new Error('network'))
    await renderPage()
    const recent = await screen.findByText('Couldn’t load recently indexed judgments.')
    expect(await screen.findByText('6')).toBeTruthy() // library figures still shown
    // The timeline spotlight shares that request and stays hidden while it has failed (one banner, not two).
    expect(screen.queryByRole('heading', { name: 'Timeline spotlight' })).toBeNull()
    fireEvent.click(within(recent.closest('[role=alert]') as HTMLElement).getByRole('button', { name: 'Try Again' }))
    expect(await within(section('Recently indexed')).findByText('Rudul Sah v. State of Bihar')).toBeTruthy()
    const spotlight = section('Timeline spotlight')
    expect(within(spotlight).getByRole('link', { name: /Explore timeline of Rudul Sah v\. State of Bihar/ }).getAttribute('href')).toBe('/cases/c1?tab=events')
    // Drawn from the judgment's real extracted events.
    expect(await within(spotlight).findByRole('img', { name: /Timeline of 2 dated events/ })).toBeTruthy()
    expect(api.list).toHaveBeenCalledTimes(2)
    expect(api.stats).toHaveBeenCalledTimes(1)
  })

  it('empty sections point to the next step', async () => {
    api.stats.mockResolvedValue({ ...STATS, total_judgments: 0, courts: 0, total_passages: 0 })
    api.list.mockResolvedValue([])
    await renderPage()
    expect(await screen.findByText('No research yet')).toBeTruthy()
    expect(within(section('Recent research')).getByRole('link', { name: /Start research/ }).getAttribute('href')).toBe('/chat')
    const figures = section('Library at a glance')
    expect(await within(figures).findByText('No judgments indexed yet')).toBeTruthy()
    expect(within(figures).getByRole('link').getAttribute('href')).toBe('/upload')
    expect(within(section('Recently indexed')).getByRole('link', { name: /Upload a judgment/ }).getAttribute('href')).toBe('/upload')
    expect(within(section('Timeline spotlight')).queryByRole('link')).toBeNull() // nothing to explore yet
  })
})
