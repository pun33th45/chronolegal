import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import {
  BookOpenText,
  BotMessageSquare,
  Calendar,
  FileSearch,
  Landmark,
  ListOrdered,
  Loader2,
  PanelLeftClose,
  Scale,
  Search,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { searchApi } from '@/services/api'
import { cn } from '@/utils/cn'
import { ErrorState } from '@/components/ui/ErrorState'
import { EmptyState } from '@/components/ui/EmptyState'
import { PageHeader } from '@/components/ui/PageHeader'
import { Skeleton } from '@/components/ui/Skeleton'
import { Button } from '@/components/ui/Button'
import { Drawer } from '@/components/ui/Drawer'
import { SelectMenu } from '@/components/ui/SelectMenu'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import type { SearchFilters, SearchResult } from '@/types'
import { courtLabel, displayCaseName, formatJudgmentDate } from '@/lib/caseMeta'
import { getDefaultResults } from '@/lib/preferences'
import { BAND_CLASS, relevanceBand, type RelevanceBand } from '@/lib/relevance'
import { apiErrorText } from '@/lib/apiErrors'
import { chunkIndexFromId } from '@/lib/citations'
import { highlightSegments, queryTerms, snippetWindow } from '@/lib/searchSnippet'

// The backend has one retrieval mode (semantic + rerank); the Hybrid /
// Semantic / Keyword selector is hidden until keyword search exists.
const SEARCH_TYPE = 'hybrid'
// The backend's SearchRequest.query min_length (schemas/search.py).
const MIN_QUERY_LENGTH = 3

/** A request problem (4xx) is explained with the API's own message; anything
 *  else gets the generic "try again" message. */
function searchErrorMessage(error: unknown): string {
  const status = (error as { response?: { status?: number } } | null)?.response?.status
  const detail = status && status >= 400 && status < 500 ? apiErrorText(error) : null
  return detail ?? 'Unable to search the knowledge base right now.'
}

type SearchOptions = { topK: number; searchType: string; filters: SearchFilters }

/** What the filter panel edits; becomes SearchFilters when Search is pressed. */
type Draft = { court: string; yearFrom: string; yearTo: string }

// Starting points for an empty page; each runs a real search.
const EXAMPLES = ['compensation for illegal detention', 'guidelines on arrest and custody', 'right to speedy trial']
const SCORES_KEY = 'chronolegal-search-scores'
const PANEL_KEY = 'chronolegal-search-filters-open'
const THIS_YEAR = new Date().getFullYear()

const isYear = (y: string) => /^\d{4}$/.test(y)

// The API filters on dates; a year range covers whole years.
function toFilters(d: Draft): SearchFilters {
  return {
    court: d.court || null,
    date_from: isYear(d.yearFrom) ? `${d.yearFrom}-01-01` : null,
    date_to: isYear(d.yearTo) ? `${d.yearTo}-12-31` : null,
  }
}
const clean = (f: SearchFilters) => Object.fromEntries(Object.entries(f).filter(([, v]) => v != null && v !== '')) as SearchFilters

function readPanel(): boolean {
  try {
    return localStorage.getItem(PANEL_KEY) !== '0'
  } catch {
    return true
  }
}

export default function SearchPage() {
  // The URL's ?q= is the search that is run and shown (Dashboard hand-off,
  // refresh, back/forward all work). The input below is only a draft until
  // submitted.
  const [searchParams, setSearchParams] = useSearchParams()
  const urlQuery = (searchParams.get('q') ?? '').trim()
  // ?court= (e.g. from the Dashboard's filter) travels with the query.
  const urlCourt = (searchParams.get('court') ?? '').trim()
  const [query, setQuery] = useState(urlQuery)
  const [draft, setDraft] = useState<Draft>({ court: urlCourt, yearFrom: '', yearTo: '' })
  // Default from Settings → Research preferences (saved on this browser).
  const [topK, setTopK] = useState(getDefaultResults)
  // Options as they were when Search was last pressed — editing the filters
  // alone doesn't re-run the search.
  const [submitted, setSubmitted] = useState<SearchOptions>(() => ({
    topK: getDefaultResults(),
    searchType: SEARCH_TYPE,
    filters: urlCourt ? { court: urlCourt } : {},
  }))
  // Narrows the results already shown to one judgment (the API has no
  // per-judgment filter; see TODO_BACKEND B15).
  const [withinCase, setWithinCase] = useState('')

  const wide = useMediaQuery('(min-width: 1024px)')
  const [panelOpen, setPanelOpen] = useState(readPanel)
  const [sheetOpen, setSheetOpen] = useState(false)
  function togglePanel() {
    const next = !panelOpen
    setPanelOpen(next)
    try {
      localStorage.setItem(PANEL_KEY, next ? '1' : '0')
    } catch {
      /* not remembered */
    }
  }

  useEffect(() => {
    setQuery(urlQuery)
    setWithinCase('')
  }, [urlQuery])

  // Back/forward or a new hand-off can change ?court= under us.
  useEffect(() => {
    setDraft((d) => (d.court === urlCourt ? d : { ...d, court: urlCourt }))
    setSubmitted((s) =>
      (s.filters.court || '') === urlCourt ? s : { ...s, filters: clean({ ...s.filters, court: urlCourt || null }) },
    )
  }, [urlCourt])

  const { data: filterOptions } = useQuery({
    queryKey: ['search', 'filters'],
    queryFn: searchApi.filters,
  })

  // A query, not a mutation fired from an effect: React Query dedupes it and
  // keeps its result across StrictMode's development double-mount, which
  // detached the old mutation's observer and lost the handed-off result.
  const search = useQuery({
    queryKey: ['search', 'results', urlQuery, submitted],
    queryFn: () =>
      searchApi.search({
        query: urlQuery,
        top_k: submitted.topK,
        search_type: submitted.searchType,
        filters: clean(submitted.filters) as Record<string, unknown>,
      }),
    // Shorter queries are rejected by the API (422); the page says why instead.
    enabled: urlQuery.length >= MIN_QUERY_LENGTH,
    retry: false,
    // Always re-run on arrival, so results reflect judgments uploaded or
    // deleted moments ago; cached results show meanwhile.
    staleTime: 0,
  })

  const yearError =
    isYear(draft.yearFrom) && isYear(draft.yearTo) && Number(draft.yearFrom) > Number(draft.yearTo)
      ? 'The “from” year is after the “to” year.'
      : null

  function handleSearch(e: React.FormEvent) {
    e.preventDefault()
    const q = query.trim()
    if (!q || yearError) return
    setSheetOpen(false)
    const next = { topK, searchType: SEARCH_TYPE, filters: clean(toFilters(draft)) }
    if (q === urlQuery && JSON.stringify(next) === JSON.stringify(submitted)) {
      search.refetch() // same search pressed again: run it again
      return
    }
    setSubmitted(next)
    setSearchParams(draft.court ? { q, court: draft.court } : { q })
  }

  const [showScores, setShowScores] = useState(() => {
    try {
      return localStorage.getItem(SCORES_KEY) === '1'
    } catch {
      return false
    }
  })
  function toggleScores(on: boolean) {
    setShowScores(on)
    try {
      localStorage.setItem(SCORES_KEY, on ? '1' : '0')
    } catch {
      /* not remembered */
    }
  }

  const terms = useMemo(() => queryTerms(urlQuery), [urlQuery])
  const activeCount = Object.values(clean(submitted.filters)).length + (withinCase ? 1 : 0)
  const activeFilters = Object.values(clean(submitted.filters)).length > 0
  const tooShort = !!urlQuery && urlQuery.length < MIN_QUERY_LENGTH
  const loading = search.isFetching && !search.data
  const data = search.data
  const caseCount = data ? new Set(data.results.map((r) => r.case_id)).size : 0
  const resultCases = useMemo(() => {
    const seen = new Map<string, string>()
    data?.results.forEach((r) => seen.has(r.case_id) || seen.set(r.case_id, displayCaseName(r.case_name)))
    return [...seen].map(([value, label]) => ({ value, label }))
  }, [data])
  const narrowedTo = resultCases.find((c) => c.value === withinCase)
  const shown = data && narrowedTo ? data.results.filter((r) => r.case_id === withinCase) : (data?.results ?? [])

  function runExample(q: string) {
    setQuery(q)
    setSearchParams(draft.court ? { q, court: draft.court } : { q })
  }

  function clearSubmittedFilters() {
    setDraft({ court: '', yearFrom: '', yearTo: '' })
    setWithinCase('')
    setSubmitted((s) => ({ ...s, filters: {} }))
    setSearchParams(urlQuery ? { q: urlQuery } : {})
  }

  const fields = (
    <FilterFields
      idPrefix={wide ? 'sf' : 'sf-sheet'}
      draft={draft}
      setDraft={setDraft}
      courts={filterOptions?.courts ?? []}
      topK={topK}
      setTopK={setTopK}
      yearError={yearError}
      resultCases={resultCases}
      withinCase={narrowedTo ? withinCase : ''}
      setWithinCase={setWithinCase}
      onReset={() => {
        setDraft({ court: '', yearFrom: '', yearTo: '' })
        setWithinCase('')
      }}
    />
  )

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6 md:p-8">
      <PageHeader
        eyebrow="Research"
        title="Search"
        description="Find passages in your judgments by meaning, not just matching words. Results are ordered by how well each passage answers the query."
      />

      {/* Search hero */}
      <form
        id="search-form"
        onSubmit={handleSearch}
        role="search"
        className="rounded-2xl border border-border bg-card px-4 py-5 shadow-md sm:px-6 sm:py-6"
      >
        <div className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <input
              type="search"
              data-primary-search
              aria-label="Search legal judgments"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. compensation for illegal detention"
              autoComplete="off"
              enterKeyHint="search"
              className="h-12 w-full rounded-xl border border-input/70 bg-surface-sunken pl-11 pr-4 text-[15px] text-foreground placeholder:text-muted-foreground transition-[border-color,box-shadow,background-color] hover:border-input focus:border-ring focus:bg-card focus:outline-none focus:ring-[3px] focus:ring-ring/25"
            />
          </div>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="secondary"
              className={cn('h-12 flex-1 sm:flex-none', (wide ? panelOpen : sheetOpen) && 'border-interactive/60 bg-interactive/[0.06]')}
              {...(wide
                ? { 'aria-expanded': panelOpen, 'aria-controls': 'search-filters', onClick: togglePanel }
                : { 'aria-haspopup': 'dialog' as const, onClick: () => setSheetOpen(true) })}
            >
              <SlidersHorizontal className="h-4 w-4" aria-hidden />
              Filters
              {activeCount > 0 && (
                <span className="rounded-full bg-primary px-1.5 text-[11px] font-semibold leading-5 text-primary-foreground">
                  {activeCount}
                  <span className="sr-only"> active</span>
                </span>
              )}
            </Button>
            <Button type="submit" className="h-12 flex-1 px-6 sm:flex-none" disabled={!query.trim() || search.isFetching}>
              {search.isFetching ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Search className="h-4 w-4" aria-hidden />}
              Search
            </Button>
          </div>
        </div>
      </form>

      <div className={cn('grid gap-6', wide && panelOpen && 'grid-cols-[264px_minmax(0,1fr)]')}>
        {wide && panelOpen && (
          <aside id="search-filters" aria-label="Search filters" className="legal-card sticky top-20 h-fit">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-foreground">Filters</h2>
              <button
                type="button"
                onClick={togglePanel}
                aria-label="Hide filters"
                className="rounded-md p-1 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <PanelLeftClose className="h-4 w-4" aria-hidden />
              </button>
            </div>
            {fields}
          </aside>
        )}

        <div className="min-w-0 space-y-4">
          {tooShort && (
            <p role="alert" className="text-sm text-muted-foreground">
              Enter at least {MIN_QUERY_LENGTH} characters to search.
            </p>
          )}

          {!urlQuery && (
            <EmptyState
              className="legal-card"
              icon={<FileSearch className="h-5 w-5" />}
              title="Search across every judgment in your library"
              description="Describe the legal point in your own words. Try one of these:"
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  {EXAMPLES.map((q) => (
                    <Button key={q} variant="secondary" size="sm" onClick={() => runExample(q)}>
                      {q}
                    </Button>
                  ))}
                </div>
              }
            />
          )}

          {search.isError && !loading && (
            <ErrorState
              className="legal-card"
              title="Search didn’t run"
              description={searchErrorMessage(search.error)}
              onRetry={() => search.refetch()}
            />
          )}

          {loading && (
            <div className="space-y-3" aria-busy="true" aria-label="Searching">
              <Skeleton className="h-5 w-56 rounded" />
              {Array.from({ length: 3 }, (_, i) => (
                <Skeleton key={i} className="h-44 rounded-xl" />
              ))}
            </div>
          )}

          {data && !tooShort && !search.isError && (
            <section aria-label="Search results" className={cn('space-y-3 transition-opacity', search.isFetching && 'opacity-60')}>
              {data.results.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
                  <p className="text-sm text-muted-foreground" aria-live="polite">
                    {narrowedTo ? (
                      <>
                        Showing <span className="font-medium text-foreground">{shown.length}</span> of {data.total_results} passages, from{' '}
                        <span className="font-medium text-foreground">{narrowedTo.label}</span>
                      </>
                    ) : (
                      <>
                        <span className="font-medium text-foreground">{data.total_results}</span> passage{data.total_results === 1 ? '' : 's'} from{' '}
                        <span className="font-medium text-foreground">{caseCount}</span> judgment{caseCount === 1 ? '' : 's'}, most relevant first
                      </>
                    )}
                  </p>
                  <label className="inline-flex cursor-pointer select-none items-center gap-2 text-xs text-muted-foreground">
                    <input
                      type="checkbox"
                      role="switch"
                      aria-checked={showScores}
                      checked={showScores}
                      onChange={(e) => toggleScores(e.target.checked)}
                      className="h-3.5 w-3.5 accent-[hsl(var(--primary))]"
                    />
                    Show scores
                  </label>
                </div>
              )}

              {showScores && data.results.length > 0 && (
                <p className="font-mono text-[11px] text-muted-foreground" data-testid="search-debug">
                  {data.latency_ms} ms · type {data.search_type}
                  {data.rewritten_query && data.rewritten_query !== data.query && <> · also retrieved with rewrite: “{data.rewritten_query}”</>}
                </p>
              )}

              {shown.length > 0 ? (
                <ol className="space-y-3">
                  {shown.map((result) => {
                    const rank = data.results.indexOf(result) + 1
                    return (
                      <li key={result.chunk_id || rank}>
                        <SearchResultCard result={result} rank={rank} terms={terms} showScores={showScores} />
                      </li>
                    )
                  })}
                </ol>
              ) : (
                <EmptyState
                  className="legal-card"
                  icon={<Scale className="h-5 w-5" />}
                  title="No passages matched"
                  description={`Nothing in your library matched “${urlQuery}”${activeFilters ? ' with these filters' : ''}. Try other words for the same idea${activeFilters ? ', or clear the filters' : ''}.`}
                  action={
                    <div className="flex flex-wrap justify-center gap-2">
                      {activeFilters && (
                        <Button variant="secondary" onClick={clearSubmittedFilters}>
                          <X className="h-4 w-4" aria-hidden />
                          Clear filters
                        </Button>
                      )}
                      <Link to={`/chat?${new URLSearchParams({ q: urlQuery })}`}>
                        <Button variant="secondary">
                          <BotMessageSquare className="h-4 w-4" aria-hidden />
                          Ask Legal AI Chat
                        </Button>
                      </Link>
                    </div>
                  }
                />
              )}
            </section>
          )}
        </div>
      </div>

      {!wide && (
        <Drawer
          side="bottom"
          open={sheetOpen}
          onClose={() => setSheetOpen(false)}
          title="Filters"
          footer={
            <Button type="submit" form="search-form" className="w-full" disabled={!query.trim() || !!yearError}>
              <Search className="h-4 w-4" aria-hidden />
              Apply and search
            </Button>
          }
        >
          {fields}
        </Drawer>
      )}
    </div>
  )
}

