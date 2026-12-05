// @vitest-environment jsdom
import { beforeAll, afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { AnalyticsInsights } from '@/types'

// jsdom has no ResizeObserver (Recharts' ResponsiveContainer needs one).
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver

const insights = vi.fn()
vi.mock('@/services/api', () => ({ analyticsApi: { insights: () => insights() } }))

const TWO_JUDGMENTS: AnalyticsInsights = {
  total_cases: 2,
  courts_count: 1,
  year_from: 1996,
  year_to: 2014,
  statutes_referenced: 2,
  cases_without_court: 0,
  cases_without_date: 0,
  case_trends: [{ year: 1996, count: 1 }, { year: 2014, count: 1 }],
  top_courts: [{ court: 'Supreme Court of India', count: 2, percentage: 100 }],
  outcomes: [
    { category: 'Allowed', count: 1, percentage: 50 },
    { category: 'Disposed with directions', count: 1, percentage: 50 },
  ],
  top_acts: [{ name: 'Code of Criminal Procedure, 1973', count: 2 }, { name: 'Indian Penal Code, 1860', count: 1 }],
  top_articles: [{ name: 'Article 21', count: 2 }, { name: 'Article 22', count: 2 }],
  top_provisions: [{ name: 'Section 41 CrPC', count: 2 }],
  top_concepts: [{ name: 'Article 21', count: 2 }, { name: 'Article 22', count: 2 }, { name: 'Section 41 CrPC', count: 2 }],
  provision_graph: {
    nodes: [
      { id: 'case:a', type: 'case', label: 'Arnesh Kumar vs  State of Bihar', case_id: 'a', shared: false },
      { id: 'case:b', type: 'case', label: 'D.K. Basu v. State of West Bengal', case_id: 'b', shared: false },
      { id: 'prov:Section 41 CrPC', type: 'section', label: 'Section 41 CrPC', count: 2, shared: true },
    ],
    links: [
      { source: 'case:a', target: 'prov:Section 41 CrPC' },
      { source: 'case:b', target: 'prov:Section 41 CrPC' },
    ],
    shared: [{ name: 'Section 41 CrPC', count: 2 }],
  },
  research: {
    total_searches: 4,
    avg_latency_ms: 1840,
    p95_latency_ms: 3200,
    by_day: [{ day: '2026-10-10', count: 4, avg_latency_ms: 1840 }],
    my_top_queries: [{ name: 'arrest guidelines', count: 2 }],
  },
  system: null,
}

function Where() {
  const l = useLocation()
  return <p data-testid="where">{l.pathname + l.search}</p>
}

async function renderPage() {
  const { default: AnalyticsPage } = await import('./AnalyticsPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/analytics']}>
        <Routes>
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => insights.mockReset())
afterEach(cleanup)

// Load the module under test once, outside any single test's 5 s budget: its cold
// transform takes several seconds and, under CPU load, pushed the first test past
// its timeout (an intermittent failure). Later in-test imports hit the module cache.
beforeAll(async () => {
  await import('./AnalyticsPage')
}, 30_000)

describe('AnalyticsPage', () => {
  it('shows KPIs, every outcome category and no admin-only figures for a member', async () => {
    insights.mockResolvedValue(TWO_JUDGMENTS)
    await renderPage()
    expect(await screen.findByText('1996–2014')).toBeTruthy()
    expect(screen.getByText('Statutes referenced')).toBeTruthy()
    expect(screen.queryByText(/^0[1-4]$/)).toBeNull() // no 01–04 numbering
    expect(screen.getByText('Disposed with directions')).toBeTruthy()
    expect(screen.queryByText('Not recorded')).toBeNull()
    expect(screen.queryByText('Corpus Insights')).toBeNull()
    expect(screen.queryByText('Indexed chunks')).toBeNull()
    expect(screen.queryByText('System')).toBeNull()
    // screen-reader text for the overlap graph
    expect(screen.getByText(/Section 41 CrPC is cited by Arnesh Kumar v\. State of Bihar and D\.K\. Basu/)).toBeTruthy()
  })

  it('shows the System section only when the backend sends it (admins)', async () => {
    insights.mockResolvedValue({
      ...TWO_JUDGMENTS,
      system: { indexed_chunks: 2345, total_users: 9, rewrite_searches: 40, rewrite_timeouts: 2, rewrite_timeout_rate: 0.05 },
    })
    await renderPage()
    const system = (await screen.findByText('System')).closest('section')!
    expect(within(system).getByText('Indexed chunks')).toBeTruthy()
    expect(within(system).getByText('2,345')).toBeTruthy()
    expect(within(system).getByText('5.0%')).toBeTruthy()
  })

  it('hides Top Legal Concepts when there are none, and shows empty states', async () => {
    insights.mockResolvedValue({
      ...TWO_JUDGMENTS,
      top_concepts: [], top_articles: [], top_acts: [],
      provision_graph: { nodes: [], links: [], shared: [] },
      research: { total_searches: 0, avg_latency_ms: null, p95_latency_ms: null, by_day: [], my_top_queries: [] },
    })
    await renderPage()
    await screen.findByText('1996–2014')
    expect(screen.queryByText('Top legal concepts')).toBeNull()
    expect(screen.getByText(/No searches yet/)).toBeTruthy()
    expect(screen.getByText(/No statutes have been extracted yet/)).toBeTruthy()
  })

  it('opens a judgment from the graph and searches a provision', async () => {
    insights.mockResolvedValue(TWO_JUDGMENTS)
    await renderPage()
    fireEvent.click(await screen.findByRole('link', { name: /^Section 41 CrPC.*: search for it/ }))
    expect(screen.getByTestId('where').textContent).toBe('/search?q=Section%2041%20CrPC')
  })

  it('navigates to the case when a judgment node is activated by keyboard', async () => {
    insights.mockResolvedValue(TWO_JUDGMENTS)
    await renderPage()
    fireEvent.keyDown(await screen.findByRole('link', { name: /^D\.K\. Basu.*: open judgment/ }), { key: 'Enter' })
    expect(screen.getByTestId('where').textContent).toBe('/cases/b')
  })

  it('shows Try Again on every chart when the request fails, and retries', async () => {
    insights.mockRejectedValueOnce(new Error('boom')).mockResolvedValue(TWO_JUDGMENTS)
    await renderPage()
    const buttons = await screen.findAllByRole('button', { name: 'Try Again' })
    expect(buttons.length).toBeGreaterThanOrEqual(8)
    fireEvent.click(buttons[0])
    expect(await screen.findByText('1996–2014')).toBeTruthy()
  })
})

