// @vitest-environment jsdom
// Case Viewer "Events & Graph" tab end to end in the page, with REAL backend
// output (fixtures exported from app.services.temporal on the Rudul Sah
// judgment): timeline / graph / table views, the undated tray, the event
// drawer with its source passage, the chat highlight, guarded re-extraction
// and graph-based temporal QA. Only the HTTP layer is mocked.
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { LegalEvent } from '@/types'
import graph from './__fixtures__/rudul_graph.json'
import answer from './__fixtures__/rudul_temporal_answer.json'
import { buildTimeline } from './timelineModel'

afterEach(cleanup)

const CASE_ID = graph.case_id
const api = vi.hoisted(() => ({ graph: vi.fn(), query: vi.fn(), extract: vi.fn(), passage: vi.fn() }))

vi.mock('@/services/api', () => ({
  casesApi: {
    get: vi.fn(async () => ({
      id: 'x', case_id: CASE_ID, case_name: 'Rudul Sah v. State of Bihar and Another', court: 'Supreme Court of India',
      judgment_date: '1983-08-01', full_text: 'PETITIONER: RUDUL SAH.', summary: null, judges: [], chunk_count: 51,
      is_embedded: true, source_file: null, created_at: '2026-10-13T00:00:00Z',
    })),
    getSimilar: vi.fn(async () => []),
    getPassage: api.passage,
  },
  nerApi: { extract: vi.fn() },
  timelineApi: { get: vi.fn() },
  summaryApi: { generate: vi.fn() },
  temporalApi: { graph: api.graph, query: api.query, extract: api.extract },
}))

