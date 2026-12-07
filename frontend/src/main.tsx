import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'react-hot-toast'
import App from './App'
import { QueryDevtoolsShortcut } from './components/dev/QueryDevtoolsShortcut'
import './styles/globals.css'
import { clearCacheOnUserChange } from './lib/sessionCache'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5 * 60 * 1000,
      retry: 2,
      refetchOnWindowFocus: false,
    },
    mutations: {
      retry: 0,
    },
  },
})

// Per-user data (permissions, history) must not outlive the user who loaded it.
clearCacheOnUserChange(queryClient)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
      <Toaster
        position="top-right"
        toastOptions={{
          // Theme tokens, so toasts follow light/dark mode.
          style: {
            background: 'hsl(var(--popover))',
            color: 'hsl(var(--popover-foreground))',
            border: '1px solid hsl(var(--border))',
            boxShadow: 'var(--shadow-lg)',
            fontSize: '14px',
          },
          success: { iconTheme: { primary: '#C8A951', secondary: '#0F1B3D' } },
          error: { iconTheme: { primary: '#ef4444', secondary: '#fff' } },
        }}
      />
      {/* Dev only, no floating launcher: Ctrl+Shift+D toggles the panel. */}
      <QueryDevtoolsShortcut />
    </QueryClientProvider>
  </StrictMode>,
)
