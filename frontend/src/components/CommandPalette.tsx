import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import * as Dialog from '@radix-ui/react-dialog'
import {
  BarChart3, Bot, CalendarClock, CornerDownLeft, FileText, FileUp, GitCompareArrows, Home, Library, Loader2, MessageSquarePlus,
  Moon, Search, Shield, Sun,
} from 'lucide-react'
import { casesApi } from '@/services/api'
import type { LegalCaseSummary, TemporalGraph } from '@/types'
import { useAuthStore } from '@/store/authStore'
import { usePaletteStore } from '@/store/paletteStore'
import { useReturnFocus } from '@/hooks/useReturnFocus'
import { useTheme } from '@/lib/theme'
import { displayCaseName } from '@/lib/caseMeta'
import { eventTitle, formatDateLabel } from '@/features/temporal/eventModel'
import { cn } from '@/utils/cn'

interface Item {
  id: string
  group: string
  label: string
  hint?: string
  icon: ReactNode
  run: () => void
  keywords?: string
}

const PAGES: { to: string; label: string; icon: typeof Home; keywords: string }[] = [
  { to: '/dashboard', label: 'Dashboard', icon: Home, keywords: 'home overview' },
  { to: '/knowledge-base', label: 'Browse Library', icon: Library, keywords: 'cases judgments knowledge base' },
  { to: '/chat', label: 'Legal AI Chat', icon: Bot, keywords: 'research ask question' },
  { to: '/compare', label: 'Compare Cases', icon: GitCompareArrows, keywords: 'side by side' },
  { to: '/search', label: 'Search', icon: Search, keywords: 'find full text' },
  { to: '/upload', label: 'Upload Judgment', icon: FileUp, keywords: 'add pdf document' },
  { to: '/analytics', label: 'Analytics', icon: BarChart3, keywords: 'statistics charts' },
]

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

const matches = (q: string, ...fields: (string | undefined | null)[]) => {
  const hay = fields.filter(Boolean).join(' ').toLowerCase()
  return q.split(/\s+/).every((w) => hay.includes(w))
}

/**
 * ⌘K / Ctrl+K: jump to a page, a case (searched by name on the server) or an
 * event from any timeline already opened this session, or hand the text to
 * full-text search or Research Chat. Keyboard: ↑/↓ to move, Enter to open.
 */
export function CommandPalette() {
  const { open, setOpen } = usePaletteStore()
  const contentRef = useRef<HTMLDivElement>(null)
  // No Dialog.Trigger (opened by Ctrl+K or the header field): return focus ourselves.
  const returnFocus = useReturnFocus(open, contentRef)
  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-modal bg-black/40 backdrop-blur-[1px] animate-fade-in" />
        <Dialog.Content
          ref={contentRef}
          onCloseAutoFocus={returnFocus}
          aria-describedby={undefined}
          className="fixed left-1/2 top-[12vh] z-modal w-[min(40rem,calc(100vw-1.5rem))] -translate-x-1/2 overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-lg outline-none animate-fade-in"
        >
          <Dialog.Title className="sr-only">Command palette</Dialog.Title>
          {open && <PaletteBody onClose={() => setOpen(false)} />}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}

