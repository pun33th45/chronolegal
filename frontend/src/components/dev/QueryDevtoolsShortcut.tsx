import { lazy, Suspense, useEffect, useState } from 'react'

// React Query devtools without the floating launcher: development builds only,
// toggled with Ctrl+Shift+D (⌘⇧D on macOS), closed with Escape. The panel is
// lazy-loaded, so neither it nor the shortcut ships in production builds.
const Panel = import.meta.env.DEV
  ? lazy(() => import('@tanstack/react-query-devtools').then((m) => ({ default: m.ReactQueryDevtoolsPanel })))
  : null

export function QueryDevtoolsShortcut() {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    if (!Panel) return
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'd') {
        e.preventDefault()
        setOpen((v) => !v)
      } else if (e.key === 'Escape') {
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  if (!Panel || !open) return null
  return (
    <div className="fixed inset-x-0 bottom-0 z-[100] h-[45vh] border-t border-border shadow-2xl">
      <Suspense fallback={null}>
        <Panel style={{ height: '100%' }} onClose={() => setOpen(false)} />
      </Suspense>
    </div>
  )
}
