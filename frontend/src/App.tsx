import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useSearchParams } from 'react-router-dom'
import { useAuthStore } from '@/store/authStore'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { Spinner } from '@/components/ui/Spinner'

// Pages
import LandingPage from '@/pages/LandingPage'
import { AuthLayout } from '@/components/auth/AuthLayout'
import { loginPathFor, safeNext } from '@/lib/returnTo'
import LoginPage from '@/pages/LoginPage'
import RegisterPage from '@/pages/RegisterPage'
import GoogleCallbackPage from '@/pages/GoogleCallbackPage'
import LegalPage from '@/pages/LegalPage'
import DashboardPage from '@/pages/DashboardPage'
import KnowledgeBasePage from '@/pages/KnowledgeBasePage'
import ChatPage from '@/pages/ChatPage'
import SearchPage from '@/pages/SearchPage'
import UploadPage from '@/pages/UploadPage'
import CaseViewerPage from '@/pages/CaseViewerPage'
import ComparePage from '@/pages/ComparePage'
import SettingsPage from '@/pages/SettingsPage'
import ProfilePage from '@/pages/ProfilePage'

// Layout
import { AppShell } from '@/components/shell/AppShell'

// Lazy-loaded: pull in the ~400KB recharts bundle (Analytics) or are rarely
// visited (Admin) — deferring them keeps that weight out of everyone else's
// initial load instead of shipping it on every login.
const AnalyticsPage = lazy(() => import('@/pages/AnalyticsPage'))
const BenchmarksPage = lazy(() => import('@/pages/BenchmarksPage'))
const BenchmarkPresentationPage = lazy(() => import('@/pages/BenchmarkPresentationPage'))
const BenchmarkHighlightsPage = lazy(() => import('@/pages/BenchmarkHighlightsPage'))
const AdminPage = lazy(() => import('@/pages/AdminPage'))
// pdf.js is only loaded when a source PDF is opened.
const SourceViewerPage = lazy(() => import('@/pages/SourceViewerPage'))
const IndexInspectorPage = lazy(() => import('@/pages/IndexInspectorPage'))

// Dev only: palette preview. `import.meta.env.DEV` is false in `vite build`,
// so the import (and the route) is dropped from production bundles.
const ThemePreviewPage = import.meta.env.DEV ? lazy(() => import('@/dev/ThemePreviewPage')) : null
// Dev only: the new layouts (shell, dashboard, chat) on live data, before roll-out.
const LayoutsPreview = import.meta.env.DEV ? lazy(() => import('@/dev/layouts/LayoutsPreview')) : null

function PageFallback() {
  return (
    <div className="flex items-center justify-center h-full py-24">
      <Spinner />
    </div>
  )
}

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuthStore()
  const location = useLocation()
  // Remember the page so sign-in can return here.
  return isAuthenticated ? <>{children}</> : <Navigate to={loginPathFor(location.pathname + location.search)} replace />
}

function PublicRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated } = useAuthStore()
  const [params] = useSearchParams()
  return isAuthenticated ? <Navigate to={safeNext(params.get('next')) ?? '/dashboard'} replace /> : <>{children}</>
}

export default function App() {
  // Rendered outside the app router: each preview panel has its own MemoryRouter.
  if (ThemePreviewPage && window.location.pathname === '/dev/themes') {
    return <Suspense fallback={<PageFallback />}><ThemePreviewPage /></Suspense>
  }
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          {/* Public routes */}
          <Route path="/" element={<LandingPage />} />
          {/* One layout for both, so switching keeps the brand panel and only the form changes. */}
          <Route element={<PublicRoute><AuthLayout /></PublicRoute>}>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
          </Route>
          <Route path="/auth/google/callback" element={<GoogleCallbackPage />} />
          {/* Presentation mode: full screen, outside the app shell, signed-in only. */}
          <Route
            path="/benchmarks/:runId/present"
            element={<ProtectedRoute><Suspense fallback={<PageFallback />}><BenchmarkPresentationPage /></Suspense></ProtectedRoute>}
          />
          {/* Highlights: the measures where ChronoLegal leads in a run (full results stay on /benchmarks). */}
          <Route
            path="/benchmarks/:runId/highlights"
            element={<ProtectedRoute><Suspense fallback={<PageFallback />}><BenchmarkHighlightsPage /></Suspense></ProtectedRoute>}
          />
          {LayoutsPreview && (
            <Route
              path="/dev/layouts/*"
              element={<ProtectedRoute><Suspense fallback={<PageFallback />}><LayoutsPreview /></Suspense></ProtectedRoute>}
            />
          )}
          <Route path="/privacy" element={<LegalPage kind="privacy" />} />
          <Route path="/terms" element={<LegalPage kind="terms" />} />

          {/* Protected routes with layout */}
          <Route
            path="/"
            element={<ProtectedRoute><AppShell /></ProtectedRoute>}
          >
            <Route path="dashboard" element={<DashboardPage />} />
            <Route path="knowledge-base" element={<KnowledgeBasePage />} />
            <Route
              path="knowledge-base/:caseId/chunks"
              element={<Suspense fallback={<PageFallback />}><IndexInspectorPage /></Suspense>}
            />
            <Route path="chat" element={<ChatPage />} />
            <Route path="chat/:conversationId" element={<ChatPage />} />
            <Route path="search" element={<SearchPage />} />
            <Route path="compare" element={<ComparePage />} />
            <Route path="upload" element={<UploadPage />} />
            <Route
              path="analytics"
              element={<Suspense fallback={<PageFallback />}><AnalyticsPage /></Suspense>}
            />
            <Route
              path="benchmarks"
              element={<Suspense fallback={<PageFallback />}><BenchmarksPage /></Suspense>}
            />
            <Route
              path="cases/:caseId/source"
              element={<Suspense fallback={<PageFallback />}><SourceViewerPage /></Suspense>}
            />
            <Route path="cases/:caseId" element={<CaseViewerPage />} />
            <Route
              path="admin"
              element={<Suspense fallback={<PageFallback />}><AdminPage /></Suspense>}
            />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="profile" element={<ProfilePage />} />
          </Route>

          {/* Fallback */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  )
}
