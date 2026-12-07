// @vitest-environment jsdom
// Sidebar and app shell, keyboard only: active page, collapse, the mobile
// drawer (focus in, Escape, Tab wrap, out-of-reach when closed), skip link
// and the "[" shortcut.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('@/services/api', () => ({ authApi: { logout: vi.fn(async () => {}) }, casesApi: { list: vi.fn(async () => []) } }))
vi.mock('@/store/authStore', () => ({
  useAuthStore: () => ({ user: { full_name: 'UI Screenshots', email: 'ui@example.test', is_admin: false }, logout: vi.fn(), refreshToken: null }),
}))

let width = 1440
beforeEach(() => {
  width = 1440
  localStorage.clear()
  window.matchMedia = ((q: string) => ({
    matches: width >= Number(q.match(/min-width: (\d+)px/)?.[1] ?? Infinity), media: q, onchange: null,
    addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia
})
afterEach(cleanup)

beforeAll(async () => {
  await import('./Sidebar')
  await import('./AppLayout')
}, 30_000)

async function renderSidebar(path: string, props: Partial<{ open: boolean; mobile: boolean; collapsed: boolean }> = {}) {
  const { default: Sidebar } = await import('./Sidebar')
  const onClose = vi.fn()
  const onToggleCollapsed = vi.fn()
  const utils = render(
    <MemoryRouter initialEntries={[path]}>
      <button id="nav-menu-button">menu</button>
      <Sidebar open={false} mobile={false} collapsed={false} onClose={onClose} onToggleCollapsed={onToggleCollapsed} {...props} />
    </MemoryRouter>,
  )
  return { ...utils, onClose, onToggleCollapsed }
}

describe('Sidebar', () => {
  it('marks exactly one link as the current page; a case page counts as Library', async () => {
    await renderSidebar('/cases/abc')
    const nav = screen.getByRole('navigation', { name: 'Main' })
    const current = within(nav).getAllByRole('link').filter((a) => a.getAttribute('aria-current') === 'page')
    expect(current.map((a) => a.textContent)).toEqual(['Library'])
  })

  it('collapsed rail keeps every link named and offers the [ shortcut on its toggle', async () => {
    const { onToggleCollapsed } = await renderSidebar('/search', { collapsed: true })
    const nav = screen.getByRole('navigation', { name: 'Main' })
    for (const name of ['Dashboard', 'Library', 'Legal AI Chat', 'Compare', 'Search', 'Upload Judgment', 'Analytics']) {
      const link = within(nav).getByRole('link', { name })
      expect(link.getAttribute('title')).toBe(name) // tooltip when only the icon shows
    }
    const toggle = screen.getByRole('button', { name: 'Expand sidebar' })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    expect(toggle.getAttribute('aria-keyshortcuts')).toBe('[')
    fireEvent.click(toggle)
    expect(onToggleCollapsed).toHaveBeenCalledOnce()
  })

  it('closed mobile drawer is out of reach (inert); no collapse control on mobile', async () => {
    await renderSidebar('/dashboard', { mobile: true, open: false })
    const aside = document.getElementById('app-sidebar')!
    expect(aside.hasAttribute('inert')).toBe(true)
    expect(screen.queryByRole('button', { name: /Collapse sidebar/ })).toBeNull()
  })

  it('open mobile drawer: a modal dialog, focus moves in, Tab wraps, Escape closes', async () => {
    const { onClose } = await renderSidebar('/dashboard', { mobile: true, open: true })
    const dialog = screen.getByRole('dialog', { name: 'Navigation' })
    expect(dialog.getAttribute('aria-modal')).toBe('true')
    expect(dialog.hasAttribute('inert')).toBe(false)
    expect(document.activeElement?.textContent).toBe('Dashboard') // first navigation link
    const first = within(dialog).getAllByRole('link')[0]
    const last = within(dialog).getByRole('button', { name: /Account menu/ })
    last.focus()
    fireEvent.keyDown(last, { key: 'Tab' })
    expect(document.activeElement).toBe(first)
    fireEvent.keyDown(first, { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(last)
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledOnce()
  })
})

async function renderShell() {
  const { default: AppLayout } = await import('./AppLayout')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route element={<AppLayout />}>
            <Route path="/dashboard" element={<input aria-label="Page field" />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('App shell', () => {
  it('skip link moves focus to the main content', async () => {
    await renderShell()
    const skip = screen.getByRole('link', { name: 'Skip to content' })
    fireEvent.click(skip)
    expect(document.activeElement?.id).toBe('main-content')
  })

  it('[ collapses and expands the sidebar, is remembered, and is ignored while typing', async () => {
    await renderShell()
    const aside = document.getElementById('app-sidebar')!
    expect(aside.hasAttribute('data-collapsed')).toBe(false)
    act(() => { fireEvent.keyDown(window, { key: '[' }) })
    expect(aside.hasAttribute('data-collapsed')).toBe(true)
    expect(localStorage.getItem('chronolegal-sidebar-collapsed')).toBe('1')
    const field = screen.getByRole('textbox', { name: 'Page field' })
    act(() => { fireEvent.keyDown(field, { key: '[' }) })
    expect(aside.hasAttribute('data-collapsed')).toBe(true)
    act(() => { fireEvent.keyDown(window, { key: '[' }) })
    expect(aside.hasAttribute('data-collapsed')).toBe(false)
  })

  it('[ pressed inside a dialog without aria-modal (Radix) is left to the dialog (REVIEW_FINDINGS T9)', async () => {
    await renderShell()
    const aside = document.getElementById('app-sidebar')!
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    const btn = document.createElement('button')
    dialog.appendChild(btn)
    document.body.appendChild(dialog)
    act(() => { fireEvent.keyDown(btn, { key: '[' }) })
    expect(aside.hasAttribute('data-collapsed')).toBe(false)
    dialog.remove()
  })

  it('on a narrow screen the menu button opens the drawer and says so', async () => {
    width = 390
    await renderShell()
    const menu = screen.getByRole('button', { name: 'Open navigation menu' })
    expect(menu.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(menu)
    expect(menu.getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByRole('dialog', { name: 'Navigation' })).toBeTruthy()
  })

  it('medium screens start with the icon rail until the user expands it', async () => {
    width = 800
    await renderShell()
    const aside = document.getElementById('app-sidebar')!
    expect(aside.hasAttribute('data-collapsed')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Expand sidebar' }))
    expect(aside.hasAttribute('data-collapsed')).toBe(false)
    expect(localStorage.getItem('chronolegal-sidebar-collapsed')).toBe('0')
  })
})
