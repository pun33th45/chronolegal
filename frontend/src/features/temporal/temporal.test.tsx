// @vitest-environment jsdom
// Module A/B/C UI: timeline model, temporal answer view and the
// claim-level verification panel (pure components, no API).
import { createRef } from 'react'
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen, fireEvent, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { LegalEvent, TemporalAnswer, TemporalRelation, VerificationRecord } from '@/types'
import { buildTimeline, clusterLane, longGaps, makeScale, relationFrom, sortKey, timeTicks } from './timelineModel'
import { TemporalAnswerView } from './TemporalAnswerView'
import { TimelineView } from './TimelineView'
import { spanSummary } from './eventModel'
import { VerificationSummary } from '@/features/chat/VerificationSummary'

afterEach(cleanup)

function ev(id: string, date: string | null, type = 'HEARING', extra: Partial<LegalEvent> = {}): LegalEvent {
  return {
    event_id: id, event_type: type, event_label: type, event_description: `desc ${id}`, trigger: null,
    event_date: date, event_date_end: null, date_precision: date ? (date.length === 4 ? 'year' : 'day') : 'unknown',
    date_qualifier: null, temporal_expression: null, entities: {}, source_document: { case_id: 'c', case_name: 'C' },
    source_passage: { chunk_id: 'c__chunk_1', chunk_index: 1, page_number: null, sentence: 's' }, confidence: 0.9,
    confidence_basis: {}, narrative_scope: 'this_case', doc_position: Number(id.slice(1)), cue: null,
    extraction_method: 'rule', ...extra,
  }
}

const DAY = 86_400_000
describe('timeline model', () => {
  it('orders dated events chronologically and keeps only lanes that have events', () => {
    const m = buildTimeline([ev('E3', '1983-04-16'), ev('E1', '1968-06-03', 'ACQUITTAL'), ev('E2', '1983-04-16', 'ORDER_PASSED')])
    expect(m.placed.map((p) => p.event.event_id)).toEqual(['E1', 'E2', 'E3']) // same date: order in the judgment
    expect(m.lanes).toEqual(['court', 'custody'])
    expect(m.anchors).toHaveLength(2)
  })

  it('places an undated event at the event its wording points to, marked as placed by the text', () => {
    const m = buildTimeline([ev('E1', '1983-03-31'), ev('E2', null, 'ORDER_PASSED', { cue: { text: 'on that date', relation: 'SIMULTANEOUS', antecedent: 'E1' } })])
    const e2 = m.placed.find((p) => p.event.event_id === 'E2')!
    expect(e2.t).toBe(Date.UTC(1983, 2, 31))
    expect(e2.date).toBeNull()
    expect(e2.placedBy?.cue).toBe('on that date')
    expect(m.undated).toHaveLength(0)
  })

  it('sends undated events with no anchor to the undated tray, never onto the axis', () => {
    const m = buildTimeline([ev('E1', '1983-03-31'), ev('E2', null)])
    expect(m.placed.map((p) => p.event.event_id)).toEqual(['E1'])
    expect(m.undated.map((e) => e.event_id)).toEqual(['E2'])
  })

  it('proportional scale spaces by elapsed time; compact gives each date an equal step', () => {
    const m = buildTimeline([ev('E1', '1960-01-01'), ev('E2', '1961-01-01'), ev('E3', '1990-01-01')])
    const prop = makeScale(m, 'proportional', 300)
    const comp = makeScale(m, 'compact', 300)
    expect(prop.x(Date.UTC(1961, 0, 1))).toBeLessThan(15)
    expect(comp.x(Date.UTC(1961, 0, 1))).toBe(150)
    expect(comp.t(150)).toBe(Date.UTC(1961, 0, 1))
  })

  it('a year-only date spans the whole year (drawn as a bar)', () => {
    const m = buildTimeline([ev('E1', '1982')])
    expect(m.placed[0].tEnd - m.placed[0].t).toBeGreaterThan(360 * DAY)
    expect(sortKey(ev('E1', '1983'))).toBe('1983-01-01')
  })

  it('clusters marks closer than the minimum gap within a lane', () => {
    const m = buildTimeline([ev('E1', '1980-01-01'), ev('E2', '1980-01-02'), ev('E3', '1990-01-01')])
    const items = m.placed.map((p, i) => ({ p, x: [10, 15, 300][i] }))
    const clusters = clusterLane(items, 22)
    expect(clusters.map((c) => c.items.length)).toEqual([2, 1])
  })

  it('annotates long silences between dated events, largest first', () => {
    const m = buildTimeline([ev('E1', '1968-06-03', 'ACQUITTAL'), ev('E2', '1982-10-16', 'RELEASE'), ev('E3', '1982-11-22'), ev('E4', '1983-08-01')])
    const gaps = longGaps(m.placed)
    expect(gaps[0].label).toBe('14 yr 4 mo')
    expect(gaps).toHaveLength(1)
  })

  it('ticks switch from years to months as you zoom in', () => {
    const t0 = Date.UTC(1960, 0, 1)
    const t1 = Date.UTC(1990, 0, 1)
    const coarse = timeTicks(t0, t1, 900 / (t1 - t0))
    expect(coarse.every((t) => /^\d{4}$/.test(t.label))).toBe(true)
    const fine = timeTicks(Date.UTC(1982, 0, 1), Date.UTC(1983, 0, 1), 900 / (365 * DAY))
    expect(fine.some((t) => /^[A-Z][a-z]{2}$/.test(t.label))).toBe(true)
  })

  it('reads a relation from either end', () => {
    const r: TemporalRelation = { source: 'E1', target: 'E2', relation: 'BEFORE', basis: 'date_comparison', cue: null, evidence: '', evidence_chunk_id: null, confidence: 1 }
    expect(relationFrom('E1', r)).toEqual({ relation: 'BEFORE', other: 'E2' })
    expect(relationFrom('E2', r)).toEqual({ relation: 'AFTER', other: 'E1' })
  })
})

