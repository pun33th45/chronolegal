import { Menu, Search } from 'lucide-react'
import { SEARCH_SHORTCUT_LABEL } from '@/hooks/useSearchShortcut'
import { ThemeToggle } from '@/components/ui/ThemeToggle'
import { usePaletteStore } from '@/store/paletteStore'

interface HeaderProps {
  onMenuClick: () => void
  menuOpen?: boolean
}

/**
 * Top bar: drawer toggle (mobile) and the command palette trigger (⌘K / Ctrl+K:
 * cases, events, pages, and hand-off to full-text search or chat). Identity lives in the sidebar's account menu, and the page's
 * own heading names the page, so neither is repeated here.
 */
export default function Header({ onMenuClick, menuOpen = false }: HeaderProps) {
  const setPaletteOpen = usePaletteStore((st) => st.setOpen)

  return (
    <header className="flex h-14 flex-shrink-0 items-center gap-3 border-b border-border bg-card px-4 md:px-6">
      <button
        type="button"
        id="nav-menu-button"
        onClick={onMenuClick}
        aria-label="Open navigation menu"
        aria-expanded={menuOpen}
        aria-controls="app-sidebar"
        className="flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:hidden"
      >
        <Menu className="h-4 w-4" aria-hidden="true" />
      </button>

      <button
        type="button"
        onClick={() => setPaletteOpen(true)}
        aria-keyshortcuts="Control+K Meta+K"
        className="group relative flex h-9 w-full max-w-md items-center gap-2 rounded-lg border border-input/60 bg-surface-sunken pl-3 pr-2 text-left text-sm text-muted-foreground transition-[border-color,box-shadow,background-color] hover:border-input hover:bg-card focus-visible:border-ring focus-visible:bg-card focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/25"
      >
        <Search className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
        <span className="flex-1 truncate">Search cases, events, pages…</span>
        {/* The shortcut is announced through aria-keyshortcuts; the visible text names the button. */}
        <kbd aria-hidden="true" className="hidden rounded border border-border bg-card px-1.5 py-0.5 font-sans text-[11px] shadow-sm sm:block">
          {SEARCH_SHORTCUT_LABEL}
        </kbd>
      </button>
      <ThemeToggle className="ml-auto" />
    </header>
  )
}
