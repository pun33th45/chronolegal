// @vitest-environment jsdom
// Case Viewer "Events & Graph" tab end to end in the page, with REAL backend
// output (fixtures exported from app.services.temporal on the Rudul Sah
// judgment): graph rendering, event inspection with the source passage,
// re-extraction, and graph-based temporal QA. Only the HTTP layer is mocked.
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import graph from './__fixtures__/rudul_graph.json'
import answer from './__fixtures__/rudul_temporal_answer.json'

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

async function renderEventsTab() {
  const { default: CaseViewerPage } = await import('@/pages/CaseViewerPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/cases/${CASE_ID}?tab=events`]}>
        <Routes><Route path="/cases/:caseId" element={<CaseViewerPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeAll(async () => {
  await import('@/pages/CaseViewerPage')
}, 30_000)

describe('Events & Graph tab with real extractor output', () => {
  it('opens from ?tab=events and draws every this-case event with its relations', async () => {
    api.graph.mockResolvedValue(graph)
    await renderEventsTab()
    expect(await screen.findByText('Temporal knowledge graph', undefined, { timeout: 10_000 })).toBeTruthy()
    const thisCase = graph.events.filter((e) => e.narrative_scope === 'this_case')
    const svg = screen.getByRole('img', { name: /Temporal knowledge graph with/ })
    expect(within(svg).getAllByRole('button')).toHaveLength(thisCase.length)
    expect(screen.getByText(`Extracted events (${thisCase.length})`)).toBeTruthy()
  })

  it('shows the selected event’s source passage, highlighted, with a link into the judgment', async () => {
    api.graph.mockResolvedValue(graph)
    const acquittal = graph.events.find((e) => e.event_type === 'ACQUITTAL')!
    api.passage.mockResolvedValue({ chunk_index: acquittal.source_passage.chunk_index,
      content: `JUDGMENT: ${acquittal.source_passage.sentence} More text.`, section_header: null, page_number: 2,
      start_char: null, end_char: null })
    await renderEventsTab()
    const node = await screen.findByRole('button', { name: new RegExp(`^${acquittal.event_id}: Acquittal`) }, { timeout: 10_000 })
    fireEvent.click(node)
    const inspector = await screen.findByTestId('event-inspector')
    expect(within(inspector).getByText('1968-06-03')).toBeTruthy()
    await waitFor(() => expect(inspector.querySelector('mark')?.textContent).toContain('acquitted'))
    const link = within(inspector).getByRole('link', { name: 'Open in the judgment' }) as HTMLAnchorElement
    expect(link.getAttribute('href')).toContain(`passage=${acquittal.source_passage.chunk_index}`)
    expect(api.passage).toHaveBeenCalledWith(CASE_ID, acquittal.source_passage.chunk_index)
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
