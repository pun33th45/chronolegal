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
        className="fixed right-4 z-40 flex h-14 w-14 items-center justify-center rounded-full border border-[#C8A951]/60 bg-legal-navy text-[#E8D9A8] shadow-[0_6px_20px_-6px_rgba(15,27,61,0.45),0_2px_6px_rgba(15,27,61,0.18)] transition-[transform,box-shadow,background-color] duration-150 hover:-translate-y-0.5 hover:bg-legal-navy-light hover:text-[#C8A951] hover:shadow-[0_10px_26px_-6px_rgba(15,27,61,0.5),0_3px_8px_rgba(15,27,61,0.2)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C8A951] focus-visible:ring-offset-2 focus-visible:ring-offset-background active:translate-y-0 md:right-6"
        style={{ bottom: 'calc(1rem + env(safe-area-inset-bottom))' }}
      >
        <MessageSquareText className="h-6 w-6" aria-hidden="true" />
      </Link>
    </Tooltip>
  )
}
