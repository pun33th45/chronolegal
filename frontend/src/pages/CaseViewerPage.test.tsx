// @vitest-environment jsdom
import { beforeAll, afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { LegalCase } from '@/types'

afterEach(cleanup)

const RATE_LIMITED = 'The AI model is busy right now (its rate limit was reached). Please wait about a minute and try again.'
const rateLimit = () => Object.assign(new Error('429'), { response: { status: 429, data: { detail: RATE_LIMITED } } })

const CASE = {
  id: 'x', case_id: 'c1', case_name: 'Rudul Sah v. State of Bihar and Another', court: 'Supreme Court of India',
  judgment_date: '1983-08-01', full_text: 'PETITIONER: RUDUL SAH. The petitioner was detained in prison.', summary: null,
  case_number: null, petitioner: null, respondent: null, parties: null, bench: null, judges: [], keywords: null,
  headnotes: null, text_length: 60, cited_cases: null, citation_count: 0, is_embedded: true, source_file: null,
  created_at: '2026-10-13T00:00:00Z', acts: null, sections: null, chunk_count: 51,
} as unknown as LegalCase

const api = vi.hoisted(() => ({
  ner: vi.fn(), timeline: vi.fn(), summary: vi.fn(),
}))

vi.mock('@/services/api', () => ({
  casesApi: {
    get: vi.fn(async () => CASE),
    getSimilar: vi.fn(async () => []),
    getPassage: vi.fn(async () => null),
  },
  nerApi: { extract: api.ner },
  timelineApi: { get: api.timeline },
  summaryApi: { generate: api.summary },
}))

async function renderViewer() {
  const { default: CaseViewerPage } = await import('./CaseViewerPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
      <MemoryRouter initialEntries={['/cases/c1']}>
        <Routes><Route path="/cases/:caseId" element={<CaseViewerPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await screen.findAllByText(/Rudul Sah/, undefined, { timeout: 10_000 })
}

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./CaseViewerPage')
}, 30_000)

describe('CaseViewerPage AI tabs when the model is unavailable', () => {
  it('Entities: shows the API message and a retry, never "No entities detected"', async () => {
    api.ner.mockRejectedValueOnce(rateLimit()).mockResolvedValueOnce({ judges: ['Y.V. Chandrachud'] })
    await renderViewer()
    fireEvent.click(screen.getByRole('button', { name: /Entities/ }))
    expect(await screen.findByText(RATE_LIMITED)).toBeTruthy()
    expect(screen.queryByText('No entities detected')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }))
    expect(await screen.findByText('Y.V. Chandrachud')).toBeTruthy()
    expect(api.ner).toHaveBeenCalledTimes(2)
  })

  it('Timeline: shows the error instead of spinning forever', async () => {
    api.timeline.mockRejectedValue(rateLimit())
    await renderViewer()
    fireEvent.click(screen.getByRole('button', { name: /Timeline/ }))
    expect(await screen.findByText(RATE_LIMITED)).toBeTruthy()
    expect(screen.queryByText('Generating timeline...')).toBeNull()
    expect(screen.queryByText('No timeline events extracted.')).toBeNull()
    expect(api.timeline).toHaveBeenCalledTimes(1) // not retried automatically
  })

  it('Timeline: says so when the timeline is partial, and offers a retry', async () => {
    const EVENTS = [{ date: '1982-10-16', event: 'Rudul Sah acquitted by the Sessions Court', description: null }]
    api.timeline.mockReset()
    api.timeline
      .mockResolvedValueOnce({ events: EVENTS, incomplete: { failed: 2, total: 10 } })
      .mockResolvedValueOnce({ events: EVENTS, incomplete: null })
    await renderViewer()
    fireEvent.click(screen.getByRole('button', { name: /Timeline/ }))
    expect(await screen.findByText('Rudul Sah acquitted by the Sessions Court')).toBeTruthy()
    const notice = screen.getByRole('status')
    expect(notice.textContent).toMatch(/Partial timeline\./)
    expect(notice.textContent).toMatch(/2 of 10 sections/)
    fireEvent.click(screen.getByRole('button', { name: 'Try Again' }))
    await vi.waitFor(() => expect(screen.queryByText(/Partial timeline\./)).toBeNull())
    expect(api.timeline).toHaveBeenCalledTimes(2)
  })

  it('Timeline: a complete timeline shows no partial notice', async () => {
    api.timeline.mockReset()
    api.timeline.mockResolvedValue({ events: [{ date: '1983-08-01', event: 'Judgment delivered', description: null }], incomplete: null })
    await renderViewer()
    fireEvent.click(screen.getByRole('button', { name: /Timeline/ }))
    expect(await screen.findByText('Judgment delivered')).toBeTruthy()
    expect(screen.queryByText(/Partial timeline\./)).toBeNull()
  })

  it('Summary: shows the error with a retry', async () => {
    api.summary.mockRejectedValueOnce(rateLimit())
    await renderViewer()
    fireEvent.click(screen.getByRole('button', { name: /Summary/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Generate' }))
    expect(await screen.findByText(RATE_LIMITED)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Try Again' })).toBeTruthy()
  })
})