async function renderEventsTab(extra = '') {
  const { default: CaseViewerPage } = await import('@/pages/CaseViewerPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/cases/${CASE_ID}?tab=events${extra}`]}>
        <Routes><Route path="/cases/:caseId" element={<CaseViewerPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeAll(async () => {
  await import('@/pages/CaseViewerPage')
}, 30_000)

const thisCase = (graph.events as unknown as LegalEvent[]).filter((e) => e.narrative_scope === 'this_case')
const model = buildTimeline(thisCase)

describe('Events & Graph tab with real extractor output', () => {
  it('opens on the timeline: every this-case event is either on the axis or in the undated tray', async () => {
    api.graph.mockResolvedValue(graph)
    await renderEventsTab()
    expect(await screen.findByRole('heading', { name: 'What happened, and when' }, { timeout: 10_000 })).toBeTruthy()
    const timeline = screen.getByTestId('timeline-view')
    const onAxis = Array.from(timeline.querySelectorAll('[data-event-ids]')).flatMap((g) => g.getAttribute('data-event-ids')!.split(','))
    const tray = screen.getByTestId('undated-tray')
    expect(onAxis.length + within(tray).getAllByRole('button').length).toBe(thisCase.length)
    // Undated events are never drawn on the axis.
    expect(model.undated.length).toBeGreaterThan(0)
    for (const e of model.undated) expect(onAxis).not.toContain(e.event_id)
    expect(tray.textContent).toContain(`Without a stated date (${model.undated.length})`)
    // No internal IDs as visible labels.
    expect(timeline.textContent).not.toMatch(/\bE0\d\d\b/)
  })

  it('switches between timeline, graph and table views', async () => {
    api.graph.mockResolvedValue(graph)
    await renderEventsTab()
    const views = await screen.findByRole('radiogroup', { name: 'View' }, { timeout: 10_000 })
    fireEvent.click(within(views).getByRole('radio', { name: /Graph/ }))
    const g = await screen.findByTestId('graph-view')
    expect(g.querySelectorAll('[data-node]')).toHaveLength(thisCase.length)
    expect(screen.queryByTestId('timeline-view')).toBeNull()
    fireEvent.click(within(views).getByRole('radio', { name: /Table/ }))
    const table = await screen.findByTestId('event-table')
    expect(within(table).getAllByRole('row')).toHaveLength(thisCase.length + 1)
    // Sorting by event name sets aria-sort on that column.
    const header = within(table).getByRole('button', { name: /^Event/ })
    fireEvent.click(header)
    expect(header.closest('th')!.getAttribute('aria-sort')).toBe('ascending')
  })

  it('opens the shared drawer with the stated sentence highlighted, and links to the judgment and to chat', async () => {
    api.graph.mockResolvedValue(graph)
    const acquittal = thisCase.find((e) => e.event_type === 'ACQUITTAL' && e.event_date)!
    api.passage.mockResolvedValue({ chunk_index: acquittal.source_passage.chunk_index,
      content: `JUDGMENT: ${acquittal.source_passage.sentence} More text.`, section_header: null, page_number: 2,
      start_char: null, end_char: null })
    await renderEventsTab('&view=table')
    const table = await screen.findByTestId('event-table', undefined, { timeout: 10_000 })
    const row = within(table).getAllByRole('row').find((r) => r.textContent?.includes('3 Jun 1968'))!
    fireEvent.click(row)
    const inspector = await screen.findByTestId('event-inspector')
    expect(within(inspector).getByText('Stated in the judgment')).toBeTruthy()
    expect(within(inspector).getByText('Inferred by ChronoLegal')).toBeTruthy()
    await waitFor(() => expect(inspector.querySelector('mark')?.textContent).toContain('acquitted'))
    const link = within(inspector).getByRole('link', { name: /Open in the judgment/ }) as HTMLAnchorElement
    expect(link.getAttribute('href')).toContain(`passage=${acquittal.source_passage.chunk_index}`)
    expect(api.passage).toHaveBeenCalledWith(CASE_ID, acquittal.source_passage.chunk_index)
    const ask = screen.getByRole('link', { name: /Ask about this event/ }) as HTMLAnchorElement
    expect(ask.getAttribute('href')).toMatch(new RegExp(`^/chat\\?case=${CASE_ID}&name=.+&q=.+acquittal`))
  })

  it('marks the events from a chat answer (?highlight=) and can clear it', async () => {
    api.graph.mockResolvedValue(graph)
    await renderEventsTab('&highlight=E004,E005,NOPE')
    const banner = await screen.findByText(/used in your chat answer/, undefined, { timeout: 10_000 })
    expect(banner.closest('[role=status]')!.textContent).toMatch(/Showing the 2 events/)
    fireEvent.click(screen.getByRole('button', { name: /Show all equally/ }))
    await waitFor(() => expect(screen.queryByText(/used in your chat answer/)).toBeNull())
  })

  it('asks for confirmation before re-extracting', async () => {
    api.graph.mockResolvedValue(graph)
    api.extract.mockResolvedValue(graph)
    await renderEventsTab()
    const more = await screen.findByRole('button', { name: 'More actions' }, { timeout: 10_000 })
    fireEvent.keyDown(more, { key: 'Enter' })
    fireEvent.click(await screen.findByRole('menuitem', { name: /Re-extract events/ }))
    expect(api.extract).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog', { name: 'Re-extract events?' })
    fireEvent.click(within(dialog).getByRole('button', { name: /^Re-extract$/ }))
    await waitFor(() => expect(api.extract).toHaveBeenCalledWith(CASE_ID))
  })

  it('answers a temporal question from the graph', async () => {
    api.graph.mockResolvedValue(graph)
    api.query.mockResolvedValue(answer)
    await renderEventsTab()
    const input = await screen.findByLabelText('Temporal question', undefined, { timeout: 10_000 })
    fireEvent.change(input, { target: { value: answer.question } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
    const view = await screen.findByTestId('temporal-answer')
    expect(within(view).getByText(/5248 days/)).toBeTruthy()
    expect(api.query).toHaveBeenCalledWith(CASE_ID, answer.question)
  })

  it('shows the API error when there are no indexed passages', async () => {
    api.graph.mockRejectedValue({ response: { status: 409, data: { detail: 'This judgment has no indexed passages yet, so no events can be extracted.' } } })
    await renderEventsTab()
    expect(await screen.findByText(/no indexed passages yet/, undefined, { timeout: 10_000 })).toBeTruthy()
  })
})
