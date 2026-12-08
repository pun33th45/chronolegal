// @vitest-environment jsdom
// Library page: loading, empty, no-match, error-with-retry and the grid/list
// toggle. The API is mocked per test; nothing reaches a server.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { LegalCaseSummary } from '@/types'

const api = vi.hoisted(() => ({
  list: vi.fn(),
  count: vi.fn(),
  dashboard: vi.fn(),
  filters: vi.fn(),
  del: vi.fn(),
}))

vi.mock('@/services/api', () => ({
  casesApi: { list: api.list, count: api.count, delete: api.del },
  analyticsApi: { dashboard: api.dashboard },
  searchApi: { filters: api.filters },
}))

const judgment = (id: string, name: string): LegalCaseSummary => ({
  id, case_id: id, case_name: name, court: 'Supreme Court of India', judges: ['Kuldip Singh', 'A.S. Anand'],
  judgment_date: '1996-12-18', acts: null, decision_type: null, summary: null, citation_count: 0, chunk_count: 186,
  is_embedded: true, source_file: 'basu.pdf', created_at: '2026-10-11T00:00:00Z', can_delete: false,
})
const STATS = {
  total_cases: 2, total_embeddings: 300, total_users: null, total_searches: 0, top_acts: [], top_courts: [],
  top_judges: [], top_keywords: [], case_trends: [{ year: 1983, count: 1 }, { year: 1996, count: 1 }],
  decision_types: [], cases_without_court: 0, cases_without_date: 0, avg_text_length: 0,
  avg_search_latency_ms: 0, storage_used_mb: 0,
}
const TWO = [judgment('c1', 'D.K. Basu v. State of West Bengal'), judgment('c2', 'Rudul Sah v. State of Bihar')]

beforeAll(async () => {
  await import('./KnowledgeBasePage')
}, 30_000)

beforeEach(() => {
  localStorage.clear()
  api.list.mockReset().mockResolvedValue(TWO)
  api.count.mockReset().mockResolvedValue(2)
  api.dashboard.mockReset().mockResolvedValue(STATS)
  api.del.mockReset().mockResolvedValue({})
  api.filters.mockReset().mockResolvedValue({ courts: ['Supreme Court of India'], judges: [], acts: [], decision_types: [] })
})
afterEach(cleanup)

