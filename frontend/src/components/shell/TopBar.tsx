import { createContext, useContext, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ChevronRight, Menu, Search } from 'lucide-react'
import { cn } from '@/utils/cn'
import { SEARCH_SHORTCUT_LABEL } from '@/hooks/useSearchShortcut'
import { usePaletteStore } from '@/store/paletteStore'
import { useAuthStore } from '@/store/authStore'
import { casesApi, chatApi } from '@/services/api'
import { displayCaseName, titleCase } from '@/lib/caseMeta'
import { Avatar } from '@/components/ui/Avatar'
import { entryFor } from './nav'
import { useShellRouting } from './ShellContext'

// ── Page actions slot ──────────────────────────────────────────────────────
// A page renders <TopBarActions>…</TopBarActions>; the buttons appear on the
// right of the top bar (e.g. Upload on the Library). Outside the shell
// (tests, previews) they render nothing.
const SlotCtx = createContext<HTMLElement | null>(null)

export function TopBarActions({ children }: { children: ReactNode }) {
  const el = useContext(SlotCtx)
  return el ? createPortal(children, el) : null
}

export function useTopBarSlot() {
  const [el, setEl] = useState<HTMLElement | null>(null)
  return { el, ref: setEl, Provider: SlotCtx.Provider }
}

// ── Breadcrumb ─────────────────────────────────────────────────────────────
type Crumb = { label: string; to?: string }

function useCrumbs(path: string): Crumb[] {
  const seg = path.split('/').filter(Boolean)
  const caseId = seg[0] === 'cases' || (seg[0] === 'knowledge-base' && seg[2] === 'chunks') ? seg[1] : undefined
  const convId = seg[0] === 'chat' ? seg[1] : undefined
  // Same keys as the pages themselves, so this shares their request.
  const kase = useQuery({ queryKey: ['case', caseId], queryFn: () => casesApi.get(caseId!), enabled: !!caseId, staleTime: 60_000 })
  const conv = useQuery({ queryKey: ['conversation', convId], queryFn: () => chatApi.getConversation(convId!), enabled: !!convId, staleTime: 30_000 })

  if (seg[0] === 'settings') return [{ label: 'Settings' }]
  if (seg[0] === 'profile') return [{ label: 'Profile' }]
  const entry = entryFor(path)
  if (!entry) return []
  const root: Crumb = { label: entry.label, to: entry.to }
  if (seg[0] === 'upload') return [root, { label: 'Upload' }]
  if (caseId) {
    const name = kase.data ? displayCaseName(kase.data.case_name) : 'Judgment'
    if (seg[0] === 'knowledge-base') return [root, { label: name, to: `/cases/${caseId}` }, { label: 'Index inspector' }]
    if (seg[2] === 'source') return [root, { label: name, to: `/cases/${caseId}` }, { label: 'Source' }]
    return [root, { label: name }]
  }
  if (convId) return [root, { label: conv.data?.title || 'Research thread' }]
  return [{ label: entry.label }]
}

function Breadcrumb({ path }: { path: string }) {
  const { href } = useShellRouting()
  const crumbs = useCrumbs(path)
  if (!crumbs.length) return null
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1 text-sm">
        {crumbs.map((c, i) => {
          const last = i === crumbs.length - 1
          return (
            <li key={i} className={cn('flex items-center gap-1', last ? 'min-w-0' : 'hidden flex-shrink-0 sm:flex')}>
              {c.to && !last ? (
                <Link
                  to={href(c.to)}
                  className="truncate rounded-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {c.label}
                </Link>
              ) : (
                <span aria-current={last ? 'page' : undefined} className={cn('truncate', last ? 'font-medium text-foreground' : 'text-muted-foreground')}>
                  {c.label}
                </span>
              )}
              {!last && <ChevronRight className="h-3.5 w-3.5 flex-shrink-0 text-muted-foreground/70" aria-hidden="true" />}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

// ── Top bar ────────────────────────────────────────────────────────────────
export function TopBar({
  mobile,
  menuOpen,
  onMenuClick,
  slotRef,
  badge,
}: {
  mobile: boolean
  menuOpen: boolean
  onMenuClick: () => void
  slotRef: (el: HTMLElement | null) => void
  /** Small label after the breadcrumb (the dev preview marks itself). */
  badge?: ReactNode
}) {
  const { path } = useShellRouting()
  const setPaletteOpen = usePaletteStore((s) => s.setOpen)
  const user = useAuthStore((s) => s.user)
  const name = titleCase(user?.full_name || user?.username || '')

  return (
    <header className="sticky top-0 z-sticky flex h-14 flex-shrink-0 items-center gap-3 border-b border-border/70 bg-background/75 px-4 backdrop-blur-md supports-[backdrop-filter]:bg-background/65 md:px-6">
      {mobile && (
        <button
          type="button"
          id="nav-menu-button"
          onClick={onMenuClick}
          aria-label="Open navigation menu"
          aria-expanded={menuOpen}
          aria-controls="app-sidebar"
          className="-ml-1 flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Menu className="h-[18px] w-[18px]" aria-hidden="true" />
        </button>
      )}

      <div className="flex min-w-0 flex-1 items-center gap-2 lg:flex-none lg:basis-[28%]">
        <Breadcrumb path={path} />
        {badge}
      </div>

      <div className="flex flex-shrink-0 justify-center lg:flex-1">
        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          aria-keyshortcuts="Control+K Meta+K"
          aria-label={mobile ? 'Search cases, events, pages' : undefined}
          className={cn(
            'group flex h-9 items-center gap-2 rounded-full border border-input/50 bg-card/80 text-left text-sm text-muted-foreground shadow-sm',
            'transition-[border-color,box-shadow,background-color] hover:border-input hover:bg-card',
            'focus-visible:border-ring focus-visible:bg-card focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/25',
            mobile ? 'w-9 justify-center' : 'w-full max-w-lg pl-3.5 pr-2',
          )}
        >
          <Search className="h-4 w-4 flex-shrink-0" aria-hidden="true" />
          {!mobile && <span className="flex-1 truncate">Search cases, events, pages…</span>}
          {!mobile && (
            <kbd aria-hidden="true" className="rounded-full border border-border bg-surface-sunken px-2 py-0.5 font-sans text-[11px]">
              {SEARCH_SHORTCUT_LABEL}
            </kbd>
          )}
        </button>
      </div>

      <div className="flex flex-shrink-0 items-center justify-end gap-2 lg:basis-[28%]">
        <div ref={slotRef} className="flex items-center gap-2 empty:hidden" />
        {mobile && (
          <Link to="/profile" aria-label="Your profile" className="rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <span aria-hidden="true">
              <Avatar name={name || undefined} />
            </span>
          </Link>
        )}
      </div>
    </header>
  )
}
