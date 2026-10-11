import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, ChevronDown, FileUp, Search, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { courtLabel } from '@/lib/caseMeta'
import { SEARCH_SHORTCUT_LABEL } from '@/hooks/useSearchShortcut'
import { LINK_FOCUS } from './SectionHeader'

const SUGGESTIONS = [
  'Custodial violence and Article 21',
  'Arrest safeguards for police',
  'Compensation for illegal detention',
  'Right to speedy trial',
]

/** Builds the Search page URL — the same route and params the Search page reads. */
export function searchUrl(query: string, court?: string): string {
  const params = new URLSearchParams({ q: query })
  if (court) params.set('court', court)
  return `/search?${params.toString()}`
}

interface Props {
  /** e.g. "Searching 7 judgments across 1 court"; null while unknown. */
  scopeHint: string | null
  courts: string[]
}

export function SearchHero({ scopeHint, courts }: Props) {
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState('')
  const [court, setCourt] = useState('')
  const [showFilters, setShowFilters] = useState(false)

  // Desktop only: on touch devices focusing would pop the keyboard open.
  useEffect(() => {
    if (window.matchMedia('(min-width: 1024px) and (pointer: fine)').matches) inputRef.current?.focus()
  }, [])

  function run(q: string) {
    const trimmed = q.trim()
    if (trimmed) navigate(searchUrl(trimmed, court || undefined))
  }

  const courtOptions = courts.map((c) => ({ value: c, label: courtLabel(c) })).filter((c) => c.label)

  return (
    <section aria-labelledby="search-heading" className="rounded-2xl border border-border bg-card px-5 py-6 shadow-sm sm:px-8 sm:py-7">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          run(query)
        }}
      >
        <label htmlFor="dashboard-research" id="search-heading" className="font-serif text-xl font-semibold text-foreground sm:text-2xl">
          What are you researching?
        </label>
        {scopeHint && <p className="mt-1.5 text-sm text-muted-foreground">{scopeHint}</p>}

        <div className="mt-5 flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <input
              ref={inputRef}
              id="dashboard-research"
              data-primary-search
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. basic structure doctrine"
              autoComplete="off"
              enterKeyHint="search"
              className="h-12 w-full rounded-xl border border-input bg-background pl-11 pr-20 text-[15px] text-foreground placeholder:text-muted-foreground transition-colors focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/40"
            />
            <kbd className="pointer-events-none absolute right-3 top-1/2 hidden -translate-y-1/2 rounded border border-border bg-muted px-1.5 py-0.5 font-sans text-[11px] text-muted-foreground sm:block">
              {SEARCH_SHORTCUT_LABEL}
            </kbd>
          </div>
          <Button type="submit" size="lg" className="h-12 shrink-0 gap-2 px-6">
            Search
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => run(s)}
              className="rounded-full border border-border bg-background px-3 py-1 text-xs text-foreground transition-colors hover:border-primary/60 hover:bg-accent/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              {s}
            </button>
          ))}
          <button
            type="button"
            onClick={() => setShowFilters((v) => !v)}
            aria-expanded={showFilters}
            aria-controls="dashboard-filters"
            className="ml-auto inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          >
            <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
            Filters{court ? ' (1)' : ''}
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showFilters ? 'rotate-180' : ''}`} aria-hidden="true" />
          </button>
        </div>

        {showFilters && (
          <div id="dashboard-filters" className="mt-3 flex flex-wrap items-end gap-3 rounded-xl border border-border bg-background/60 p-3">
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Court
              <select
                value={court}
                onChange={(e) => setCourt(e.target.value)}
                className="h-9 min-w-[200px] rounded-lg border border-input bg-background px-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary/40"
              >
                <option value="">All courts</option>
                {courtOptions.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
      </form>

      <div className="mt-6 flex flex-col gap-3 border-t border-border pt-5 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground">
          Prefer to ask a question?{' '}
          <Link to="/chat" className={`whitespace-nowrap font-medium text-foreground transition-colors hover:text-[#8A6A1F] ${LINK_FOCUS}`}>
            Open Legal AI Chat →
          </Link>
        </p>
        <Link to="/upload" className="shrink-0 self-start sm:self-auto">
          <Button variant="secondary" size="sm" className="gap-1.5 whitespace-nowrap">
            <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
            Upload Judgment
          </Button>
        </Link>
      </div>
    </section>
  )
}
