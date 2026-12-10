// @vitest-environment jsdom
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { Citation, Message, VerificationRecord } from '@/types'
import verification from '@/features/temporal/__fixtures__/rudul_verification.json'
import temporal from '@/features/temporal/__fixtures__/rudul_temporal_answer.json'
import { AssistantMessage } from './AssistantMessage'
import type { EvidenceSelection } from './AnswerContext'
import { EvidencePanel } from './EvidencePanel'

// P1-20: verification is hidden until "Show verification", and that includes
// everything a citation click reveals in the evidence panel and passage list.

const FULL_PASSAGE =
  'The petitioner was detained in the Muzaffarpur Central Jail. Though the petitioner was acquitted by the Court of Sessions, ' +
  'Muzaffarpur, Bihar, on June 3, 1968 he was released from the jail on October 16, 1982, that is to say, more than 14 years after he was acquitted.'

vi.mock('@/services/api', () => ({
  casesApi: { getPassage: vi.fn(async () => ({ chunk_index: 9, content: FULL_PASSAGE, section_header: null, page_number: 2, start_char: null, end_char: null })) },
  feedbackApi: { submit: vi.fn() },
}))

afterEach(cleanup)

const baseRecord = verification as unknown as VerificationRecord
const citation = (rank: number, content: string): Citation => ({
  rank, case_id: temporal.case_id, case_name: temporal.case_name, chunk_id: `${temporal.case_id}__chunk_${8 + rank}`,
  content, similarity_score: 0.8, relevance_score: 0.8, page_number: 2, court: 'Supreme Court of India', date: '1983-08-01', acts: null,
})
const CITATIONS = [citation(1, FULL_PASSAGE.slice(0, 120)), citation(2, 'Passage two.'), citation(3, 'On April 16, 1983, Shri Alakh Deo Singh, Jailor, filed an affidavit.')]

const msg = (id: string): Message => ({
  id, conversation_id: 'c1', role: 'assistant', content: baseRecord.verified_answer, citations: CITATIONS, token_count: null, latency_ms: 1200,
  // Each answer has its own record object, as messages from the API do.
  created_at: '2026-12-01T00:00:00Z', analysis: { verification: { ...baseRecord }, temporal: null },
})

/** ChatPage's wiring: answers + ONE shared evidence panel. Its target carries
 * the opening answer's citations and record but not the message id. */
