// @vitest-environment jsdom
// Temporal knowledge graph + timeline corrections on REAL extractor output
// (Rudul Sah v. State of Bihar, 1983): the axis covers 1967–1983, grouped
// events open as a list with date certainty / category / confidence / source,
// the case graph shows typed nodes and evidence-backed edges, and the new
// answer kinds (sequence of proceedings, what changed, cited cases) render.
// Fixtures are backend output (app.services.temporal); nothing is invented here.
import { createRef } from 'react'
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { CaseGraph, LegalEvent, TemporalAnswer, TemporalRelation } from '@/types'
import graph from './__fixtures__/rudul_graph.json'
import changeAnswer from './__fixtures__/rudul_change_answer.json'
import citedAnswer from './__fixtures__/rudul_cited_answer.json'
import ordersAnswer from './__fixtures__/rudul_orders_court_answer.json'
import { formatDateLabel } from './eventModel'
import { buildTimeline, timeTicks } from './timelineModel'
import { TimelineView } from './TimelineView'
import KnowledgeGraphView from './KnowledgeGraphView'
import { TemporalAnswerView } from './TemporalAnswerView'

afterEach(cleanup)

// jsdom has no CSS.escape: find an edge element by exact attribute value.
const edgeEl = (c: HTMLElement, id: string) => Array.from(c.querySelectorAll('[data-kg-edge]')).find((n) => n.getAttribute('data-kg-edge') === id)!

const events = (graph.events as unknown as LegalEvent[]).filter((e) => e.narrative_scope === 'this_case')
const relations = graph.relations as unknown as TemporalRelation[]
const caseGraph = graph.case_graph as unknown as CaseGraph
const CASE_ID = graph.case_id

describe('timeline data corrections (Rudul Sah)', () => {
  it('has the acquittal once, dated 3 June 1968', () => {
    const acq = events.filter((e) => e.event_type === 'ACQUITTAL')
    expect(acq).toHaveLength(1)
    expect(acq[0].event_date).toBe('1968-06-03')
  })

  it('axis domain covers the earliest (25.3.67) and latest (1 Aug 1983) events', () => {
    const model = buildTimeline(events)
    expect(model.min).toBeLessThanOrEqual(Date.UTC(1967, 2, 25))
    expect(model.max).toBeGreaterThanOrEqual(Date.UTC(1983, 7, 1))
    expect(new Date(model.min).getUTCFullYear()).toBe(1967)
    expect(new Date(model.max).getUTCFullYear()).toBe(1983)
  })

  it.each([300, 600, 900, 1400])('labels the first and last year at %ipx', (px) => {
    const model = buildTimeline(events)
    const ticks = timeTicks(model.min, model.max, px / (model.max - model.min), 76, 1967)
    const labels = ticks.map((t) => t.label)
    expect(labels[0]).toBe('1967')
    expect(labels).toContain('1983')
  })
})

describe('grouped events on the timeline', () => {
  const renderTimeline = () => {
    const model = buildTimeline(events)
    return render(
      <MemoryRouter>
        <TimelineView model={model} relations={relations} selectedId={null} onSelect={() => {}} isDimmed={() => false}
          highlighted={null} conflictIds={new Set()} showAllRelations={false} svgRef={createRef()}
          passageHref={(e) => (e.source_passage.chunk_index != null ? `/cases/${CASE_ID}/source?passage=${e.source_passage.chunk_index}` : null)} />
      </MemoryRouter>,
    )
  }

  it('opens a group as a list with date certainty, category, confidence, details and the source passage', () => {
    const { container } = renderTimeline()
    const group = Array.from(container.querySelectorAll('[data-mark]')).find((m) => m.getAttribute('data-event-ids')!.includes(','))
    expect(group, 'the 1982–83 proceedings are close together and should be grouped').toBeTruthy()
    const ids = group!.getAttribute('data-event-ids')!.split(',')
    fireEvent.click(group!)
    const list = screen.getByTestId('cluster-list')
    const items = within(list).getAllByTestId('cluster-item')
    expect(items).toHaveLength(ids.length)
    for (const item of items) {
      expect(item.textContent).toMatch(/confidence \d+%/)
      expect(item.textContent).toMatch(/Exact date|Approximate date|Month only|Year only|Date range|No stated date|placed by/)
      expect(within(item).getByRole('button', { name: 'Details' })).toBeTruthy()
      expect(within(item).getByRole('link', { name: /Source passage/ }).getAttribute('href')).toMatch(/source\?passage=\d+/)
    }
  })

  it('marks the "first week of August 1983" hearing as approximate', () => {
    const e17 = events.find((e) => e.temporal_expression?.toLowerCase().includes('first week'))
    expect(e17?.date_qualifier).toBe('approximate')
    const { container } = renderTimeline()
    const mark = Array.from(container.querySelectorAll('[data-mark]')).find((m) => m.getAttribute('data-event-ids')!.split(',').includes(e17!.event_id))!
    if (!mark.getAttribute('data-event-ids')!.includes(',')) {
      expect(mark.querySelector('[data-approximate]')).toBeTruthy()
    } else {
      fireEvent.click(mark)
      const item = within(screen.getByTestId('cluster-list')).getAllByTestId('cluster-item').find((li) => li.getAttribute('data-date-kind') === 'approximate')
      expect(item?.textContent).toContain('first week of August 1983')
    }
  })
})