async function renderPage() {
  const { default: KnowledgeBasePage } = await import('./KnowledgeBasePage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <KnowledgeBasePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Library states', () => {
  it('shows skeletons while loading, then the judgments and real totals', async () => {
    let resolve!: (v: LegalCaseSummary[]) => void
    api.list.mockReturnValue(new Promise((r) => { resolve = r }))
    await renderPage()
    expect(screen.getByLabelText('Loading judgments').getAttribute('aria-busy')).toBe('true')
    resolve(TWO)
    expect(await screen.findByRole('link', { name: 'D.K. Basu v. State of West Bengal' })).toBeTruthy()
    expect(screen.queryByLabelText('Loading judgments')).toBeNull()
    expect(await screen.findByText('1983–1996')).toBeTruthy()
    expect(screen.getByText('2 judgments')).toBeTruthy()
  })

  it('an empty library offers the upload as the next step', async () => {
    api.list.mockResolvedValue([])
    api.count.mockResolvedValue(0)
    await renderPage()
    expect(await screen.findByText('Your library is empty')).toBeTruthy()
    const links = screen.getAllByRole('link').filter((a) => a.getAttribute('href') === '/upload')
    expect(links.length).toBe(1) // the empty state's action (the page's Upload lives in the app top bar)
  })

  it('no matches for a search offers to clear the filters, which restores the list', async () => {
    await renderPage()
    await screen.findByRole('link', { name: 'D.K. Basu v. State of West Bengal' })
    api.list.mockImplementation(async (p: { q?: string }) => (p.q ? [] : TWO))
    api.count.mockImplementation(async (p: { q?: string }) => (p.q ? 0 : 2))
    fireEvent.change(screen.getByLabelText('Search judgments by case name'), { target: { value: 'kesavananda' } })
    expect(await screen.findByText('No judgments match these filters', {}, { timeout: 3000 })).toBeTruthy()
    expect(screen.getByText(/No case name contains “kesavananda”/)).toBeTruthy()
    const clear = screen.getAllByRole('button', { name: /Clear filters/ })
    fireEvent.click(clear[clear.length - 1])
    expect(await screen.findByRole('link', { name: 'Rudul Sah v. State of Bihar' }, { timeout: 3000 })).toBeTruthy()
    expect((screen.getByLabelText('Search judgments by case name') as HTMLInputElement).value).toBe('')
  })

  it('a failed list load shows an error with a retry that refetches', async () => {
    api.list.mockRejectedValueOnce(new Error('network'))
    await renderPage()
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('The library could not be loaded')).toBeTruthy()
    fireEvent.click(within(alert).getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByRole('link', { name: 'Rudul Sah v. State of Bihar' })).toBeTruthy()
    expect(api.list).toHaveBeenCalledTimes(2)
  })

  it('failed totals show a retry banner without hiding the list', async () => {
    api.dashboard.mockRejectedValueOnce(new Error('network'))
    await renderPage()
    const banner = await screen.findByText('Library totals could not be loaded.')
    expect(screen.getByRole('link', { name: 'D.K. Basu v. State of West Bengal' })).toBeTruthy()
    fireEvent.click(within(banner.closest('[role=alert]') as HTMLElement).getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByText('1983–1996')).toBeTruthy()
  })

  it('grid is the default; the toggle is a keyboard radio group and is remembered', async () => {
    await renderPage()
    await screen.findByRole('link', { name: 'D.K. Basu v. State of West Bengal' })
    const group = screen.getByRole('radiogroup', { name: 'Layout' })
    const grid = within(group).getByRole('radio', { name: 'Grid view' })
    expect(grid.getAttribute('aria-checked')).toBe('true')
    fireEvent.keyDown(grid, { key: 'ArrowRight' })
    expect(within(group).getByRole('radio', { name: 'List view' }).getAttribute('aria-checked')).toBe('true')
    expect(localStorage.getItem('chronolegal-library-view')).toBe('list')
    // List view is a table; its sortable columns re-query the server's sort.
    const table = screen.getByRole('table', { name: 'Judgments' })
    expect(within(table).getByRole('columnheader', { name: /Added/ }).getAttribute('aria-sort')).toBe('descending')
    fireEvent.click(within(table).getByRole('button', { name: /^Judgment/ }))
    expect(within(table).getByRole('columnheader', { name: /Judgment/ }).getAttribute('aria-sort')).toBe('ascending')
    expect(api.list).toHaveBeenLastCalledWith(expect.objectContaining({ sort_by: 'name' }))
    fireEvent.keyDown(within(group).getByRole('radio', { name: 'List view' }), { key: 'ArrowLeft' })
    // Grid cards keep every action reachable by name (menu actions included).
    const card = screen.getByRole('article', { name: 'D.K. Basu v. State of West Bengal' })
    fireEvent.keyDown(within(card).getByRole('button', { name: 'More actions for D.K. Basu v. State of West Bengal' }), { key: 'Enter' })
    const menu = within(screen.getByRole('menu'))
    expect(menu.getByRole('menuitem', { name: 'Compare D.K. Basu v. State of West Bengal' })).toBeTruthy()
    expect(menu.getByRole('menuitem', { name: 'Indexed passages of D.K. Basu v. State of West Bengal' })).toBeTruthy()
  })

  it('Delete sits in the overflow menu and asks for confirmation first', async () => {
    api.list.mockResolvedValue(TWO.map((c) => ({ ...c, can_delete: true })))
    await renderPage()
    const card = await screen.findByRole('article', { name: 'D.K. Basu v. State of West Bengal' })
    expect(within(card).queryByRole('button', { name: /Delete/ })).toBeNull() // never a visible row button
    fireEvent.keyDown(within(card).getByRole('button', { name: 'More actions for D.K. Basu v. State of West Bengal' }), { key: 'Enter' })
    fireEvent.click(within(screen.getByRole('menu')).getByRole('menuitem', { name: /^Delete judgment/ }))
    const dialog = await screen.findByRole('dialog', { name: 'Delete judgment?' })
    expect(api.del).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete Judgment' }))
    await vi.waitFor(() => expect(api.del).toHaveBeenCalledWith(TWO.find((c) => c.case_name.startsWith('D.K.'))!.case_id))
  })
})
