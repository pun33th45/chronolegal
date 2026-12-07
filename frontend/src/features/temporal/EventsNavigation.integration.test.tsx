// @vitest-environment jsdom
// Regression tests (REVIEW_FINDINGS T1, T2, T7): the case page is reused across
// /cases/:caseId, and links to the same page (command palette) do not remount it.
// Real extractor output for Rudul Sah; only the HTTP layer is mocked.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import graph from './__fixtures__/rudul_graph.json'

afterEach(cleanup)

const A = graph.case_id
const B = 'other-case'
const caseDoc = (id: string, name: string) => ({
  id, case_id: id, case_name: name, court: 'Supreme Court of India', judgment_date: '1983-08-01',
  full_text: 'PETITIONER: RUDUL SAH.', summary: null, judges: [], chunk_count: 51, is_embedded: true,
  source_file: null, created_at: '2026-10-13T00:00:00Z',
})
const api = vi.hoisted(() => ({ graph: vi.fn(), get: vi.fn() }))

vi.mock('@/services/api', () => ({
  casesApi: { get: api.get, getSimilar: vi.fn(async () => []), getPassage: vi.fn(async () => null) },
  nerApi: { extract: vi.fn() },
  timelineApi: { get: vi.fn() },
  summaryApi: { generate: vi.fn() },
  temporalApi: { graph: api.graph, query: vi.fn(), extract: vi.fn() },
}))

let go: (to: string) => void = () => {}
let path = ''
function Nav() {
  const navigate = useNavigate()
  const loc = useLocation()
  go = (to) => act(() => { navigate(to) })
  path = loc.pathname + loc.search
  return null
}

async function renderAt(url: string, qc: QueryClient) {
  const { default: CaseViewerPage } = await import('@/pages/CaseViewerPage')
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[url]}>
        <Nav />
        <Routes><Route path="/cases/:caseId" element={<CaseViewerPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeAll(async () => { await import('@/pages/CaseViewerPage') }, 30_000)
beforeEach(() => {
  api.get.mockReset().mockImplementation(async (id: string) => (id === A ? caseDoc(A, 'Rudul Sah v. State of Bihar and Another') : caseDoc(B, 'Other Case v. State')))
  // Both cases use positional ids E001…, as the extractor does.
  api.graph.mockReset().mockImplementation(async (id: string) => ({ ...graph, case_id: id }))
})

const newClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } })
const inspector = () => screen.queryByTestId('event-inspector')

describe('event selection and navigation', () => {
  it('T1: an event open in case A is not shown for case B (case B already cached, page not unmounted)', async () => {
    const qc = newClient()
    // Case B in a cached Library list, so the page renders it at once as a placeholder.
    qc.setQueryData(['knowledge-base', 'all'], [caseDoc(B, 'Other Case v. State')])
    await renderAt(`/cases/${A}?tab=events&event=E004`, qc)
    expect(await screen.findByTestId('event-inspector', undefined, { timeout: 10_000 })).toBeTruthy()
    go(`/cases/${B}`)
    await screen.findAllByText(/Other Case v\. State/, undefined, { timeout: 10_000 })
    // New case opens on its default tab with nothing selected.
    expect(screen.getByRole('tab', { selected: true }).textContent).toMatch(/Judgment/)
    fireEvent.click(screen.getByRole('tab', { name: /Timeline & graph/ }))
    await screen.findByRole('heading', { name: 'What happened, and when' }, { timeout: 10_000 })
    expect(inspector()).toBeNull()
  })

  it('T2: a palette link to an event on the page already open switches tab and opens it, also a second time', async () => {
    await renderAt(`/cases/${A}`, newClient())
    await screen.findAllByText(/Rudul Sah/, undefined, { timeout: 10_000 })
    expect(screen.getByRole('tab', { selected: true }).textContent).toMatch(/Judgment/)
    go(`/cases/${A}?tab=events&event=E004`)
    expect(await screen.findByTestId('event-inspector', undefined, { timeout: 10_000 })).toBeTruthy()
    expect(screen.getByRole('tab', { selected: true, hidden: true }).textContent).toMatch(/Timeline & graph/)

    // T7: closing removes ?event=, so the same link works again and a reload would not reopen it.
    fireEvent.keyDown(screen.getByTestId('event-inspector'), { key: 'Escape' })
    await waitFor(() => expect(inspector()).toBeNull())
    expect(path).not.toContain('event=')
    go(`/cases/${A}?tab=events&event=E004`)
    expect(await screen.findByTestId('event-inspector')).toBeTruthy()
  })
})
