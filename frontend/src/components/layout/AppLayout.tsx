import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { MotionConfig } from 'framer-motion'
import { useSearchShortcut } from '@/hooks/useSearchShortcut'
import Sidebar from './Sidebar'
import Header from './Header'
import { ChatFab } from './ChatFab'
import { CommandPalette } from '@/components/CommandPalette'

export default function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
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
        <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
        <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
          <Header onMenuClick={() => setSidebarOpen(true)} />
          {/* Room at the bottom (plus the device's safe area) so the floating
              Legal AI Chat button never covers the last links or rows. The
              chat page has no button and keeps its composer at the bottom. */}
          <main
            className={
              onChat
                ? 'relative flex-1 overflow-y-auto pb-[env(safe-area-inset-bottom)]'
                : 'relative flex-1 overflow-y-auto pb-[calc(5.5rem+env(safe-area-inset-bottom))]'
            }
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