describe('AnalyticsPage partial failures', () => {
  it('shows Try Again only on the section that failed', async () => {
    insights.mockResolvedValue({ ...TWO_JUDGMENTS, provision_graph: null, errors: ['provision_graph'] })
    await renderPage()
    const overlap = (await screen.findByRole('heading', { name: 'Provision overlap' })).closest('section')!
    expect(within(overlap).getByText('Couldn’t load this chart.')).toBeTruthy()
    expect(screen.getAllByText('Couldn’t load this chart.')).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: /Try Again/ })).toHaveLength(1)
    // Everything else still renders from the same response.
    const kpis = screen.getByRole('region', { name: 'Key figures' })
    expect(within(kpis).getAllByText('2').length).toBeGreaterThan(0) // judgments (and statutes) shown as numbers
    expect(within(kpis).getByText('1996–2014')).toBeTruthy()
    expect(screen.getByText(/Code of Criminal Procedure, 1973: 2 of 2/)).toBeTruthy()
    expect(screen.getByText('Disposed with directions')).toBeTruthy()
  }, 20_000)

  it('keeps the charts when only the key figures failed', async () => {
    insights.mockResolvedValue({
      ...TWO_JUDGMENTS, total_cases: null, courts_count: null, year_from: null, year_to: null,
      statutes_referenced: null, cases_without_court: null, cases_without_date: null, errors: ['summary'],
    })
    await renderPage()
    expect(await screen.findByText('Couldn’t load the key figures.')).toBeTruthy()
    expect(screen.queryByText('Couldn’t load this chart.')).toBeNull()
    expect(screen.getByText(/Code of Criminal Procedure, 1973: 2 of 2/)).toBeTruthy()
  }, 20_000)

  it('shows a retry for the admin System block without hiding the rest', async () => {
    insights.mockResolvedValue({ ...TWO_JUDGMENTS, system: null, errors: ['system'] })
    await renderPage()
    expect(await screen.findByText('Couldn’t load the System figures.')).toBeTruthy()
    expect(screen.queryByText('Couldn’t load this chart.')).toBeNull()
  }, 20_000)

  it('accepts a response from a backend without the errors field', async () => {
    insights.mockResolvedValue(TWO_JUDGMENTS)
    await renderPage()
    expect(await screen.findByRole('heading', { name: 'Provision overlap' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Try Again/ })).toBeNull()
  }, 20_000)
})

describe('AnalyticsPage table view', () => {
  it('every chart can be switched to a table of the same data, by keyboard', async () => {
    insights.mockResolvedValue(TWO_JUDGMENTS)
    await renderPage()
    const groups = await screen.findAllByRole('radiogroup', { name: /: show as$/ })
    // Provision overlap, timeline, outcomes, courts, statutes, articles, searches over time
    expect(groups.map((g) => g.getAttribute('aria-label'))).toEqual([
      'Provision overlap: show as', 'Timeline: show as', 'Outcomes: show as', 'Courts: show as',
      'Most-referenced statutes: show as', 'Constitutional articles: show as', 'Searches over time: show as',
    ])

    const outcomes = screen.getByRole('heading', { name: 'Outcomes' }).closest('section')!
    const chart = within(outcomes).getByRole('radio', { name: 'Chart' })
    fireEvent.keyDown(chart, { key: 'ArrowRight' })
    const table = within(outcomes).getByRole('table', { name: 'Outcomes' })
    const rows = within(table).getAllByRole('row').map((r) => r.textContent)
    expect(rows).toEqual(['OutcomeJudgmentsShare', 'Allowed150%', 'Disposed with directions150%'])

    const overlap = screen.getByRole('heading', { name: 'Provision overlap' }).closest('section')!
    fireEvent.click(within(overlap).getByRole('radio', { name: 'Table' }))
    const cells = within(within(overlap).getByRole('table')).getAllByRole('row')[1].textContent
    expect(cells).toBe('Section 41 CrPC (shared)2Arnesh Kumar v. State of Bihar; D.K. Basu v. State of West Bengal')
  })
})
