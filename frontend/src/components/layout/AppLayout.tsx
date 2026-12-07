import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { MotionConfig } from 'framer-motion'
import { useSearchShortcut } from '@/hooks/useSearchShortcut'
import Sidebar, { SIDEBAR_SHORTCUT } from './Sidebar'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { cn } from '@/utils/cn'

const COLLAPSE_KEY = 'chronolegal-sidebar-collapsed'

function typingIn(el: EventTarget | null): boolean {
  const t = el as HTMLElement | null
  return !!t && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))
}
import Header from './Header'
import { ChatFab } from './ChatFab'
import { CommandPalette } from '@/components/CommandPalette'

export default function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  // md breakpoint: below it the sidebar is a drawer.
  const mobile = !useMediaQuery('(min-width: 768px)')
  // Collapsed rail: the user's saved choice; without one, the rail is the
  // default on medium screens (768–1023 px) so pages keep their width.
  const wide = useMediaQuery('(min-width: 1024px)')
  const [pref, setPref] = useState<boolean | null>(() => {
    try {
      const v = localStorage.getItem(COLLAPSE_KEY)
      return v === '1' ? true : v === '0' ? false : null
    } catch {
      return null
    }
  })
  const collapsed = pref ?? !wide
  function toggleCollapsed() {
    const next = !collapsed
    setPref(next)
    try {
      localStorage.setItem(COLLAPSE_KEY, next ? '1' : '0')
    } catch {
      /* not remembered */
    }
  }

  // "[" collapses / expands the sidebar (opens the drawer on narrow screens).
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== SIDEBAR_SHORTCUT || e.ctrlKey || e.metaKey || e.altKey || typingIn(e.target)) return
      if (document.querySelector('[role=dialog][aria-modal=true]:not(#app-sidebar)')) return
      // Radix dialogs (palette, modals, event / evidence drawers) set no aria-modal; a
      // key typed inside one belongs to it, not to the page behind.
      const inDialog = e.target instanceof Element ? e.target.closest('[role=dialog]') : null
      if (inDialog && inDialog.id !== 'app-sidebar') return
      e.preventDefault()
      if (mobile) setSidebarOpen((o) => !o)
      else toggleCollapsed()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mobile, collapsed])
  const location = useLocation()
  const onChat = location.pathname === '/chat' || location.pathname.startsWith('/chat/')
  useSearchShortcut()

  // Close the mobile drawer whenever the route changes
  useEffect(() => {
    setSidebarOpen(false)
  }, [location.pathname])

  // Animations honour the OS 'reduce motion' setting.
  return (
    <MotionConfig reducedMotion="user">
      {/* relative: absolutely positioned descendants (sr-only chart labels,
          chart tooltips) are positioned against this shell and <main>, not the
          page — otherwise they sit at their spot deep in the scrolled content
          and make the whole page scroll past the app into empty space. */}
      <div className="relative flex h-screen bg-background overflow-hidden">
        <a
          href="#main-content"
          onClick={(e) => {
            e.preventDefault()
            document.getElementById('main-content')?.focus()
          }}
          className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-toast focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary-foreground focus:shadow-lg focus:outline-none focus:ring-2 focus:ring-ring"
        >
          Skip to content
        </a>
        <Sidebar
          open={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          mobile={mobile}
          collapsed={collapsed}
          onToggleCollapsed={toggleCollapsed}
        />
        <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
          <Header onMenuClick={() => setSidebarOpen(true)} menuOpen={sidebarOpen} />
          {/* Room at the bottom (plus the device's safe area) so the floating
              Legal AI Chat button never covers the last links or rows. The
              chat page has no button and keeps its composer at the bottom. */}
          <main
            id="main-content"
            tabIndex={-1}
            className={cn(
              'relative flex-1 overflow-y-auto focus:outline-none',
              onChat ? 'pb-[env(safe-area-inset-bottom)]' : 'pb-[calc(5.5rem+env(safe-area-inset-bottom))]',
            )}
          >
            <Outlet />
          </main>
          <ChatFab />
          <CommandPalette />
        </div>
      </div>
    </MotionConfig>
  )
}