const ANSWER: TemporalAnswer = {
  intent: { kind: 'GAP', anchors: ['acquittal', 'release'], asserted_relation: null },
  question: 'How long between the acquittal and the release?', status: 'answered', case_id: 'c', case_name: 'Rudul Sah',
  anchors: [
    { phrase: 'acquittal', event_id: 'E4', score: 0.55, event_label: 'Acquittal', event_date: '1968-06-03' },
    { phrase: 'release', event_id: 'E5', score: 0.7, event_label: 'Release', event_date: '1982-10-16' },
  ],
  events: [], undetermined: [], relation: null,
  gap: { computable: true, exact: true, days: 5248, breakdown: { years: 14, months: 4, days: 13 } },
  excluded_cited_events: 0, contradictions: [], explanation: '', evidence_chunk_ids: [],
}

describe('TemporalAnswerView', () => {
  it('shows matched anchors and an exact gap', () => {
    render(<MemoryRouter><TemporalAnswerView answer={ANSWER} /></MemoryRouter>)
    expect(screen.getByText(/5248 days/)).toBeTruthy()
    expect(screen.getByText('Acquittal (3 Jun 1968)')).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/bE4b/)
  })

  it('says when an event is not in the judgment', () => {
    const missing = { ...ANSWER, status: 'anchor_not_found', gap: null, anchors: [{ phrase: 'appeal', event_id: null, score: 0, event_label: null, event_date: null }], explanation: 'No event matching "appeal".' }
    render(<MemoryRouter><TemporalAnswerView answer={missing} /></MemoryRouter>)
    expect(screen.getByText('Event not found in this judgment')).toBeTruthy()
    expect(screen.getByText('no matching event')).toBeTruthy()
  })

  it('shows bounds, not a day count, for imprecise dates', () => {
    const approx = { ...ANSWER, gap: { computable: true, exact: false, min_days: 10, max_days: 400, reason: 'only bounds can be given' } }
    render(<MemoryRouter><TemporalAnswerView answer={approx} /></MemoryRouter>)
    expect(screen.getByText(/only bounds can be given/)).toBeTruthy()
    expect(screen.queryByText(/5248/)).toBeNull()
  })

  it('reports an executive authority as not a court, and never lists it as a court', () => {
    const law = {
      event_id: 'E18', event_label: 'Order passed', event_type: 'ORDER_PASSED', event_date: '1982-10-14',
      date_precision: 'day' as const, temporal_expression: 'October 14, 1982', confidence: 0.9,
      event_description: 'the Law Department of the Government of Bihar directed that the petitioner should be released',
      chunk_id: 'c__chunk_9', chunk_index: 9, sentence: 's', courts: [], courts_mentioned: [],
      authorities: ['Law Department of the Government of Bihar'],
    }
    const a: TemporalAnswer = {
      ...ANSWER, intent: { kind: 'COURT', anchors: ['issued the order of release'], asserted_relation: null },
      status: 'answered_not_a_court', gap: null, anchors: [], authority_events: [law],
      explanation: 'The judgment does not state that a court made this direction.',
    }
    render(<MemoryRouter><TemporalAnswerView answer={a} /></MemoryRouter>)
    expect(screen.getByText('Not a court — executive authority')).toBeTruthy()
    const box = screen.getByTestId('authority-events')
    expect(within(box).getByText('Law Department of the Government of Bihar')).toBeTruthy()
    expect(box.textContent).toMatch(/executive authority, not a court/)
    expect(screen.queryByTestId('event-court')).toBeNull()
  })

  it('labels an event stated in a quoted affidavit', () => {
    const a: TemporalAnswer = {
      ...ANSWER, gap: null,
      events: [{
        event_id: 'E12', event_label: 'Order passed', event_type: 'ORDER_PASSED', event_date: '1968-08-30',
        date_precision: 'day', temporal_expression: '30.8.68', confidence: 0.81, event_description: 'order of 30.8.68',
        chunk_id: 'c__chunk_5', chunk_index: 5, sentence: 's',
        attribution: 'stated in the affidavit of Shri Alakh Deo Singh, Jailor, quoted in the judgment',
      }],
    }
    render(<MemoryRouter><TemporalAnswerView answer={a} /></MemoryRouter>)
    expect(screen.getByTestId('event-attribution').textContent).toMatch(/affidavit .* quoted in the judgment/)
  })
})

