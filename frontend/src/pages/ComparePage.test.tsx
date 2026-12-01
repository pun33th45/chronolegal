// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { LegalCase } from '@/types'

const base = {
  id: 'x', case_number: null, petitioner: null, respondent: null, parties: null, bench: null,
  keywords: null, full_text: null, summary: null, headnotes: null, text_length: null, cited_cases: null,
  citation_count: 0, is_embedded: true, source_file: null, created_at: '2026-10-11T00:00:00Z',
}
const ARNESH = {
  ...base, case_id: 'a', case_name: 'Arnesh Kumar vs  State of Bihar', court: 'Supreme Court of India',
  judges: ['Chandramauli Kr. Prasad', 'Pinaki Chandra Ghose'], judgment_date: '2014-07-02',
  acts: ['Code of Criminal Procedure, 1973', 'Indian Penal Code, 1860'], sections: ['Section 41 CrPC (incl. 41(1)(b))'],
  constitutional_provisions: ['Article 22 (incl. 22(2))'], core_issue: 'Whether police may arrest automatically.',
  decision_type: 'Appeal allowed', outcome: 'Appeal allowed; guidelines issued on arrests under Section 41 CrPC',
  directions: ['All the State Governments to instruct its police officers…', 'All police officers be provided with a check list…'],
  directions_kind: 'directions', chunk_count: 52,
} as LegalCase
const DK_BASU = {
  ...base, case_id: 'b', case_name: 'D.K. Basu v. State of West Bengal', court: 'Supreme Court of India',
  judges: ['Kuldip Singh', 'A.S. Anand'], judgment_date: '1996-12-18', acts: null, sections: null,
  constitutional_provisions: ['Article 21', 'Article 22'], core_issue: null, decision_type: null, outcome: null,
  directions: null, directions_kind: null, chunk_count: 186,
} as LegalCase

vi.mock('@/services/api', () => ({
  casesApi: {
    list: vi.fn(async () => [ARNESH, DK_BASU]),
    get: vi.fn(async (id: string) => (id === 'a' ? ARNESH : DK_BASU)),
  },
  compareApi: { compare: vi.fn() },
}))

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./ComparePage')
}, 30_000)

describe('ComparePage metadata table', () => {
  it('shows the agreed rows, judge names, and "Not recorded" for missing data', async () => {
    const { default: ComparePage } = await import('./ComparePage')
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/compare?a=a&b=b']}>
          <ComparePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await screen.findByText('Pinaki Chandra Ghose', undefined, { timeout: 10_000 })

    for (const row of ['Court', 'Year', 'Bench', 'Constitutional provisions', 'Statutes', 'Key provisions', 'Core issue', 'Decision', 'Guidelines / directions']) {
      expect(screen.getByText(row)).toBeTruthy()
    }
    expect(screen.queryByText('Indexed passages')).toBeNull()
    expect(screen.queryByText(/2 judges/)).toBeNull() // names, not a count

    // Header uses "v.", never "vs"
    const links = screen.getAllByRole('link', { name: /State of/ }).map((l) => l.textContent)
    expect(links).toContain('Arnesh Kumar v. State of Bihar')

    expect(screen.getByText('Appeal allowed; guidelines issued on arrests under Section 41 CrPC')).toBeTruthy()
    expect(screen.getByText('2 directions laid down')).toBeTruthy()
    // D.K. Basu has no statutes / provisions / core issue / decision / directions in this data
    expect(within(document.body).getAllByText('Not recorded').length).toBe(5)
  }, 30_000) // first render transforms the page's markdown stack under jsdom
})
