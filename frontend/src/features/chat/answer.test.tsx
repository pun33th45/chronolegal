// @vitest-environment jsdom
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Citation, ClaimVerification, Message, VerificationRecord } from '@/types'
import verification from '@/features/temporal/__fixtures__/rudul_verification.json'
import temporal from '@/features/temporal/__fixtures__/rudul_temporal_answer.json'
import { answerKind, buildDisplayAnswer, stripVerificationText } from './answerModel'
import { AssistantMessage } from './AssistantMessage'
import type { EvidenceSelection } from './AnswerContext'
import { EvidencePanel } from './EvidencePanel'

const FULL_PASSAGE =
  'The petitioner was detained in the Muzaffarpur Central Jail. Though the petitioner was acquitted by the Court of Sessions, ' +
  'Muzaffarpur, Bihar, on June 3, 1968 he was released from the jail on October 16, 1982, that is to say, more than 14 years after he was acquitted.'

vi.mock('@/services/api', () => ({
  casesApi: { getPassage: vi.fn(async () => ({ chunk_index: 9, content: FULL_PASSAGE, section_header: null, page_number: 2, start_char: null, end_char: null })) },
  feedbackApi: { submit: vi.fn() },
}))

afterEach(cleanup)

const record = verification as unknown as VerificationRecord
const citation = (rank: number, content: string): Citation => ({
  rank, case_id: temporal.case_id, case_name: temporal.case_name, chunk_id: `${temporal.case_id}__chunk_${8 + rank}`,
  content, similarity_score: 0.8, relevance_score: 0.8, page_number: 2, court: 'Supreme Court of India', date: '1983-08-01', acts: null,
})
const CITATIONS = [citation(1, FULL_PASSAGE.slice(0, 120)), citation(2, 'Passage two.'), citation(3, 'On April 16, 1983, Shri Alakh Deo Singh, Jailor, filed an affidavit.')]

const msg = (content: string, verificationRecord: VerificationRecord | null, citations = CITATIONS): Message => ({
  id: 'm1', conversation_id: 'c1', role: 'assistant', content, citations, token_count: null, latency_ms: 1200,
  created_at: '2026-12-01T00:00:00Z', analysis: { verification: verificationRecord, temporal: null },
})