describe('case knowledge graph (real backend output)', () => {
  const view = (g: CaseGraph | null = caseGraph) =>
    render(<MemoryRouter><KnowledgeGraphView graph={g} caseId={CASE_ID} caseName="Rudul Sah v. State of Bihar and Another" /></MemoryRouter>)

  it('draws every node type the judgment supports and every edge', () => {
    const { container } = view()
    const nodes = container.querySelectorAll('[data-kg-node]')
    expect(nodes).toHaveLength(caseGraph.nodes.length)
    expect(container.querySelectorAll('[data-kg-edge]')).toHaveLength(caseGraph.edges.length)
    const types = new Set(Array.from(nodes).map((n) => n.getAttribute('data-node-type')))
    for (const t of ['case', 'court', 'judge', 'party', 'order', 'event', 'statute']) expect(types.has(t)).toBe(true)
  })

  it('every edge has a basis and at least one evidence passage', () => {
    for (const e of caseGraph.edges) {
      expect(['stated_in_text', 'computed_from_dates', 'document_header', 'editorial_citator']).toContain(e.basis)
      expect(e.evidence.length).toBeGreaterThan(0)
    }
  })

  it('opens an edge with its basis, quoted evidence and a link to the passage', () => {
    const { container } = view()
    const edge = caseGraph.edges.find((e) => e.type === 'COURT_ISSUED_ORDER' && e.source === 'COURT:court of sessions')!
    fireEvent.click(edgeEl(container, edge.id))
    const details = screen.getByTestId('kg-details')
    expect(details.textContent).toContain('Court of Sessions')
    expect(screen.getByTestId('kg-basis').textContent).toBe('Stated in the judgment')
    expect(within(details).getByTestId('kg-evidence').textContent).toContain('acquitted by the Court of Sessions')
    expect(within(details).getByRole('link', { name: /Passage 9/ }).getAttribute('href')).toContain('passage=9')
  })

  it('links the judgment itself to the court named in the header, marked as from the header', () => {
    const { container } = view()
    const edge = caseGraph.edges.find((e) => e.type === 'COURT_ISSUED_ORDER' && e.target === 'E001')!
    expect(edge.basis).toBe('document_header')
    fireEvent.click(edgeEl(container, edge.id))
    expect(screen.getByTestId('kg-basis').textContent).toMatch(/header/)
  })

  it('shows later cases from the citator note as editorial, pointing at this case', () => {
    const { container } = view()
    const edge = caseGraph.edges.find((e) => e.type === 'CASE_REFERENCES_CASE')!
    expect(edge.target.startsWith('CASE:upload_')).toBe(true)
    fireEvent.click(edgeEl(container, edge.id))
    expect(screen.getByTestId('kg-basis').textContent).toMatch(/Editorial citator note/)
  })

  it('opens a node with its date certainty and its relationships', () => {
    const { container } = view()
    fireEvent.click(container.querySelector('[data-kg-node="E004"]')!)
    const details = screen.getByTestId('kg-details')
    expect(details.textContent).toContain(formatDateLabel('1968-06-03'))
    expect(details.textContent).toContain('Exact date')
    expect(within(details).getByRole('button', { name: /Court of Sessions issued Acquittal/ })).toBeTruthy()
  })

  it('filters by node type and by year', () => {
    const { container } = view()
    fireEvent.click(screen.getByRole('button', { name: /^Judge \(3\)/ }))
    expect(container.querySelectorAll('[data-node-type="judge"]')).toHaveLength(0)
    fireEvent.change(screen.getByLabelText('From year'), { target: { value: '1983' } })
    expect(container.querySelector('[data-kg-node="E004"]')).toBeNull() // 1968
    expect(container.querySelector('[data-kg-node="E001"]')).toBeTruthy() // 1983
    expect(container.querySelector('[data-kg-node="E007"]')).toBeTruthy() // undated orders stay visible
  })

  it('shows the notes (single opinion, no body citations) and an empty state without a graph', () => {
    view()
    expect(screen.getByText(/Single opinion/)).toBeTruthy()
    expect(screen.getByText(/cites no other case/)).toBeTruthy()
    cleanup()
    view(null)
    expect(screen.getByTestId('kg-empty')).toBeTruthy()
  })
})

describe('new answer kinds (real backend output)', () => {
  const view = (a: unknown) => render(<MemoryRouter><TemporalAnswerView answer={a as TemporalAnswer} /></MemoryRouter>)

  it('"What changed between the two decisions?" lists consecutive decisions with what happened between', () => {
    view(changeAnswer)
    expect(screen.getByText('What changed')).toBeTruthy()
    const segs = within(screen.getByTestId('change-segments')).getAllByRole('listitem').filter((li) => li.parentElement === screen.getByTestId('change-segments'))
    expect(segs).toHaveLength((changeAnswer as unknown as TemporalAnswer).segments!.length)
    expect(segs[0].textContent).toContain('88 days apart')
    expect(screen.getByText(/does not compare what the decisions held/)).toBeTruthy()
  })

  it('"Which earlier cases were cited?" keeps later citing cases apart from cited cases', () => {
    view(citedAnswer)
    expect(screen.queryByText('Cases cited in this judgment')).toBeNull()
    expect(screen.getByText(/Later cases citing this judgment/)).toBeTruthy()
    expect(screen.getByTestId('answer-references').textContent).toContain('1986 SC 494')
    expect(screen.getByText(/does not prove no case is cited/)).toBeTruthy()
  })

  it('"Which court issued the order?" answers per order and explains unattributed ones', () => {
    view(ordersAnswer)
    const courts = screen.getAllByTestId('event-court').map((n) => n.textContent)
    expect(courts.some((c) => c?.includes('Court of Sessions'))).toBe(true)
    expect(courts.some((c) => c?.includes('Supreme Court of India (this bench)'))).toBe(true)
    const notes = screen.getAllByTestId('court-note').map((n) => n.textContent)
    expect(notes.some((n) => /learned Judge/.test(n ?? ''))).toBe(true)
    expect(notes.some((n) => /header names the court as Supreme Court of India/.test(n ?? ''))).toBe(true)
  })
})