function Page({ messages }: { messages: Message[] }) {
  const [sel, setSel] = useState<EvidenceSelection | null>(null)
  const m = sel ? messages.find((x) => x.id === sel.messageId) : undefined
  const target = sel && m ? { rank: sel.rank, claimIndex: sel.claimIndex, citations: m.citations ?? [], record: m.analysis?.verification ?? null } : null
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        {messages.map((message) => (
          <AssistantMessage key={message.id} message={message} question="When was he released?" scopeName={null} selected={sel} onOpenEvidence={setSel} />
        ))}
        <EvidencePanel target={target} onClose={() => setSel(null)} />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

const VERIFICATION_TEXT = /Claims linked to this passage|Supported|Unsupported|Removed from the answer|supporting text highlighted|from the verifier/
const answers = () => screen.getAllByRole('article', { name: 'Answer' })
const panel = () => screen.getByTestId('evidence-panel')
const openSource1 = (article: HTMLElement) => fireEvent.click(within(article).getAllByRole('button', { name: /^Source 1:/ })[0])
const passagesList = (article: HTMLElement) => {
  const section = within(article).getByRole('region', { name: 'Retrieved passages' })
  const toggle = within(section).getAllByRole('button')[0]
  if (toggle.getAttribute('aria-expanded') !== 'true') fireEvent.click(toggle)
  return section
}

describe('P1-20: verification stays hidden behind the per-answer toggle', () => {
  it('is hidden by default: no report, no claim marks, no claim ids in the passage list', () => {
    render(<Page messages={[msg('m1')]} />)
    const [article] = answers()
    expect(within(article).getByRole('button', { name: 'Show verification' }).getAttribute('aria-expanded')).toBe('false')
    expect(screen.queryByTestId('verification-summary')).toBeNull()
    expect(within(article).queryByTestId('removed-claims')).toBeNull()
    expect(within(article).queryAllByRole('button', { name: /^Claim \d+:/ })).toHaveLength(0)
    const list = passagesList(article)
    expect(list.textContent).not.toMatch(/\bC\d+\b|supports|verified claim/)
    // The passages themselves are listed.
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)
  })

  it('a citation click with verification hidden shows the source, but no claim labels, statuses or ids', async () => {
    render(<Page messages={[msg('m1')]} />)
    openSource1(answers()[0])
    const p = panel()
    await waitFor(() => expect(p.textContent).toContain('more than 14 years after he was acquitted'))
    expect(p.textContent).toContain(displayName())
    expect(within(p).getByRole('link', { name: /Open in judgment/ }).getAttribute('href')).toContain('/source?passage=9')
    expect(p.textContent).not.toMatch(VERIFICATION_TEXT)
    expect(p.querySelector('mark')).toBeNull()
  })

  it('Show verification reveals claim labels in the evidence panel and passage list; Hide hides them again while the panel stays open', async () => {
    render(<Page messages={[msg('m1')]} />)
    const [article] = answers()
    openSource1(article)
    const p = panel()
    await waitFor(() => expect(p.textContent).toContain('more than 14 years after he was acquitted'))
    expect(p.textContent).not.toMatch(VERIFICATION_TEXT)

    fireEvent.click(within(article).getByRole('button', { name: 'Show verification' }))
    expect(within(p).getByText(/Claims linked to this passage/)).toBeTruthy()
    expect(p.textContent).toMatch(/— Supported/)
    expect(p.textContent).toMatch(/Removed from the answer/)
    expect(passagesList(article).textContent).toMatch(/supports C\d/)

    fireEvent.click(within(article).getByRole('button', { name: 'Hide verification' }))
    // Same panel, still open on the same source.
    expect(screen.getByTestId('evidence-panel')).toBe(p)
    expect(p.textContent).toContain('more than 14 years after he was acquitted')
    expect(p.textContent).not.toMatch(VERIFICATION_TEXT)
    expect(p.querySelector('mark')).toBeNull()
    expect(passagesList(article).textContent).not.toMatch(/\bC\d+\b|supports|verified claim/)
    expect(screen.queryByTestId('verification-summary')).toBeNull()
  })

  it('a claim marker opened while shown keeps the passage but drops its highlight and labels on Hide', async () => {
    render(<Page messages={[msg('m1')]} />)
    const [article] = answers()
    fireEvent.click(within(article).getByRole('button', { name: 'Show verification' }))
    fireEvent.click(within(article).getByRole('button', { name: /^Claim 1: Supported/ }))
    const p = panel()
    await waitFor(() => expect(p.querySelector('mark')).toBeTruthy())
    fireEvent.click(within(article).getByRole('button', { name: 'Hide verification' }))
    expect(p.querySelector('mark')).toBeNull()
    expect(p.textContent).not.toMatch(VERIFICATION_TEXT)
    expect(p.textContent).toContain('[2]')
  })

  it('toggling one answer does not affect another; the panel follows the answer that opened it', async () => {
    render(<Page messages={[msg('m1'), msg('m2')]} />)
    const [first, second] = answers()
    fireEvent.click(within(first).getByRole('button', { name: 'Show verification' }))
    expect(within(first).getAllByRole('button', { name: /^Claim \d+:/ }).length).toBeGreaterThan(0)
    expect(within(second).getByRole('button', { name: 'Show verification' })).toBeTruthy()
    expect(within(second).queryAllByRole('button', { name: /^Claim \d+:/ })).toHaveLength(0)
    expect(passagesList(second).textContent).not.toMatch(/\bC\d+\b|supports/)

    // Opened from the hidden answer: no verification in the panel.
    openSource1(second)
    const p = panel()
    await waitFor(() => expect(p.textContent).toContain('more than 14 years after he was acquitted'))
    expect(p.textContent).not.toMatch(VERIFICATION_TEXT)

    // Opened from the shown answer: claim labels appear.
    openSource1(first)
    expect(within(p).getByText(/Claims linked to this passage/)).toBeTruthy()

    // Showing the second answer, then hiding the first, leaves the second shown.
    fireEvent.click(within(second).getByRole('button', { name: 'Show verification' }))
    fireEvent.click(within(first).getByRole('button', { name: 'Hide verification' }))
    expect(p.textContent).not.toMatch(VERIFICATION_TEXT) // panel is on the first answer's source
    expect(within(second).getAllByRole('button', { name: /^Claim \d+:/ }).length).toBeGreaterThan(0)
    openSource1(second)
    expect(within(p).getByText(/Claims linked to this passage/)).toBeTruthy()
  })
})

function displayName() {
  // The panel shows the display form of the case name; its first word is stable.
  return temporal.case_name.split(' ')[0]
}
