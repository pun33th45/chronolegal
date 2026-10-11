import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { MotionConfig } from 'framer-motion'
import { useSearchShortcut } from '@/hooks/useSearchShortcut'
import Sidebar from './Sidebar'
import Header from './Header'

export default function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const location = useLocation()
  useSearchShortcut()

  // Close the mobile drawer whenever the route changes
  useEffect(() => {
    setSidebarOpen(false)
  }, [location.pathname])

  // Animations honour the OS 'reduce motion' setting.
  return (
    <MotionConfig reducedMotion="user">
      <div className="flex h-screen bg-background overflow-hidden">
        <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
        <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
          <Header onMenuClick={() => setSidebarOpen(true)} />
          {/* Below md, room at the bottom so a floating corner button (the dev
              server's query devtools today) never covers the last links,
              plus the device's safe area (home indicator). */}
          <main className="flex-1 overflow-y-auto pb-[calc(5rem+env(safe-area-inset-bottom))] md:pb-0">
            <Outlet />
          </main>
        </div>
      </div>
    </MotionConfig>
  )
}
