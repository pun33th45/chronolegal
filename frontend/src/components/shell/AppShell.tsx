import { useEffect, useState, type ReactNode } from 'react'
import { Outlet } from 'react-router-dom'
import { MotionConfig, motion } from 'framer-motion'
import { useSearchShortcut } from '@/hooks/useSearchShortcut'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { CommandPalette } from '@/components/CommandPalette'
import { ChatFab } from '@/components/layout/ChatFab'
import { cn } from '@/utils/cn'
import { ShellSidebar, SIDEBAR_SHORTCUT } from './ShellSidebar'
import { TopBar, useTopBarSlot } from './TopBar'
import { MobileTabBar } from './MobileTabBar'
import { ShellRoutingProvider, useShellRouting, type ShellRouting } from './ShellContext'

/** Same key as the previous shell, so a saved choice carries over. */
export const COLLAPSE_KEY = 'chronolegal-sidebar-collapsed'

function readCollapsed(): boolean | null {
  try {
    const v = localStorage.getItem(COLLAPSE_KEY)
    return v === '1' ? true : v === '0' ? false : null
  } catch {
    return null
  }
}

function typingIn(el: EventTarget | null): boolean {
  const t = el as HTMLElement | null
  return !!t && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))
}

export function AppShell({ routing, badge }: { routing?: ShellRouting; badge?: ReactNode }) {
  return (
    <ShellRoutingProvider value={routing ?? { prefix: '', previewed: [] }}>
      <Shell badge={badge} />
    </ShellRoutingProvider>
  )
}

function Shell({ badge }: { badge?: ReactNode }) {
  const mobile = !useMediaQuery('(min-width: 768px)')
  const wide = useMediaQuery('(min-width: 1024px)')
  const [drawerOpen, setDrawerOpen] = useState(false)
  // Saved choice per browser; without one, the rail is the default on medium screens.
  const [pref, setPref] = useState<boolean | null>(readCollapsed)
  const collapsed = pref ?? !wide
  const { path } = useShellRouting()
  const onChat = path === '/chat' || path.startsWith('/chat/')
  const slot = useTopBarSlot()
  useSearchShortcut()

  function toggleCollapsed() {
    const next = !collapsed
    setPref(next)
    try {
      localStorage.setItem(COLLAPSE_KEY, next ? '1' : '0')
    } catch {
      /* not remembered on this browser */
    }
  }

  // "[" collapses / expands the rail, or opens the drawer on phones.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== SIDEBAR_SHORTCUT || e.ctrlKey || e.metaKey || e.altKey || typingIn(e.target)) return
      if (document.querySelector('[role=dialog][aria-modal=true]:not(#app-sidebar)')) return
      const inDialog = e.target instanceof Element ? e.target.closest('[role=dialog]') : null
      if (inDialog && inDialog.id !== 'app-sidebar') return
      e.preventDefault()
      if (mobile) setDrawerOpen((o) => !o)
      else toggleCollapsed()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mobile, collapsed])

  useEffect(() => setDrawerOpen(false), [path])

  return (
    <MotionConfig reducedMotion="user">
      <div className="relative flex h-screen overflow-hidden bg-background">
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
        <ShellSidebar
          mobile={mobile}
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          collapsed={collapsed}
          onToggleCollapsed={toggleCollapsed}
        />
        <slot.Provider value={slot.el}>
          {/* The scroll area: the top bar is sticky inside it, so pages slide
              under its translucent surface. --shell-bottom is the room the
              phone tab bar takes; full-height pages (chat) subtract it. */}
          <main
            id="main-content"
            tabIndex={-1}
            style={{ '--shell-bottom': mobile ? 'calc(3.5rem + env(safe-area-inset-bottom))' : '0px' } as React.CSSProperties}
            className={cn(
              'relative flex min-w-0 flex-1 flex-col overflow-y-auto focus:outline-none',
              // Room so the floating chat button (desktop) or the tab bar (phones)
              // never covers the last rows. Chat keeps its composer at the bottom.
              onChat ? 'pb-[var(--shell-bottom)]' : mobile ? 'pb-[calc(var(--shell-bottom)+1.5rem)]' : 'pb-24',
            )}
          >
            <TopBar mobile={mobile} menuOpen={drawerOpen} onMenuClick={() => setDrawerOpen(true)} slotRef={slot.ref} badge={badge} />
            <motion.div
              key={path.split('/')[1]}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, ease: 'easeOut' }}
              // Chat fills exactly the space under the top bar (and above the
              // phone tab bar) so its composer stays put and its thread scrolls.
              // Block flow, as pages expect: a page centred with mx-auto then
              // takes the full width instead of shrinking to its content.
              className={cn(
                'min-w-0',
                onChat ? 'h-[calc(100dvh-3.5rem-var(--shell-bottom))] flex-none overflow-hidden' : 'flex-1',
              )}
            >
              <Outlet />
            </motion.div>
          </main>
        </slot.Provider>
        {!mobile && !onChat && <ChatFab />}
        {mobile && <MobileTabBar />}
        <CommandPalette />
      </div>
    </MotionConfig>
  )
}
