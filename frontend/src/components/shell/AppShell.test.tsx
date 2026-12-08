// @vitest-environment jsdom
// The app shell: sidebar collapse (button and "[") remembered per browser,
// admin-only navigation, the floating chat button hidden on chat, and the
// phone tab bar.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('@/services/api', () => ({
  authApi: { logout: vi.fn(async () => {}) },
  casesApi: { stats: vi.fn(async () => ({ total_judgments: 6 })), get: vi.fn(async () => ({ case_name: 'X' })) },
  chatApi: { getConversations: vi.fn(async () => []), getConversation: vi.fn(async () => ({ title: 'T' })) },
  searchApi: { search: vi.fn(async () => ({ results: [] })) },
}))

let isAdmin = false
vi.mock('@/store/authStore', () => {
  const state = () => ({ user: { full_name: 'UI Screenshots', email: 'ui@example.test', is_admin: isAdmin }, logout: vi.fn(), refreshToken: null })
  return { useAuthStore: (sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()) }
})

let width = 1440
beforeEach(() => {
  width = 1440
  isAdmin = false
  localStorage.clear()
  window.matchMedia = ((q: string) => ({
    matches: width >= Number(q.match(/min-width: (\d+)px/)?.[1] ?? Infinity), media: q, onchange: null,
    addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia
})
afterEach(cleanup)

async function renderShell(path = '/dashboard') {
  const { AppShell } = await import('./AppShell')
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="*" element={<p>page</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const sidebar = () => document.getElementById('app-sidebar')!

describe('AppShell', () => {
  it('collapses to the icon rail with the button and remembers it', async () => {
    await renderShell()
    fireEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeTruthy()
    expect(localStorage.getItem('chronolegal-sidebar-collapsed')).toBe('1')
    cleanup()
    await renderShell()
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeTruthy()
  }, 30_000)

  it('"[" toggles the rail, but not while typing', async () => {
    await renderShell()
    const input = document.createElement('input')
    document.body.appendChild(input)
    fireEvent.keyDown(input, { key: '[' })
    expect(screen.getByRole('button', { name: 'Collapse sidebar' })).toBeTruthy()
    fireEvent.keyDown(window, { key: '[' })
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeTruthy()
    fireEvent.keyDown(window, { key: '[' })
    expect(screen.getByRole('button', { name: 'Collapse sidebar' })).toBeTruthy()
    input.remove()
  })

  it('survives storage that throws', async () => {
    const get = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    await renderShell()
    fireEvent.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeTruthy()
    get.mockRestore()
    set.mockRestore()
  })

  it('shows Admin Panel and Benchmarks only to admins', async () => {
    await renderShell()
    let nav = within(sidebar()).getByRole('navigation', { name: 'Main' })
    expect(within(nav).queryByRole('link', { name: /Admin Panel/ })).toBeNull()
    expect(within(nav).queryByRole('link', { name: /Benchmarks/ })).toBeNull()
    cleanup()
    isAdmin = true
    await renderShell()
    nav = within(sidebar()).getByRole('navigation', { name: 'Main' })
    expect(within(nav).getByRole('link', { name: /Admin Panel/ })).toBeTruthy()
    expect(within(nav).getByRole('link', { name: /Benchmarks/ })).toBeTruthy()
  })

  it('marks the Library as current on a judgment page', async () => {
    await renderShell('/cases/abc')
    const nav = within(sidebar()).getByRole('navigation', { name: 'Main' })
    const current = within(nav).getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page')
    expect(current.map((a) => a.textContent?.trim())).toEqual([expect.stringMatching(/^Library/)])
  })

  it('hides the floating chat button on chat', async () => {
    await renderShell('/dashboard')
    expect(screen.queryByRole('link', { name: 'Open Legal AI Chat' })).toBeTruthy()
    cleanup()
    await renderShell('/chat/abc')
    expect(screen.queryByRole('link', { name: 'Open Legal AI Chat' })).toBeNull()
  })

  it('uses a bottom tab bar and a menu drawer on phones', async () => {
    width = 390
    await renderShell('/search')
    const tabs = screen.getByRole('navigation', { name: 'Main sections' })
    expect(within(tabs).getAllByRole('link').map((a) => a.textContent)).toEqual(['Dashboard', 'Chat', 'Library', 'Search'])
    expect(within(tabs).getByRole('link', { name: 'Search' }).getAttribute('aria-current')).toBe('page')
    expect(screen.queryByRole('link', { name: 'Open Legal AI Chat' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Open navigation menu' }))
    expect(sidebar().getAttribute('aria-modal')).toBe('true')
  })
})