const RECORD: VerificationRecord = {
  claims: [
    {
      claim_id: 'C1', claim: 'He was acquitted on June 3, 1968.', verification_status: 'SUPPORTED', supporting_passage: 'acquitted ... on June 3, 1968',
      closest_passage: 'acquitted ... on June 3, 1968', document_reference: { doc_number: 1, case_id: 'c', case_name: 'Rudul Sah', chunk_id: 'c__chunk_9' },
      confidence: 0.97, support_score: 0.97, scores: { entailment: 0.99, contradiction: 0, max_contradiction: 0, fact_coverage: 1, content_coverage: 1 },
      missing_facts: [], contradicted: false, cited_documents: [1], invalid_citations: [], supporting_documents: [1], citation_correct: true, method: 'nli',
    },
    {
      claim_id: 'C2', claim: 'He was released on October 16, 1985.', verification_status: 'UNSUPPORTED', supporting_passage: null,
      closest_passage: 'released on October 16, 1982', document_reference: { doc_number: 1, case_id: 'c', case_name: 'Rudul Sah', chunk_id: 'c__chunk_9' },
      confidence: 0.85, support_score: 0.15, scores: { entailment: 0.0, contradiction: 0.99, max_contradiction: 0.99, fact_coverage: 0, content_coverage: 1 },
      missing_facts: ["date 'October 16, 1985'"], contradicted: true, cited_documents: [1], invalid_citations: [], supporting_documents: [], citation_correct: false, method: 'nli',
    },
  ],
  skipped_statements: [],
  summary: { total_claims: 2, supported: 1, partially_supported: 0, unsupported: 1, support_rate: 0.5, unsupported_rate: 0.5, cited_claims: 2, citation_correctness: 0.5, uncited_claims: 0, method: 'nli', model: 'nli-model', latency_ms: 120, claims_truncated: 0 },
  original_answer: 'He was acquitted on June 3, 1968 [1]. He was released on October 16, 1985 [1].',
  verified_answer: 'He was acquitted on June 3, 1968 [1].',
  corrected: true,
  changes: { removed: 1, marked: 0 },
}

const summary = () => (
  <MemoryRouter>
    <VerificationSummary record={RECORD} filter={null} onFilter={() => {}} hasMarkers />
  </MemoryRouter>
)