const LABEL = 'mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground'
const YEAR =
  'h-10 w-full min-w-0 rounded-lg border border-input bg-card px-3 text-sm text-foreground shadow-sm tabular-nums placeholder:text-muted-foreground focus:outline-none focus-visible:ring-2 focus-visible:ring-ring aria-[invalid=true]:border-destructive'

function FilterFields({
  idPrefix,
  draft,
  setDraft,
  courts,
  topK,
  setTopK,
  yearError,
  resultCases,
  withinCase,
  setWithinCase,
  onReset,
}: {
  idPrefix: string
  draft: Draft
  setDraft: (d: Draft) => void
  courts: string[]
  topK: number
  setTopK: (n: number) => void
  yearError: string | null
  resultCases: { value: string; label: string }[]
  withinCase: string
  setWithinCase: (id: string) => void
  onReset: () => void
}) {
  const courtOptions = [
    { value: '', label: 'All courts' },
    ...courts.map((c) => ({ value: c, label: courtLabel(c) ?? c })),
  ]
  const year = (key: 'yearFrom' | 'yearTo', label: string, placeholder: string) => (
    <div className="min-w-0">
      <label htmlFor={`${idPrefix}-${key}`} className="sr-only">{label}</label>
      <input
        id={`${idPrefix}-${key}`}
        type="number"
        inputMode="numeric"
        min={1800}
        max={THIS_YEAR}
        placeholder={placeholder}
        value={draft[key]}
        aria-invalid={!!yearError}
        aria-describedby={yearError ? `${idPrefix}-year-error` : undefined}
        onChange={(e) => setDraft({ ...draft, [key]: e.target.value.slice(0, 4) })}
        className={YEAR}
      />
    </div>
  )
  return (
    <div className="space-y-5">
      <div>
        <p className={LABEL}>
          <Landmark className="h-3.5 w-3.5" aria-hidden />
          Court
        </p>
        <SelectMenu label="Court" value={draft.court} onChange={(court) => setDraft({ ...draft, court })} options={courtOptions} />
      </div>

      <fieldset>
        <legend className={LABEL}>
          <Calendar className="h-3.5 w-3.5" aria-hidden />
          Decided between
        </legend>
        <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-2">
          {year('yearFrom', 'From year', 'From')}
          <span className="text-xs text-muted-foreground" aria-hidden>–</span>
          {year('yearTo', 'To year', 'To')}
        </div>
        {yearError && (
          <p id={`${idPrefix}-year-error`} className="mt-1.5 text-xs text-destructive">{yearError}</p>
        )}
      </fieldset>

      <div>
        <p className={LABEL}>
          <Scale className="h-3.5 w-3.5" aria-hidden />
          Judgment
        </p>
        <SelectMenu
          label="Show passages from one judgment"
          value={withinCase}
          onChange={setWithinCase}
          options={[{ value: '', label: 'All judgments in the results' }, ...resultCases]}
          disabled={resultCases.length < 2}
        />
        <p className="mt-1.5 text-[11px] leading-snug text-muted-foreground">
          {resultCases.length < 2 ? 'Available when results come from more than one judgment.' : 'Narrows the results below at once.'}
        </p>
      </div>

      <div>
        <p className={LABEL}>
          <ListOrdered className="h-3.5 w-3.5" aria-hidden />
          Results
        </p>
        <SelectMenu
          label="Number of results"
          value={String(topK)}
          onChange={(v) => setTopK(Number(v))}
          options={[5, 10, 20, 30, 50].map((n) => ({ value: String(n), label: `Top ${n}` }))}
        />
      </div>

      <div className="flex items-center justify-between gap-2 border-t border-border pt-4">
        <button
          type="button"
          onClick={onReset}
          className="rounded-md px-1 text-xs font-medium text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Reset
        </button>
        <p className="text-[11px] text-muted-foreground">Court, years and results apply when you search.</p>
      </div>
    </div>
  )
}

