import { Link, useLocation } from 'react-router-dom'
import { MessageSquareText } from 'lucide-react'
import { Tooltip } from '@/components/ui/Tooltip'

/**
 * Floating shortcut to Legal AI Chat on every signed-in page (rendered by
 * AppLayout, so never on login/sign-up), hidden on the chat page itself.
 * Sits inside <main>'s bottom padding plus the device's safe area, so it
 * never covers the last row of a page.
 */
export function ChatFab() {
  const { pathname } = useLocation()
  if (pathname === '/chat' || pathname.startsWith('/chat/')) return null
  return (
    <Tooltip content="Ask Legal AI" side="left">
      <Link
        to="/chat"
        aria-label="Open Legal AI Chat"
        className="fixed right-4 z-40 flex h-14 w-14 items-center justify-center rounded-full border border-structure-indicator/50 bg-structure text-structure-foreground shadow-lg transition-[transform,box-shadow,background-color,color] duration-150 hover:-translate-y-0.5 hover:bg-structure-raised hover:text-structure-indicator focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background active:translate-y-0 active:scale-95 motion-reduce:transition-none motion-reduce:hover:translate-y-0 md:right-6"
        style={{ bottom: 'calc(1rem + env(safe-area-inset-bottom))' }}
      >
        <MessageSquareText className="h-6 w-6" aria-hidden="true" />
      </Link>
    </Tooltip>
  )
}