describe('VerificationSummary', () => {
  it('summarises statuses and reveals per-claim evidence', () => {
    render(summary())
    expect(screen.getByTestId('verification-summary').textContent).toMatch(/1 of 2\s*claims supported/)
    // Claim-by-claim details are open as soon as the report is shown.
    expect(screen.getByRole('button', { name: /Claim-by-claim details/ }).getAttribute('aria-expanded')).toBe('true')
    const rows = document.querySelectorAll('li[data-status]')
    expect(Array.from(rows).map((r) => r.getAttribute('data-status'))).toEqual(['SUPPORTED', 'UNSUPPORTED'])
    expect(screen.getByText(/the cited source does not support it/)).toBeTruthy()
    expect(screen.getByText(/not found in evidence: date 'October 16, 1985'/)).toBeTruthy()
  })

  it('lets the user see the original draft', () => {
    render(summary())
    fireEvent.click(screen.getByText('Show original draft'))
    expect(screen.getByText('Draft before verification').parentElement!.textContent).toMatch(/released on October 16, 1985/)
  })

  it('says why a claim supported only by a dissent was rejected', () => {
    const issue = "attribution: the claim reports the Court, but the text that supports it is not - this text is in KHANNA, J.'s dissenting opinion, not the judgment of the Court"
    const dissent: VerificationRecord = {
      ...RECORD,
      claims: [{
        ...RECORD.claims[1], claim_id: 'C3', claim: 'The Court held that the State has no power to deprive a person of liberty.',
        contradicted: false, missing_facts: [], unsupported_reason: 'attribution_mismatch',
        speaker: { claim: 'court', evidence: 'dissent', note: null, issue },
      }],
    }
    render(<MemoryRouter><VerificationSummary record={dissent} filter={null} onFilter={() => {}} hasMarkers /></MemoryRouter>)
    expect(screen.getByTestId('claim-speaker-issue').textContent).toMatch(/dissenting opinion, not the judgment of the Court/)
    expect(screen.queryByText(/not found in evidence/)).toBeNull()
  })
})

describe('T4: dates are never written finer than the judgment states them', () => {
  it('header summary: a year-only first or last event shows the year alone', () => {
    expect(spanSummary([ev('E1', '2010'), ev('E2', '2015')])).toMatchObject({ from: '2010', to: '2015' })
    expect(spanSummary([ev('E1', '1967-03-25'), ev('E2', '1983-08')])).toMatchObject({ from: 'Mar 1967', to: 'Aug 1983' })
    expect(spanSummary([ev('E1', '1968-06-03/1982')])).toMatchObject({ from: 'Jun 1968', to: '1982' })
  })

  it('compact axis labels a year-only date "2010", not "1 Jan 2010", and a month-only date "May 2012"', () => {
    const model = buildTimeline([ev('E1', '2010'), ev('E2', '2012-05'), ev('E3', '2015-03-04')])
    const { container } = render(
      <TimelineView model={model} relations={[]} selectedId={null} onSelect={() => {}} isDimmed={() => false}
        highlighted={null} conflictIds={new Set()} showAllRelations={false} svgRef={createRef()} />,
    )
    fireEvent.click(screen.getByRole('radio', { name: /Compact/ }))
    const text = container.textContent ?? ''
    expect(text).toContain('May 2012')
    expect(text).toContain('4 Mar 2015')
    expect(text).not.toMatch(/1 Jan 2010|1 May 2012/)
  })
})

describe('T3: timeline popups are not clipped by a short plot', () => {
  const view = (events: LegalEvent[]) => render(
    <TimelineView model={buildTimeline(events)} relations={[]} selectedId={null} onSelect={() => {}} isDimmed={() => false}
      highlighted={null} conflictIds={new Set()} showAllRelations={false} svgRef={createRef()} />,
  )

  it('one lane: the hover card and the same-date list render outside the clipping plot box', () => {
    // Three hearings on one day and one later: a single lane, so the plot is only ~126 px tall.
    const { container } = view([ev('E1', '1980-01-05'), ev('E2', '1980-01-05'), ev('E3', '1980-01-05'), ev('E4', '1983-02-01')])
    const marks = Array.from(container.querySelectorAll('[data-mark]'))
    const single = marks.find((m) => m.getAttribute('data-event-ids') === 'E4')!
    fireEvent.mouseEnter(single)
    const tip = screen.getByRole('tooltip')
    expect(tip.closest('.overflow-hidden')).toBeNull()
    fireEvent.mouseLeave(single)
    const cluster = marks.find((m) => m.getAttribute('data-event-ids')?.split(',').length === 3)!
    fireEvent.click(cluster)
    const list = screen.getByRole('dialog', { name: 'Events on the same date' })
    expect(list.closest('.overflow-hidden')).toBeNull()
    fireEvent.keyDown(within(list).getAllByRole('button')[1], { key: 'Escape' })
    expect(screen.queryByRole('dialog', { name: 'Events on the same date' })).toBeNull()
  })
})
