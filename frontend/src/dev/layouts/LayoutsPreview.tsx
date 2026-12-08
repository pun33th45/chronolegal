import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from '@/components/shell/AppShell'
import { Spinner } from '@/components/ui/Spinner'

const DashboardPreview = lazy(() => import('./DashboardPreview'))
const ChatPreview = lazy(() => import('./ChatPreview'))

const routing = { prefix: '/dev/layouts', previewed: ['/dashboard', '/chat'] }

const badge = (
  <span className="hidden flex-shrink-0 rounded-full border border-primary/40 bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary-ink sm:inline">
    Layout preview
  </span>
)

const fallback = (
  <div className="flex flex-1 items-center justify-center py-24">
    <Spinner />
  </div>
)

/** Dev only: the new shell, dashboard and chat layouts, on live data, before roll-out. */
export default function LayoutsPreview() {
  return (
    <Routes>
      <Route element={<AppShell routing={routing} badge={badge} />}>
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<Suspense fallback={fallback}><DashboardPreview /></Suspense>} />
        <Route path="chat" element={<Suspense fallback={fallback}><ChatPreview /></Suspense>} />
        <Route path="chat/:conversationId" element={<Suspense fallback={fallback}><ChatPreview /></Suspense>} />
      </Route>
    </Routes>
  )
}
