import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Menu, Search } from 'lucide-react'
import { SEARCH_SHORTCUT_LABEL } from '@/hooks/useSearchShortcut'
import { ThemeToggle } from '@/components/ui/ThemeToggle'

interface HeaderProps {
  onMenuClick: () => void
}

/**
 * Top bar: drawer toggle (mobile) and a global judgment search that hands off
 * to /search?q=. Identity lives in the sidebar's account menu, and the page's
 * own heading names the page, so neither is repeated here.
 */
export default function Header({ onMenuClick }: HeaderProps) {
  const location = useLocation()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  // The Search page has its own, fuller search box.
  const showSearch = !location.pathname.startsWith('/search')

  return (
    <header className="flex h-14 flex-shrink-0 items-center gap-3 border-b border-border bg-card/50 px-4 backdrop-blur-sm md:px-6">
      <button
        type="button"
        onClick={onMenuClick}
        aria-label="Open navigation menu"
        className="flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary md:hidden"
      >
        <Menu className="h-4 w-4" aria-hidden="true" />
      </button>

      {showSearch && (
        <form
          role="search"
          className="relative w-full max-w-md"
          onSubmit={(e) => {
            e.preventDefault()
            const q = query.trim()
            if (!q) return
            setQuery('')
            navigate(`/search?${new URLSearchParams({ q }).toString()}`)
          }}
        >
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <input
            type="search"
            data-global-search
            aria-label="Search judgments"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search judgments…"
            autoComplete="off"
            enterKeyHint="search"
            className="h-9 w-full rounded-lg border border-input bg-background pl-9 pr-16 text-sm text-foreground placeholder:text-muted-foreground transition-colors focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
          <kbd className="pointer-events-none absolute right-2.5 top-1/2 hidden -translate-y-1/2 rounded border border-border bg-muted px-1.5 py-0.5 font-sans text-[11px] text-muted-foreground sm:block">
            {SEARCH_SHORTCUT_LABEL}
          </kbd>
        </form>
      )}
      <ThemeToggle className="ml-auto" />
    </header>
  )
}
