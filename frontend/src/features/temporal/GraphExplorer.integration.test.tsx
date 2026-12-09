// @vitest-environment jsdom
// Events tab graph explorer on REAL extractor output (Rudul Sah judgment):
// clickable relation edges with their evidence, entity nodes by type, the time
// filter, date-role labels, the reliability notice, and "which court" answers
// exported from app.services.temporal.graph_questions. Only HTTP is mocked.
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { LegalEvent, TemporalAnswer, TemporalRelation } from '@/types'
import graph from './__fixtures__/rudul_graph.json'
import courtAnswer from './__fixtures__/rudul_court_answer.json'
import courtEmpty from './__fixtures__/rudul_court_empty_answer.json'
import { collectEntities } from './eventModel'
import { relationKey } from './graphKeys'
import { TemporalAnswerView } from './TemporalAnswerView'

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

const events = graph.events as unknown as LegalEvent[]
const relations = graph.relations as unknown as TemporalRelation[]
const thisCase = events.filter((e) => e.narrative_scope === 'this_case')

async function openGraph() {
  api.graph.mockResolvedValue(graph)
  const { default: CaseViewerPage } = await import('@/pages/CaseViewerPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/cases/${CASE_ID}?tab=events&view=graph`]}>
        <Routes><Route path="/cases/:caseId" element={<CaseViewerPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return screen.findByTestId('graph-view', {}, { timeout: 10_000 })
}

beforeAll(async () => {
  await import('@/pages/CaseViewerPage')
  await import('./GraphView')
}, 30_000)

describe('graph explorer with real extractor output', () => {
  it('states that the extraction is rule-based and not validated, with the held-out numbers', async () => {
    await openGraph()
    const note = screen.getByTestId('reliability-note')
    expect(note.textContent).toMatch(/not validated/)
    expect(note.textContent).toContain('1 of 6')
    expect(note.textContent).toContain('0.308')
  })

  it('clicking a stated relation shows the judgment sentence and a link to its passage', async () => {
    const g = await openGraph()
    const stated = relations.find((r) => r.basis === 'textual_cue')!
    const hit = g.querySelector(`[data-relation="${relationKey(stated)}"]`)!
    expect(hit).toBeTruthy()
    fireEvent.click(hit)
    const details = screen.getByTestId('graph-details')
    expect(details.textContent).toContain('Stated in the judgment')
    expect(within(details).getByTestId('relation-evidence').textContent).toBe(stated.evidence)
    const n = Number(/__chunk_(\d+)$/.exec(stated.evidence_chunk_id!)![1])
    const link = within(details).getByRole('link', { name: /Open the source passage/ })
    expect(link.getAttribute('href')).toContain(`passage=${n}`)
  })

  it('a relation computed from dates is labelled inferred and links both events’ passages', async () => {
    const g = await openGraph()
    const computed = relations.find((r) => r.basis === 'date_comparison')!
    fireEvent.click(g.querySelector(`[data-relation="${relationKey(computed)}"]`)!)
    const details = screen.getByTestId('graph-details')
    expect(details.textContent).toMatch(/inferred, not stated/)
    expect(within(details).getAllByRole('link')).toHaveLength(2)
    fireEvent.click(within(details).getByRole('button', { name: 'Close details' }))
    expect(screen.queryByTestId('graph-details')).toBeNull()
  })

  it('entity types are off by default; turning on courts adds court nodes linked to the events naming them', async () => {
    const g = await openGraph()
    expect(g.querySelectorAll('[data-entity]')).toHaveLength(0)
    expect(g.querySelectorAll('[data-node]')).toHaveLength(thisCase.length)
    const courts = collectEntities(thisCase, ['courts'])
    fireEvent.click(within(screen.getByRole('group', { name: 'Show entities in the graph' })).getByRole('button', { name: /Courts/ }))
    const nodes = g.querySelectorAll('[data-entity="courts"]')
    expect(nodes).toHaveLength(Math.min(courts.length, 12))
    fireEvent.click(nodes[0])
    const details = screen.getByTestId('graph-details')
    expect(details.textContent).toContain(courts[0].name)
    // Every listed event really names that court in its entities.
    for (const id of courts[0].eventIds) {
      const e = thisCase.find((x) => x.event_id === id)!
      expect(e.entities.courts.map((c) => c.toLowerCase())).toContain(courts[0].name.toLowerCase())
    }
    expect(details.textContent).toMatch(/does not mean it decided/)
  })

  it('the year filter keeps events overlapping the range and can drop undated events', async () => {
    const g = await openGraph()
    fireEvent.change(screen.getByLabelText('From year'), { target: { value: '1982' } })
    fireEvent.change(screen.getByLabelText('To year'), { target: { value: '1983' } })
    const inRange = thisCase.filter((e) => e.event_date && +e.event_date.slice(0, 4) >= 1982 && +e.event_date.slice(0, 4) <= 1983)
    const undated = thisCase.filter((e) => !e.event_date)
    expect(g.querySelectorAll('[data-node]')).toHaveLength(inRange.length + undated.length)
    expect(screen.getByText(`${inRange.length + undated.length} of ${thisCase.length} events shown`)).toBeTruthy()
    fireEvent.click(screen.getByRole('switch', { name: 'Include undated events' }))
    expect(g.querySelectorAll('[data-node]')).toHaveLength(inRange.length)
    fireEvent.click(screen.getByRole('button', { name: 'Clear time filter' }))
    expect(g.querySelectorAll('[data-node]')).toHaveLength(thisCase.length)
  })

  it('the table names what each date is (judgment vs order vs hearing)', async () => {
    await openGraph()
    fireEvent.click(within(screen.getByRole('radiogroup', { name: 'View' })).getByRole('radio', { name: /Table/ }))
    const table = await screen.findByRole('table')
    expect(table.textContent).toContain('Judgment date')
    expect(table.textContent).toContain('Hearing date')
    expect(table.textContent).toContain('Order / decision date')
  })

  it('offers the six graph questions in the Events tab', async () => {
    await openGraph()
    for (const q of [
      'What happened before the final judgment?', 'What happened after the acquittal?', 'Which court issued the order?',
      'What was the sequence of proceedings?', 'Which earlier cases were cited?', 'What changed between the two decisions?',
    ]) expect(screen.getByRole('button', { name: q })).toBeTruthy()
  })
})

describe('case graph view in the Events tab', () => {
  it('opens from ?view=casegraph and from the view switcher, keeping the other views', async () => {
    api.graph.mockResolvedValue(graph)
    const { default: CaseViewerPage } = await import('@/pages/CaseViewerPage')
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[`/cases/${CASE_ID}?tab=events&view=casegraph`]}>
          <Routes><Route path="/cases/:caseId" element={<CaseViewerPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const kg = await screen.findByTestId('knowledge-graph', {}, { timeout: 10_000 })
    expect(kg.querySelectorAll('[data-kg-node]').length).toBe(graph.case_graph!.nodes.length)
    // The event filters belong to the event views; the case graph has its own.
    expect(screen.queryByRole('group', { name: 'Filter by category' })).toBeNull()
    fireEvent.click(screen.getByRole('radio', { name: /Timeline/ }))
    expect(await screen.findByRole('group', { name: 'Filter by category' })).toBeTruthy()
  })
})

describe('which-court answers (real backend output)', () => {
  const view = (a: unknown) => render(<MemoryRouter><TemporalAnswerView answer={a as TemporalAnswer} /></MemoryRouter>)

  it('shows the court the sentence names as acting, with the sentence and passage link', () => {
    view(courtAnswer)
    expect(screen.getByText('Which court')).toBeTruthy()
    expect(screen.getByTestId('event-court').textContent).toContain('Court of Sessions')
    expect(screen.getByRole('link', { name: 'View source passage' })).toBeTruthy()
    expect(screen.getByText(/Rule-based attribution/)).toBeTruthy()
  })

  it('when no sentence names the acting court, says so and lists the merely-mentioned court as not attributed', () => {
    view(courtEmpty)
    expect(screen.getByText('Court not stated in the evidence')).toBeTruthy()
    expect(screen.queryByTestId('event-court')).toBeNull()
    expect(screen.getByText(/mentions Court of Sessions but does not say it issued/)).toBeTruthy()
  })
})