const BAND_LEVEL: Record<RelevanceBand, number> = { High: 3, Medium: 2, Low: 1 }

/** The reranker's band as a three-step meter: bands, never a percentage (see lib/relevance). */
function RelevanceMeter({ band }: { band: RelevanceBand }) {
  return (
    <div className="w-[88px] flex-shrink-0 text-right" data-relevance={band}>
      <div className={cn('text-sm font-semibold', BAND_CLASS[band])}>{band}</div>
      <div className={cn('mt-1 flex gap-0.5', BAND_CLASS[band])} aria-hidden="true">
        {[1, 2, 3].map((n) => (
          <span key={n} className={cn('h-1.5 flex-1 rounded-full', n <= BAND_LEVEL[band] ? 'bg-current' : 'bg-muted')} />
        ))}
      </div>
      <div className="mt-0.5 text-[11px] text-muted-foreground">relevance</div>
    </div>
  )
}

function SearchResultCard({
  result,
  rank,
  terms,
  showScores,
}: {
  result: SearchResult
  rank: number
  terms: string[]
  showScores: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  // Results arrive ordered by relevance_score; shown as a band (see lib/relevance).
  const band = relevanceBand(result.relevance_score)
  const name = displayCaseName(result.case_name)
  const passageIdx = chunkIndexFromId(result.chunk_id)
  const snippet = useMemo(() => snippetWindow(result.chunk_content, terms), [result.chunk_content, terms])
  const shown = expanded ? result.chunk_content.replace(/\s+/g, ' ').trim() : snippet.text
  const date = formatJudgmentDate(result.judgment_date) ?? result.judgment_date
  const sourceHref =
    passageIdx !== null ? `/cases/${result.case_id}/source?passage=${passageIdx}&name=${encodeURIComponent(name)}` : null
  const titleId = `result-${rank}-title`

  return (
    <motion.article
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(rank, 8) * 0.03, duration: 0.18 }}
      aria-labelledby={titleId}
      className="legal-card card-lift p-4 sm:p-5"
    >
      <header className="flex items-start gap-3">
        <span
          className="mt-0.5 flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-md bg-muted text-xs font-semibold tabular-nums text-muted-foreground"
          aria-label={`Rank ${rank}`}
        >
          {rank}
        </span>
        <div className="min-w-0 flex-1">
          <Link
            id={titleId}
            to={`/cases/${result.case_id}`}
            className="rounded-sm font-serif text-base font-semibold leading-snug text-foreground transition-colors hover:text-interactive-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {name}
          </Link>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            {passageIdx !== null && (
              <span className="inline-flex items-center gap-1 rounded-md bg-surface-sunken px-1.5 py-0.5 font-medium text-foreground/80">
                <BookOpenText className="h-3 w-3" aria-hidden />
                Passage {passageIdx + 1}
                {result.page_number != null && `, page ${result.page_number}`}
              </span>
            )}
            {result.court && <span>{courtLabel(result.court)}</span>}
            {result.court && date && <span aria-hidden className="text-border">•</span>}
            {date && <span>{date}</span>}
          </p>
        </div>
        {band && <RelevanceMeter band={band} />}
      </header>

      <blockquote className="mt-3 border-l-2 border-primary/50 pl-3 text-sm leading-relaxed text-foreground/85 sm:ml-9">
        {highlightSegments(shown, terms).map((seg, i) =>
          seg.match ? (
            <mark key={i} className="search-hit">{seg.text}</mark>
          ) : (
            <span key={i}>{seg.text}</span>
          ),
        )}
      </blockquote>

      <footer className="mt-3 flex flex-wrap items-center gap-x-1 gap-y-2 sm:ml-9">
        {sourceHref && (
          <Link
            to={sourceHref}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-interactive/10 px-3 text-xs font-medium text-interactive-ink transition-colors hover:bg-interactive/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <BookOpenText className="h-3.5 w-3.5" aria-hidden />
            Open passage
          </Link>
        )}
        <Link
          to={`/chat?case=${encodeURIComponent(result.case_id)}&name=${encodeURIComponent(name)}`}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-medium text-foreground/80 transition-colors hover:bg-surface hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <BotMessageSquare className="h-3.5 w-3.5" aria-hidden />
          Ask about this
        </Link>
        {snippet.clipped && (
          <Button variant="ghost" size="xs" onClick={() => setExpanded(!expanded)} aria-expanded={expanded}>
            {expanded ? 'Show excerpt' : 'Show full passage'}
          </Button>
        )}
        {showScores && (
          <span className="ml-auto font-mono text-[11px] tabular-nums text-muted-foreground" data-testid="raw-scores">
            rerank {result.relevance_score?.toFixed(4) ?? '—'} · cosine {result.similarity_score.toFixed(4)}
          </span>
        )}
      </footer>
    </motion.article>
  )
}
