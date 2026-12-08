import { useId, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, Search, X } from 'lucide-react'
import { courtLabel, displayCaseName, judgeNames, yearOf } from '@/lib/caseMeta'
import { cn } from '@/utils/cn'
import type { LegalCaseSummary } from '@/types'

function meta(c: LegalCaseSummary): string {
  return [courtLabel(c.court), yearOf(c.judgment_date)].filter(Boolean).join(' · ')
}
function bench(c: LegalCaseSummary): string {
  const j = judgeNames(c.judges)
  return j.length ? `${j.slice(0, 2).join(', ')}${j.length > 2 ? ` +${j.length - 2}` : ''}` : ''
}

/**
 * Searchable judgment picker (ARIA combobox with a listbox popup). Typing
 * filters by name, court, year or judge; arrows move, Enter picks, Escape
 * closes. `exclude` greys out the judgment already chosen on the other side.
 */
export function CaseCombobox({
  label,
  value,
  onChange,
  cases,
  exclude,
}: {
  label: string
  value: string
  onChange: (caseId: string) => void
  cases: LegalCaseSummary[]
  exclude?: string
}) {
  const id = useId()
  const listId = `${id}-list`
  const inputRef = useRef<HTMLInputElement>(null)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const selected = cases.find((c) => c.case_id === value)
  // Several uploads can share a title: the date each was added tells them apart.
  const dupes = useMemo(() => {
    const n = new Map<string, number>()
    cases.forEach((c) => n.set(c.case_name, (n.get(c.case_name) ?? 0) + 1))
    return n
  }, [cases])

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return cases
    return cases.filter((c) =>
      [displayCaseName(c.case_name), courtLabel(c.court) ?? '', yearOf(c.judgment_date) ?? '', ...judgeNames(c.judges)]
        .join(' ')
        .toLowerCase()
        .includes(q),
    )
  }, [cases, query])

  function pick(c: LegalCaseSummary) {
    if (c.case_id === exclude) return
    onChange(c.case_id)
    setQuery('')
    setOpen(false)
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) return setOpen(true)
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((i) => (matches.length ? (i + step + matches.length) % matches.length : 0))
    } else if (e.key === 'Enter' && open) {
      e.preventDefault()
      const c = matches[active]
      if (c) pick(c)
    } else if (e.key === 'Escape' && open) {
      e.preventDefault()
      e.stopPropagation()
      setOpen(false)
      setQuery('')
    } else if (e.key === 'Home' || e.key === 'End') {
      if (open && matches.length) setActive(e.key === 'Home' ? 0 : matches.length - 1)
    }
  }

  const shown = open ? query : selected ? displayCaseName(selected.case_name) : ''

  return (
    <div className="relative">
      <label htmlFor={id} className="sr-only">{label}</label>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <input
          ref={inputRef}
          id={id}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && matches[active] ? `${id}-opt-${matches[active].case_id}` : undefined}
          autoComplete="off"
          value={shown}
          placeholder="Search by name, court, year or judge…"
          onChange={(e) => {
            setQuery(e.target.value)
            setActive(0)
            setOpen(true)
          }}
          onFocus={() => setActive(Math.max(0, matches.findIndex((c) => c.case_id === value)))}
          onClick={() => setOpen(true)}
          onBlur={() => {
            setOpen(false)
            setQuery('')
          }}
          onKeyDown={onKeyDown}
          className="h-11 w-full rounded-xl border border-input bg-card pl-9 pr-16 text-sm text-foreground shadow-sm placeholder:text-muted-foreground transition-colors focus:border-ring focus:outline-none focus:ring-2 focus:ring-ring/40"
        />
        <div className="absolute right-2 top-1/2 flex -translate-y-1/2 items-center gap-0.5">
          {selected && !open && (
            <button
              type="button"
              onClick={() => {
                onChange('')
                inputRef.current?.focus()
              }}
              aria-label={`Clear ${label}`}
              className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
          <ChevronDown className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
        </div>
      </div>
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label={`${label} options`}
          className="absolute inset-x-0 top-full z-dropdown mt-1.5 max-h-80 overflow-y-auto rounded-xl border border-border bg-popover p-1 shadow-lg"
        >
          {matches.length === 0 && <li className="px-3 py-2.5 text-sm text-muted-foreground">No judgment matches “{query}”.</li>}
          {matches.map((c, i) => {
            const disabled = c.case_id === exclude
            return (
              <li
                key={c.case_id}
                id={`${id}-opt-${c.case_id}`}
                role="option"
                aria-selected={c.case_id === value}
                aria-disabled={disabled || undefined}
                // mousedown, not click: keeps focus in the input until the pick is made.
                onMouseDown={(e) => {
                  e.preventDefault()
                  pick(c)
                }}
                onMouseEnter={() => setActive(i)}
                className={cn(
                  'flex cursor-pointer items-start gap-2 rounded-lg px-3 py-2',
                  i === active && 'bg-accent',
                  disabled && 'cursor-not-allowed opacity-50',
                )}
              >
                <Check className={cn('mt-0.5 h-4 w-4 flex-shrink-0 text-interactive-ink', c.case_id !== value && 'invisible')} aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-foreground">{displayCaseName(c.case_name)}</span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {[
                      meta(c),
                      bench(c),
                      (dupes.get(c.case_name) ?? 0) > 1 ? `added ${new Date(c.created_at).toLocaleDateString('en-IN')}` : '',
                    ]
                      .filter(Boolean)
                      .join(' · ') || 'Details not recorded'}
                    {disabled ? ' · chosen on the other side' : ''}
                  </span>
                </span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/** The chosen judgment in brief, under its picker. */
export function CaseMiniSummary({ c }: { c: LegalCaseSummary }) {
  const b = bench(c)
  return (
    <div className="mt-3 rounded-xl border border-border bg-surface-sunken/50 p-3">
      <p className="font-serif text-base font-semibold leading-snug text-foreground">{displayCaseName(c.case_name)}</p>
      <p className="mt-0.5 text-xs text-muted-foreground">{meta(c) || 'Court and year not recorded'}</p>
      {b && <p className="mt-0.5 truncate text-xs text-muted-foreground">Bench: {b}</p>}
      <p className="mt-0.5 text-xs text-muted-foreground">{c.chunk_count.toLocaleString('en-IN')} indexed passages</p>
    </div>
  )
}
