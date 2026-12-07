// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import graph from '@/features/temporal/__fixtures__/rudul_graph.json'
import { useSearchShortcut } from '@/hooks/useSearchShortcut'
import { usePaletteStore } from '@/store/paletteStore'
import { CommandPalette } from './CommandPalette'

const list = vi.hoisted(() => vi.fn())
vi.mock('@/services/api', () => ({ casesApi: { list } }))

afterEach(() => {
  cleanup()
  act(() => usePaletteStore.getState().setOpen(false))
})

function Where() {
  const l = useLocation()
  return <p data-testid="where">{l.pathname + l.search}</p>
}
function Shell() {
  useSearchShortcut()
  return <CommandPalette />
}

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  // A timeline the user opened earlier in the session.
  qc.setQueryData(['temporal-graph', graph.case_id], graph)
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/dashboard']}>
        <Shell />
        <Routes><Route path="*" element={<Where />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('command palette', () => {
  it('opens with Ctrl+K and lists recent cases, pages and actions', async () => {
    list.mockResolvedValue([{ case_id: 'c1', case_name: 'Rudul Sah v. State of Bihar', court: 'Supreme Court of India', judgment_date: '1983-08-01' }])
    setup()
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    const box = await screen.findByRole('combobox', { name: /Search cases, events and pages/ })
    const results = screen.getByRole('listbox')
    expect(await within(results).findByText('Rudul Sah v. State of Bihar')).toBeTruthy()
    expect(within(results).getByRole('group', { name: 'Pages' })).toBeTruthy()
    expect(within(results).getByRole('option', { name: /Switch to (dark|light) theme/ })).toBeTruthy()
    expect(document.activeElement).toBe(box)
  })

  it('finds cases on the server and events from loaded timelines; Enter opens the selection', async () => {
    list.mockImplementation(async (p: { q?: string }) =>
      p.q ? [{ case_id: graph.case_id, case_name: graph.case_name, court: null, judgment_date: null }] : [])
    setup()
    act(() => usePaletteStore.getState().setOpen(true))
    const box = await screen.findByRole('combobox')
    fireEvent.change(box, { target: { value: 'acquittal' } })
    const results = screen.getByRole('listbox')
    // Hand-off actions come first.
    expect(within(results).getAllByRole('option')[0].textContent).toMatch(/Search judgments for “acquittal”/)
    const event = await within(results).findByRole('option', { name: /Acquittal · Court of Sessions/ })
    expect(event.textContent).toMatch(/3 Jun 1968/)
    await waitFor(() => expect(list).toHaveBeenCalledWith({ q: 'acquittal', page_size: 8 }))
    // Move to the event with the arrow keys and open it.
    const options = within(results).getAllByRole('option')
    const idx = options.indexOf(event)
    for (let i = 0; i < idx; i++) fireEvent.keyDown(box, { key: 'ArrowDown' })
    expect(box.getAttribute('aria-activedescendant')).toBe(event.id)
    fireEvent.keyDown(box, { key: 'Enter' })
    const where = screen.getByTestId('where').textContent!
    expect(where).toMatch(new RegExp(`^/cases/${graph.case_id}\\?tab=events&event=E\\d+`))
    expect(screen.queryByRole('combobox')).toBeNull()
  })

  it('hands free text to full-text search', async () => {
    list.mockResolvedValue([])
    setup()
    act(() => usePaletteStore.getState().setOpen(true))
    const box = await screen.findByRole('combobox')
    fireEvent.change(box, { target: { value: 'custodial violence' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(screen.getByTestId('where').textContent).toBe('/search?q=custodial+violence')
  })

  it('says when nothing matches, keeping Search / Ask as the next step, all by keyboard', async () => {
    list.mockResolvedValue([])
    setup()
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    const box = await screen.findByRole('combobox')
    fireEvent.change(box, { target: { value: 'zzqx nothing' } })
    const status = screen.getByRole('status')
    await waitFor(() => expect(status.textContent).toBe('No cases, events or pages match “zzqx nothing”. Search the full text or ask instead.'))
    const options = within(screen.getByRole('listbox')).getAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual([
      expect.stringMatching(/^Search judgments for “zzqx nothing”/),
      expect.stringMatching(/^Ask Legal AI Chat: “zzqx nothing”/),
    ])
    fireEvent.keyDown(box, { key: 'End' })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(screen.getByTestId('where').textContent).toBe('/chat?q=zzqx+nothing')
  })

  it('a failed case lookup is reported with a retry; pages still match', async () => {
    list.mockImplementation(async (p: { q?: string }) => { if (p.q) throw new Error('network'); return [] })
    setup()
    act(() => usePaletteStore.getState().setOpen(true))
    const box = await screen.findByRole('combobox')
    fireEvent.change(box, { target: { value: 'analytics' } })
    const status = screen.getByRole('status')
    await waitFor(() => expect(status.textContent).toMatch(/^Case search failed\./))
    expect(within(screen.getByRole('listbox')).getByRole('option', { name: /Analytics/ })).toBeTruthy()
    list.mockResolvedValue([])
    fireEvent.click(within(status).getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(status.textContent).toBe(''))
  })
})

describe('command palette focus (REVIEW_FINDINGS X1)', () => {
  it('Escape returns focus to the control that had it when Ctrl+K was pressed', async () => {
    list.mockResolvedValue([])
    setup()
    const trigger = document.createElement('button')
    trigger.textContent = 'Somewhere on the page'
    document.body.appendChild(trigger)
    trigger.focus()
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    const box = await screen.findByRole('combobox')
    await waitFor(() => expect(document.activeElement).toBe(box))
    fireEvent.keyDown(box, { key: 'Escape' })
    await waitFor(() => expect(document.activeElement).toBe(trigger))
    trigger.remove()
  })
})