function PaletteBody({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const { resolved, toggle } = useTheme()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const listId = useId()
  const listRef = useRef<HTMLDivElement>(null)
  const q = query.trim().toLowerCase()
  const debounced = useDebounced(query.trim(), 200)

  const go = (to: string) => {
    onClose()
    navigate(to)
  }

  const recent = useQuery({
    queryKey: ['palette-recent-cases'],
    queryFn: () => casesApi.list({ page_size: 5, sort_by: 'recent' }),
    staleTime: 60_000,
  })
  const found = useQuery({
    queryKey: ['palette-cases', debounced],
    queryFn: () => casesApi.list({ q: debounced, page_size: 8 }),
    enabled: debounced.length >= 2,
    staleTime: 60_000,
  })

  // Events from every timeline loaded in this session (reading the graph
  // endpoint would extract events for cases never opened, so none is fetched).
  const cachedEvents = useMemo(() => {
    const out: { caseId: string; caseName: string; e: TemporalGraph['events'][number] }[] = []
    for (const [, g] of qc.getQueriesData<TemporalGraph>({ queryKey: ['temporal-graph'] })) {
      if (!g) continue
      for (const e of g.events) out.push({ caseId: g.case_id, caseName: g.case_name, e })
    }
    return out
  }, [qc])

  const items: Item[] = useMemo(() => {
    const list: Item[] = []
    const caseItem = (c: LegalCaseSummary, group: string): Item => ({
      id: `case:${c.case_id}`,
      group,
      label: displayCaseName(c.case_name),
      hint: [c.court, c.judgment_date?.slice(0, 4)].filter(Boolean).join(' · '),
      icon: <FileText className="h-4 w-4" aria-hidden="true" />,
      run: () => go(`/cases/${encodeURIComponent(c.case_id)}`),
    })
    if (q) {
      list.push({
        id: 'search', group: 'Search', label: `Search judgments for “${query.trim()}”`, hint: 'Full text',
        icon: <Search className="h-4 w-4" aria-hidden="true" />,
        run: () => go(`/search?${new URLSearchParams({ q: query.trim() })}`),
      })
      list.push({
        id: 'ask', group: 'Search', label: `Ask Legal AI Chat: “${query.trim()}”`, hint: 'Opens chat with the question filled in',
        icon: <Bot className="h-4 w-4" aria-hidden="true" />,
        run: () => go(`/chat?${new URLSearchParams({ q: query.trim() })}`),
      })
      for (const c of found.data ?? []) list.push(caseItem(c, 'Cases'))
      const ev = cachedEvents.filter(({ e }) => matches(q, eventTitle(e), e.event_label, e.event_description, e.event_date)).slice(0, 6)
      for (const { caseId, caseName, e } of ev) {
        list.push({
          id: `event:${caseId}:${e.event_id}`, group: 'Events', label: eventTitle(e),
          hint: `${e.event_date ? formatDateLabel(e.event_date) : 'No date'} · ${displayCaseName(caseName)}`,
          icon: <CalendarClock className="h-4 w-4" aria-hidden="true" />,
          run: () => go(`/cases/${encodeURIComponent(caseId)}?tab=events&event=${encodeURIComponent(e.event_id)}`),
        })
      }
    } else {
      for (const c of recent.data ?? []) list.push(caseItem(c, 'Recent cases'))
    }
    const pages = [...PAGES, ...(user?.is_admin ? [{ to: '/admin', label: 'Admin', icon: Shield, keywords: 'users settings' }] : [])]
    for (const p of pages) {
      if (q && !matches(q, p.label, p.keywords)) continue
      list.push({ id: `page:${p.to}`, group: 'Pages', label: p.label, icon: <p.icon className="h-4 w-4" aria-hidden="true" />, run: () => go(p.to) })
    }
    const actions: Item[] = [
      { id: 'new-chat', group: 'Actions', label: 'New chat', keywords: 'conversation start', icon: <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />, run: () => go('/chat') },
      {
        id: 'theme', group: 'Actions', label: resolved === 'dark' ? 'Switch to light theme' : 'Switch to dark theme', keywords: 'theme dark light mode appearance',
        icon: resolved === 'dark' ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />,
        run: () => { toggle(); onClose() },
      },
    ]
    for (const a of actions) if (!q || matches(q, a.label, a.keywords)) list.push(a)
    return list
    // go/onClose are stable for the dialog's lifetime.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, query, found.data, recent.data, cachedEvents, user?.is_admin, resolved])

  useEffect(() => setActive(0), [q])
  const current = items[Math.min(active, items.length - 1)]
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-index="${active}"]`)?.scrollIntoView?.({ block: 'nearest' })
  }, [active])

  const groups: [string, { item: Item; index: number }[]][] = []
  items.forEach((item, index) => {
    const g = groups.find(([name]) => name === item.group)
    if (g) g[1].push({ item, index })
    else groups.push([item.group, [{ item, index }]])
  })
  const searching = debounced.length >= 2 && found.isFetching
  // Only the Search / Ask hand-offs are left: say so, and why.
  const onlyHandOffs = !!q && items.every((i) => i.group === 'Search')
  const status = searching
    ? ''
    : found.isError && debounced.length >= 2
      ? 'Case search failed.'
      : onlyHandOffs && debounced.length >= 2 && found.isSuccess
        ? `No cases, events or pages match “${query.trim()}”. Search the full text or ask instead.`
        : items.length === 0
          ? 'No matches.'
          : ''

  return (
    <div className="flex max-h-[70vh] flex-col">
      <div className="flex items-center gap-2 border-b border-border px-4">
        <Search className="h-4 w-4 flex-shrink-0 text-muted-foreground" aria-hidden="true" />
        <input
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={current ? `${listId}-${current.id}` : undefined}
          aria-label="Search cases, events and pages"
          placeholder="Search cases, events, pages…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(a + 1, items.length - 1)) }
            else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)) }
            else if (e.key === 'Home') { e.preventDefault(); setActive(0) }
            else if (e.key === 'End') { e.preventDefault(); setActive(items.length - 1) }
            else if (e.key === 'Enter') { e.preventDefault(); current?.run() }
          }}
          className="h-12 w-full bg-transparent text-[15px] text-foreground placeholder:text-muted-foreground focus:outline-none"
        />
        {searching && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" aria-label="Searching cases" />}
      </div>
      <div role="status" aria-live="polite" className={cn('px-4 text-xs text-muted-foreground', status && 'pt-3')}>
        {status}
        {found.isError && debounced.length >= 2 && !searching && (
          <button type="button" onClick={() => found.refetch()} className="ml-2 font-medium text-interactive-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-sm">
            Retry
          </button>
        )}
      </div>
      <div ref={listRef} id={listId} role="listbox" aria-label="Results" className="flex-1 overflow-y-auto p-1.5">
        {groups.map(([name, entries]) => (
          <div key={name} role="group" aria-label={name} className="mb-1">
            <p className="px-2.5 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground" aria-hidden="true">{name}</p>
            {entries.map(({ item, index }) => {
              const sel = index === active
              return (
                <div
                  key={item.id}
                  id={`${listId}-${item.id}`}
                  data-index={index}
                  role="option"
                  aria-selected={sel}
                  onMouseMove={() => setActive(index)}
                  onClick={item.run}
                  className={cn(
                    'flex cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2 text-sm',
                    sel ? 'bg-accent text-accent-foreground' : 'text-foreground',
                  )}
                >
                  <span className="text-muted-foreground">{item.icon}</span>
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                  {item.hint && <span className="hidden max-w-[45%] truncate text-xs text-muted-foreground sm:inline">{item.hint}</span>}
                  {sel && <CornerDownLeft className="h-3.5 w-3.5 flex-shrink-0 text-muted-foreground" aria-hidden="true" />}
                </div>
              )
            })}
          </div>
        ))}
      </div>
      <div className="flex items-center gap-3 border-t border-border px-4 py-2 text-[11px] text-muted-foreground">
        <span><Kbd>↑</Kbd> <Kbd>↓</Kbd> move</span>
        <span><Kbd>Enter</Kbd> open</span>
        <span><Kbd>Esc</Kbd> close</span>
      </div>
    </div>
  )
}

function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-border bg-muted px-1 py-px font-sans text-[10px]">{children}</kbd>
}
