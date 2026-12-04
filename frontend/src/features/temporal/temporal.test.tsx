// @vitest-environment jsdom
// Module A/B/C UI: temporal graph layout, temporal answer view and the
// claim-level verification panel (pure components, no API).
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { LegalEvent, TemporalAnswer, TemporalRelation, VerificationRecord } from '@/types'
import { formatEventDate, laneOf, layoutGraph, sortKey } from './layout'
import { TemporalAnswerView } from './TemporalAnswerView'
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

describe('temporal graph layout', () => {
  it('orders dated events chronologically and shares columns for the same date', () => {
    const events = [ev('E3', '1983-04-16'), ev('E1', '1968-06-03'), ev('E2', '1983-04-16', 'ORDER_PASSED')]
    const layout = layoutGraph(events, [])
    const col = Object.fromEntries(layout.nodes.map((n) => [n.event.event_id, n.column]))
    expect(col.E1).toBeLessThan(col.E3)
    expect(col.E2).toBe(col.E3)
    expect(layout.columns.map((c) => c.label)).toEqual(['1968-06-03', '1983-04-16'])
  })

  it('places an undated event next to the event its cue points to', () => {
    const events = [ev('E1', '1983-03-31'), ev('E2', null, 'ORDER_PASSED', { cue: { text: 'on that date', relation: 'SIMULTANEOUS', antecedent: 'E1' } }), ev('E3', '1990-01-01')]
    const layout = layoutGraph(events, [])
    const col = Object.fromEntries(layout.nodes.map((n) => [n.event.event_id, n.column]))
    expect(col.E2).toBe(col.E1)
    expect(layout.undatedFrom).toBeNull()
  })

  it('puts unanchored undated events after all dated ones', () => {
    const layout = layoutGraph([ev('E1', '1983-03-31'), ev('E2', null)], [])
    const n2 = layout.nodes.find((n) => n.event.event_id === 'E2')!
    expect(n2.dated).toBe(false)
    expect(n2.column).toBeGreaterThan(0)
    expect(layout.undatedFrom).not.toBeNull()
  })

  it('keeps only edges whose both ends are shown', () => {
    const rel: TemporalRelation = { source: 'E1', target: 'E9', relation: 'BEFORE', basis: 'date_comparison', cue: null, evidence: '', evidence_chunk_id: null, confidence: 1 }
    expect(layoutGraph([ev('E1', '1990-01-01')], [rel]).edges).toHaveLength(0)
  })

  it('sort keys and labels respect precision', () => {
    expect(sortKey(ev('E1', '1983'))).toBe('1983-01-01')
    expect(formatEventDate({ event_date: '1983', date_precision: 'year', date_qualifier: null })).toBe('1983 (year precision)')
    expect(formatEventDate({ event_date: null, date_precision: 'unknown', date_qualifier: null })).toBe('Date not stated')
    expect(laneOf('APPEAL_FILED')).toBe(0)
    expect(laneOf('UNKNOWN_TYPE')).toBe(4)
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
    expect(screen.getByText(/E4 Acquittal/)).toBeTruthy()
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
    <VerificationSummary record={RECORD} filter={null} onFilter={() => {}} show onShow={() => {}} hasMarkers />
  </MemoryRouter>
)

describe('VerificationSummary', () => {
  it('summarises statuses and reveals per-claim evidence', () => {
    render(summary())
    expect(screen.getByTestId('verification-summary').textContent).toMatch(/1 of 2\s*claims supported/)
    fireEvent.click(screen.getByRole('button', { name: /Claim-by-claim details/ }))
    const rows = document.querySelectorAll('li[data-status]')
    expect(Array.from(rows).map((r) => r.getAttribute('data-status'))).toEqual(['SUPPORTED', 'UNSUPPORTED'])
    expect(screen.getByText(/the cited source does not support it/)).toBeTruthy()
    expect(screen.getByText(/not found in evidence: date 'October 16, 1985'/)).toBeTruthy()
  })

  it('lets the user see the original draft', () => {
    render(summary())
    fireEvent.click(screen.getByRole('button', { name: /Claim-by-claim details/ }))
    fireEvent.click(screen.getByText('Show original draft'))
    expect(screen.getByText('Draft before verification').parentElement!.textContent).toMatch(/released on October 16, 1985/)
  })
})