/** The page's wiring: answer + evidence panel sharing one selection. */
function Harness({ message }: { message: Message }) {
  const [sel, setSel] = useState<EvidenceSelection | null>(null)
  const target = sel ? { rank: sel.rank, claimIndex: sel.claimIndex, citations: message.citations ?? [], record: message.analysis?.verification ?? null } : null
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <AssistantMessage message={message} question="When was he released?" scopeName={null} selected={sel} onOpenEvidence={setSel} />
        <EvidencePanel target={target} onClose={() => setSel(null)} />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

// The answer from the screenshot: saved before the backend table fix, with
// the partial-support marker after the header's last pipe.
const BROKEN_SAVED_TABLE = [
  '**Chronological timeline**',
  '',
  '| Date | Event | Source | *(only partly supported by the cited passages)*',
  '|------|-------|--------|',
  '| 25 March 1967 | Rudul Sah was received from Hazaribagh Central Jail | [6] | *(only partly supported by the cited passages)*',
  '| 3 June 1968 | Rudul Sah was acquitted by the Court of Sessions | [7] |',
  '',
  '*Evidence check: 1 statement(s) from the draft answer were removed because the retrieved passages do not establish them.*',
].join('\n')

describe('markdown tables in answers', () => {
  it('renders a saved answer whose table was broken by inline verification text as a real table', () => {
    render(<Harness message={msg(BROKEN_SAVED_TABLE, null)} />)
    const article = screen.getByRole('article', { name: 'Answer' })
    const table = within(article).getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(['Date', 'Event', 'Source'])
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(article.textContent).not.toMatch(/only partly supported|Evidence check/)
    // Wide tables scroll inside their own focusable region.
    expect(table.closest('.answer-table')?.getAttribute('tabindex')).toBe('0')
  })

  it('rebuilds a table answer from the draft: unsupported row removed whole, claims marked inside cells', () => {
    const draft = '| Date | Event | Source |\n|---|---|---|\n| 3 June 1968 | Rudul Sah was acquitted by the Court of Sessions | [1] |\n| 1984 | The State paid compensation | [2] |\n'
    const row1 = draft.indexOf('3 June'), row1End = draft.indexOf('[1]') + 3
    const row2 = draft.indexOf('1984'), row2End = draft.indexOf('[2]') + 3
    const claim = (id: string, status: ClaimVerification['verification_status'], span: [number, number]) => ({
      ...record.claims[0], claim_id: id, verification_status: status, span, block: 'table_row',
    }) as unknown as ClaimVerification
    const rec = { ...record, original_answer: draft, claims: [claim('C1', 'PARTIALLY_SUPPORTED', [row1, row1End]), claim('C2', 'UNSUPPORTED', [row2, row2End])],
      summary: { ...record.summary, total_claims: 2, supported: 0, partially_supported: 1, unsupported: 1 }, verified_answer: 'x' }
    const d = buildDisplayAnswer('ignored', rec)
    expect(d.removed.map((c) => c.claim_id)).toEqual(['C2'])
    expect(d.plain).not.toContain('compensation')
    render(<Harness message={msg('ignored', rec)} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show verification' }))
    const table = screen.getByRole('table')
    expect(within(table).getAllByRole('row')).toHaveLength(2)
    expect(within(table).getByRole('button', { name: /Claim 1: Partially supported/ })).toBeTruthy()
  })

  it('C2: rebuilds a table saved before the table fix (whole-line spans with pipes, header row a claim) as a valid table', () => {
    // Pre-63ec3a6 records: spans cover whole table lines including the outer pipes, the header
    // row is a claim, and there is no `block` field.
    const draft = '| Date | Event | Source |\n|------|-------|--------|\n| 3 June 1968 | Rudul Sah was acquitted by the Court of Sessions | [1] |\n| 16 October 1982 | He was released from jail | [1] |\n'
    const line = (n: number): [number, number] => {
      const lines = draft.split('\n')
      const s = lines.slice(0, n).join('\n').length + (n ? 1 : 0)
      return [s, s + lines[n].length]
    }
    const claim = (id: string, status: ClaimVerification['verification_status'], span: [number, number]) => {
      const c = { ...record.claims[0], claim_id: id, verification_status: status, span } as unknown as ClaimVerification & { block?: string }
      delete c.block
      return c as ClaimVerification
    }
    const rec = { ...record, original_answer: draft, verified_answer: draft,
      claims: [claim('C1', 'PARTIALLY_SUPPORTED', line(0)), claim('C2', 'SUPPORTED', line(2)), claim('C3', 'PARTIALLY_SUPPORTED', line(3))],
      summary: { ...record.summary, total_claims: 3, supported: 1, partially_supported: 2, unsupported: 0 } }
    render(<Harness message={msg('ignored', rec)} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show verification' }))
    const table = screen.getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(['Date', 'Event', 'Source'])
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(3)
    // Each data row keeps its three cells, with the source chip in the last one and the claim marker inside the row.
    for (const r of rows.slice(1)) {
      const cells = within(r).getAllByRole('cell')
      expect(cells).toHaveLength(3)
      expect(within(cells[2]).getByRole('button', { name: /^Source 1/ })).toBeTruthy()
    }
    expect(within(rows[1]).getByRole('button', { name: /Claim 2: Supported/ })).toBeTruthy()
    expect(within(rows[2]).getByRole('button', { name: /Claim 3: Partially supported/ })).toBeTruthy()
  })

  it('strips only the backend’s exact verification phrases', () => {
    expect(stripVerificationText('A [1]. *(only partly supported by the cited passages)* B.')).toBe('A [1]. B.')
    expect(stripVerificationText('Keep *(only partly)* text.')).toBe('Keep *(only partly)* text.')
  })
})

describe('claim verification badges', () => {
  it('hides the verification report and marks by default; Show/Hide verification toggles them', () => {
    render(<Harness message={msg(record.verified_answer, record)} />)
    const article = screen.getByRole('article', { name: 'Answer' })
    expect(screen.queryByTestId('verification-summary')).toBeNull()
    expect(article.textContent).not.toMatch(/claims supported/)
    expect(within(article).queryAllByRole('button', { name: /^Claim \d+:/ })).toHaveLength(0)
    expect(within(article).queryByTestId('removed-claims')).toBeNull()
    // Citation chips belong to the answer and stay visible.
    expect(within(article).getAllByRole('button', { name: /^Source 1:/ }).length).toBeGreaterThan(0)
    const toggle = within(article).getByRole('button', { name: 'Show verification' })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(toggle)
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    const summary = screen.getByTestId('verification-summary')
    expect(summary.textContent).toMatch(/claims supported/)
    expect(summary.textContent).toMatch(/claims? checked/)
    expect(within(summary).getAllByTestId('claim-evidence').length).toBeGreaterThan(0)
    fireEvent.click(within(article).getByRole('button', { name: 'Hide verification' }))
    expect(screen.queryByTestId('verification-summary')).toBeNull()
    expect(within(article).queryAllByRole('button', { name: /^Claim \d+:/ })).toHaveLength(0)
  })

  it('marks each kept claim with an icon + label, lists the removed one, and never writes status into the text', () => {
    render(<Harness message={msg(record.verified_answer, record)} />)
    const article = screen.getByRole('article', { name: 'Answer' })
    // The removed claim is not in the answer itself (checked before the report,
    // which lists every checked claim, is opened).
    expect(within(article).queryByText(/compensation of Rs/)).toBeNull()
    fireEvent.click(within(article).getByRole('button', { name: 'Show verification' }))
    const markers = within(article).getAllByRole('button', { name: /^Claim \d+: Supported/ })
    expect(markers).toHaveLength(3)
    expect(article.textContent).not.toMatch(/Evidence check|only partly/)
    const note = within(article).getByTestId('removed-claims')
    fireEvent.click(within(note).getByRole('button'))
    expect(note.textContent).toMatch(/compensation of Rs\. 5 lakhs/)
    expect(note.textContent).toMatch(/Why:/)
  })

  it('the summary filter dims other claims, and Hide verification removes all marks', () => {
    render(<Harness message={msg(record.verified_answer, record)} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show verification' }))
    const summary = screen.getByTestId('verification-summary')
    const chip = within(summary).getAllByRole('button', { name: /3 supported/ }).find((b) => b.textContent?.includes('3 supported'))!
    fireEvent.click(chip)
    expect(chip.getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(screen.getByRole('button', { name: 'Hide verification' }))
    expect(screen.queryAllByRole('button', { name: /^Claim \d+:/ })).toHaveLength(0)
  })
})

describe('citation chip → evidence panel', () => {
  it('a chip opens its source in the panel, with the full stored passage', async () => {
    render(<Harness message={msg(record.verified_answer, record)} />)
    expect(screen.getByText('No source selected')).toBeTruthy()
    const chip = within(screen.getByRole('article', { name: 'Answer' })).getAllByRole('button', { name: /^Source 1:/ })[0]
    fireEvent.click(chip)
    const panel = screen.getByTestId('evidence-panel')
    // The full stored passage replaces the 120-character preview.
    await waitFor(() => expect(panel.textContent).toContain('more than 14 years after he was acquitted'))
    expect(within(panel).getByRole('link', { name: /Open in judgment/ }).getAttribute('href')).toContain('/source?passage=9')
    expect(chip.className).toContain('bg-interactive') // selected state
  })

  it('a claim marker opens the passage that best supports it, with that sentence highlighted', async () => {
    render(<Harness message={msg(record.verified_answer, record)} />)
    fireEvent.click(screen.getByRole('button', { name: 'Show verification' }))
    // Claim 1 cites [1], but the verifier's best evidence for it is source [2].
    fireEvent.click(screen.getByRole('button', { name: /^Claim 1: Supported/ }))
    const panel = screen.getByTestId('evidence-panel')
    expect(panel.textContent).toContain('[2]')
    const mark = await waitFor(() => {
      const m = panel.querySelector('mark')
      expect(m).toBeTruthy()
      return m!
    })
    expect(mark.textContent).toMatch(/^petitioner was acquitted by the Court of Sessions/)
    expect(within(panel).getByText(/Claims linked to this passage/)).toBeTruthy()
  })

  it('a number with no retrieved source is shown as plain text, not a button', () => {
    render(<Harness message={msg('Held so [7].', null)} />)
    expect(screen.queryByRole('button', { name: /^Source 7/ })).toBeNull()
    expect(screen.getByTitle('This number does not match a retrieved source')).toBeTruthy()
  })
})

describe('C3: answer kind with the refusal sentence', () => {
  const REFUSAL = 'The uploaded legal corpus does not contain sufficient evidence to answer this question.'
  const withClaims = (statuses: ClaimVerification['verification_status'][]) =>
    ({ ...record, claims: statuses.map((s, i) => ({ ...record.claims[0], claim_id: `C${i}`, verification_status: s })) }) as unknown as VerificationRecord

  it('an answer with established claims is not hidden because the model also appended the refusal', () => {
    const content = `Rudul Sah was acquitted on 3 June 1968 [1]. ${REFUSAL}`
    expect(answerKind({ content, analysis: { verification: withClaims(['SUPPORTED', 'UNSUPPORTED']), temporal: null } })).toBe('factual')
    render(<Harness message={msg(content, withClaims(['SUPPORTED', 'UNSUPPORTED']))} />)
    expect(screen.queryByText(/Not enough evidence/)).toBeNull()
  })

  it('without claim results, cited text is a partial answer; the bare refusal is unanswerable', () => {
    expect(answerKind({ content: `He was acquitted in 1968 [1]. ${REFUSAL}`, analysis: null })).toBe('factual')
    expect(answerKind({ content: REFUSAL, analysis: null })).toBe('unanswerable')
    expect(answerKind({ content: `Some text. ${REFUSAL}`, analysis: { verification: withClaims(['UNSUPPORTED']), temporal: null } })).toBe('unanswerable')
  })
})
