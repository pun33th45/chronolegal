// @vitest-environment jsdom
// Large judgments: the timeline and graph must stay usable with 200+ events.
// Synthetic events here exist only in this test, never in the UI.
import { createRef } from 'react'
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render } from '@testing-library/react'
import type { LegalEvent, TemporalRelation } from '@/types'
import { buildTimeline } from './timelineModel'
import { TimelineView } from './TimelineView'
import { GraphView } from './GraphView'

afterEach(cleanup)

const TYPES = ['HEARING', 'ORDER_PASSED', 'PETITION_FILED', 'ARREST', 'COMMUNICATION', 'JUDGMENT_DELIVERED', 'OTHER']
function many(n: number): LegalEvent[] {
  return Array.from({ length: n }, (_, i) => {
    const d = new Date(Date.UTC(1950, 0, 1) + i * 37 * 86_400_000).toISOString().slice(0, 10)
    return {
      event_id: `E${i}`, event_type: TYPES[i % TYPES.length], event_label: TYPES[i % TYPES.length], event_description: `event ${i}`,
      trigger: null, event_date: i % 9 === 0 ? null : d, event_date_end: null, date_precision: i % 9 === 0 ? 'unknown' : 'day',
      date_qualifier: null, temporal_expression: null, entities: {}, source_document: { case_id: 'c', case_name: 'C' },
      source_passage: { chunk_id: null, chunk_index: i, page_number: null, sentence: `s${i}` }, confidence: 0.8,
      confidence_basis: {}, narrative_scope: 'this_case', doc_position: i, cue: null, extraction_method: 'rule',
    }
  })
}

describe('250 events', () => {
  const events = many(250)
  const relations: TemporalRelation[] = events.slice(1).map((e, i) => ({
    source: events[i].event_id, target: e.event_id, relation: 'BEFORE', basis: 'date_comparison', cue: null, evidence: '', evidence_chunk_id: null, confidence: 1,
  }))

  it('timeline clusters dense stretches instead of overlapping marks, and renders quickly', () => {
    const model = buildTimeline(events)
    const t0 = performance.now()
    const { container } = render(
      <TimelineView model={model} relations={relations} selectedId={null} onSelect={() => {}} isDimmed={() => false}
        highlighted={null} conflictIds={new Set()} showAllRelations={false} svgRef={createRef()} />,
    )
    const ms = performance.now() - t0
    const marks = container.querySelectorAll('[data-mark]')
    const ids = Array.from(marks).flatMap((m) => m.getAttribute('data-event-ids')!.split(','))
    expect(ids).toHaveLength(model.placed.length) // every dated event is reachable
    expect(marks.length).toBeLessThan(model.placed.length) // dense stretches are clustered
    expect(ms).toBeLessThan(3000)
  })

  it('graph lays out and renders every event', () => {
    const t0 = performance.now()
    const { container } = render(
      <GraphView events={events} relations={relations} selectedId={null} onSelect={() => {}} isDimmed={() => false}
        highlighted={null} conflictIds={new Set()} svgRef={createRef()} />,
    )
    expect(container.querySelectorAll('[data-node]')).toHaveLength(250)
    expect(performance.now() - t0).toBeLessThan(5000)
  })
})
