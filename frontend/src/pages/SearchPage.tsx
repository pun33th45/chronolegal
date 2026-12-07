import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import { BookOpenText, BotMessageSquare, Calendar, FileSearch, Loader2, Scale, Search, SlidersHorizontal, X } from 'lucide-react'
import { searchApi } from '@/services/api'
import { cn } from '@/utils/cn'
import { ErrorState } from '@/components/ui/ErrorState'
import { EmptyState } from '@/components/ui/EmptyState'
import { PageHeader } from '@/components/ui/PageHeader'
import { Skeleton } from '@/components/ui/Skeleton'
import { Button } from '@/components/ui/Button'
import type { SearchFilters, SearchResult } from '@/types'
import { courtLabel, displayCaseName, formatJudgmentDate } from '@/lib/caseMeta'
import { getDefaultResults } from '@/lib/preferences'
import { BAND_CLASS, relevanceBand } from '@/lib/relevance'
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

// Starting points for an empty page; each runs a real search.
const EXAMPLES = ['compensation for illegal detention', 'guidelines on arrest and custody', 'right to speedy trial']
const SCORES_KEY = 'chronolegal-search-scores'

const field = 'w-full h-10 px-3 bg-card border border-border rounded-lg text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-ring'

export default function SearchPage() {
  // The URL's ?q= is the search that is run and shown (Dashboard hand-off,
  // refresh, back/forward all work). The input below is only a draft until
  // submitted.
  const [searchParams, setSearchParams] = useSearchParams()
  const urlQuery = (searchParams.get('q') ?? '').trim()
  // ?court= (e.g. from the Dashboard's filter) travels with the query.
  const urlCourt = (searchParams.get('court') ?? '').trim()
  const [query, setQuery] = useState(urlQuery)
  const [showFilters, setShowFilters] = useState(!!urlCourt)
  const [filters, setFilters] = useState<SearchFilters>(() => (urlCourt ? { court: urlCourt } : {}))
  // Default from Settings → Research preferences (saved on this browser).
  const [topK, setTopK] = useState(getDefaultResults)
  // Options as they were when Search was last pressed — editing the filters
  // alone doesn't re-run the search, matching the original behaviour.
  const [submitted, setSubmitted] = useState<SearchOptions>(() => ({
    topK: getDefaultResults(),
    searchType: SEARCH_TYPE,
    filters: urlCourt ? { court: urlCourt } : {},
  }))

  useEffect(() => {
    setQuery(urlQuery)
  }, [urlQuery])

  // Back/forward or a new hand-off can change ?court= under us.
  useEffect(() => {
    const court = urlCourt || null
    setFilters((f) => ((f.court || '') === urlCourt ? f : { ...f, court }))
    setSubmitted((s) =>
      (s.filters.court || '') === urlCourt ? s : { ...s, filters: { ...s.filters, court } },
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
        filters: Object.fromEntries(
          Object.entries(submitted.filters).filter(([, v]) => v != null && v !== ''),
        ),
      }),
    // Shorter queries are rejected by the API (422); the page says why instead.
    enabled: urlQuery.length >= MIN_QUERY_LENGTH,
    retry: false,
    // Always re-run on arrival (like the old mutation), so results reflect
    // judgments uploaded or deleted moments ago; cached results show meanwhile.
    staleTime: 0,
  })

  function handleSearch(e: React.FormEvent) {
    e.preventDefault()
    const q = query.trim()
    if (!q) return
    const next = { topK, searchType: SEARCH_TYPE, filters }
    if (q === urlQuery && JSON.stringify(next) === JSON.stringify(submitted)) {
      search.refetch() // same search pressed again: run it again
      return
    }
    setSubmitted(next)
    setSearchParams(filters.court ? { q, court: filters.court } : { q })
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
  const activeFilters = Object.values(submitted.filters).some((v) => v != null && v !== '')
  const tooShort = !!urlQuery && urlQuery.length < MIN_QUERY_LENGTH
  const loading = search.isFetching && !search.data
  const data = search.data
  const caseCount = data ? new Set(data.results.map((r) => r.case_id)).size : 0

  function runExample(q: string) {
    setQuery(q)
    setSearchParams(filters.court ? { q, court: filters.court } : { q })
  }

  function clearSubmittedFilters() {
    setFilters({})
    setSubmitted((s) => ({ ...s, filters: {} }))
    setSearchParams(urlQuery ? { q: urlQuery } : {})
  }

  return (
    <div className="p-4 sm:p-6 md:p-8 max-w-5xl mx-auto space-y-6">
      <PageHeader
        eyebrow="Research"
        title="Search"
        description="Find passages in your judgments by meaning, not just matching words. Results are ordered by how well each passage answers the query."
      />

      {/* Search bar */}
      <form onSubmit={handleSearch} role="search" className="space-y-3">
        <div className="flex flex-col sm:flex-row gap-2">
          <div className="flex-1 relative">
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" aria-hidden />
            <input
              type="search"
              data-primary-search
              aria-label="Search legal judgments"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. compensation for illegal detention"
              className="w-full h-11 pl-11 pr-4 bg-card border border-input rounded-xl text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </div>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="secondary"
              className={cn('h-11 flex-1 sm:flex-none', showFilters && 'border-interactive/60 bg-interactive/[0.06]')}
              aria-expanded={showFilters}
              aria-controls="search-filters"
              onClick={() => setShowFilters(!showFilters)}
            >
              <SlidersHorizontal className="w-4 h-4" aria-hidden />
              Filters
              {activeFilters && <span className="w-1.5 h-1.5 rounded-full bg-primary" aria-label="(active)" />}
            </Button>
            <Button type="submit" className="h-11 px-6 flex-1 sm:flex-none" disabled={!query.trim() || search.isFetching}>
              {search.isFetching ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden /> : <Search className="w-4 h-4" aria-hidden />}
              Search
            </Button>
          </div>
        </div>

        {/* Filters panel */}
        <AnimatePresence initial={false}>
          {showFilters && (
            <motion.div
              id="search-filters"
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="overflow-hidden"
            >
              <div className="legal-card p-4 grid grid-cols-2 md:grid-cols-4 gap-4">
                <div>
                  <label htmlFor="sf-court" className="text-xs font-medium text-muted-foreground mb-1.5 block">Court</label>
                  <select
                    id="sf-court"
                    value={filters.court || ''}
                    onChange={(e) => setFilters({ ...filters, court: e.target.value || null })}
                    className={field}
                  >
                    <option value="">All courts</option>
                    {filterOptions?.courts?.map((c: string) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="sf-from" className="text-xs font-medium text-muted-foreground mb-1.5 block">Decided from</label>
                  <input
                    id="sf-from"
                    type="date"
                    value={filters.date_from || ''}
                    onChange={(e) => setFilters({ ...filters, date_from: e.target.value || null })}
                    className={field}
                  />
                </div>
                <div>
                  <label htmlFor="sf-to" className="text-xs font-medium text-muted-foreground mb-1.5 block">Decided to</label>
                  <input
                    id="sf-to"
                    type="date"
                    value={filters.date_to || ''}
                    onChange={(e) => setFilters({ ...filters, date_to: e.target.value || null })}
                    className={field}
                  />
                </div>
                <div>
                  <label htmlFor="sf-top" className="text-xs font-medium text-muted-foreground mb-1.5 block">Results</label>
                  <select id="sf-top" value={topK} onChange={(e) => setTopK(Number(e.target.value))} className={field}>
                    {[5, 10, 20, 30, 50].map((n) => (
                      <option key={n} value={n}>Top {n}</option>
                    ))}
                  </select>
                </div>
                <p className="col-span-full text-xs text-muted-foreground">Filters apply when you press Search.</p>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </form>

      {/* Results */}
      {tooShort && (
        <p role="alert" className="text-sm text-muted-foreground">
          Enter at least {MIN_QUERY_LENGTH} characters to search.
        </p>
      )}

      {!urlQuery && (
        <EmptyState
          className="legal-card"
          icon={<FileSearch className="w-5 h-5" />}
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
            <Skeleton key={i} className="h-40 rounded-xl" />
          ))}
        </div>
      )}

      {data && !tooShort && !search.isError && (
        <section aria-label="Search results" className={cn('space-y-3 transition-opacity', search.isFetching && 'opacity-60')}>
          {data.results.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <p className="text-sm text-muted-foreground" aria-live="polite">
                <span className="font-medium text-foreground">{data.total_results}</span> passage{data.total_results === 1 ? '' : 's'} from{' '}
                <span className="font-medium text-foreground">{caseCount}</span> judgment{caseCount === 1 ? '' : 's'}, most relevant first
              </p>
              <label className="inline-flex items-center gap-2 text-xs text-muted-foreground cursor-pointer select-none">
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

          {data.results.length > 0 ? (
            <ol className="space-y-3">
              {data.results.map((result, i) => (
                <li key={result.chunk_id || i}>
                  <SearchResultCard
                    result={result}
                    rank={i + 1}
                    terms={terms}
                    showScores={showScores}
                  />
                </li>
              ))}
            </ol>
          ) : (
            <EmptyState
              className="legal-card"
              icon={<Scale className="w-5 h-5" />}
              title="No passages matched"
              description={`Nothing in your library matched “${urlQuery}”${activeFilters ? ' with these filters' : ''}. Try other words for the same idea${activeFilters ? ', or clear the filters' : ''}.`}
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  {activeFilters && (
                    <Button variant="secondary" onClick={clearSubmittedFilters}>
                      <X className="w-4 h-4" aria-hidden />
                      Clear filters
                    </Button>
                  )}
                  <Link to={`/chat?${new URLSearchParams({ q: urlQuery })}`}>
                    <Button variant="secondary">
                      <BotMessageSquare className="w-4 h-4" aria-hidden />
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
      transition={{ delay: Math.min(rank, 8) * 0.03 }}
      aria-labelledby={titleId}
      className="legal-card p-4 sm:p-5"
    >
      <header className="flex items-start gap-3">
        <span className="text-xs font-semibold text-muted-foreground bg-muted w-6 h-6 rounded-md flex items-center justify-center flex-shrink-0 mt-0.5 tabular-nums" aria-label={`Rank ${rank}`}>
          {rank}
        </span>
        <div className="min-w-0 flex-1">
          <Link
            id={titleId}
            to={`/cases/${result.case_id}`}
            className="text-[15px] font-semibold text-foreground leading-snug hover:text-interactive-ink transition-colors rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {name}
          </Link>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            {result.court && <span>{courtLabel(result.court)}</span>}
            {result.court && date && <span aria-hidden className="text-border">•</span>}
            {date && (
              <span className="inline-flex items-center gap-1">
                <Calendar className="w-3 h-3" aria-hidden />
                {date}
              </span>
            )}
            {passageIdx !== null && (
              <>
                <span aria-hidden className="text-border">•</span>
                <span className="inline-flex items-center gap-1">
                  <BookOpenText className="w-3 h-3" aria-hidden />
                  Passage {passageIdx + 1}
                  {result.page_number != null && `, page ${result.page_number}`}
                </span>
              </>
            )}
          </p>
        </div>
        {band && (
          <div className="text-right flex-shrink-0" data-relevance={band}>
            <div className={cn('text-sm font-semibold', BAND_CLASS[band])}>{band}</div>
            <div className="text-xs text-muted-foreground">relevance</div>
          </div>
        )}
      </header>

      <blockquote className="mt-3 sm:ml-9 border-l-2 border-border pl-3 text-sm text-foreground/85 leading-relaxed">
        {highlightSegments(shown, terms).map((seg, i) =>
          seg.match ? (
            <mark key={i} className="search-hit">{seg.text}</mark>
          ) : (
            <span key={i}>{seg.text}</span>
          ),
        )}
      </blockquote>

      <footer className="mt-3 sm:ml-9 flex flex-wrap items-center gap-x-1 gap-y-2">
        {snippet.clipped && (
          <Button variant="ghost" size="xs" onClick={() => setExpanded(!expanded)} aria-expanded={expanded}>
            {expanded ? 'Show excerpt' : 'Show full passage'}
          </Button>
        )}
        {sourceHref && (
          <Link to={sourceHref} className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-interactive-ink hover:bg-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <BookOpenText className="w-3.5 h-3.5" aria-hidden />
            Open in judgment
          </Link>
        )}
        <Link
          to={`/chat?case=${encodeURIComponent(result.case_id)}&name=${encodeURIComponent(name)}`}
          className="inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium text-foreground/80 hover:bg-surface hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <BotMessageSquare className="w-3.5 h-3.5" aria-hidden />
          Research this case
        </Link>
        {showScores && (
          <span className="ml-auto font-mono text-[11px] text-muted-foreground tabular-nums" data-testid="raw-scores">
            rerank {result.relevance_score?.toFixed(4) ?? '—'} · cosine {result.similarity_score.toFixed(4)}
          </span>
        )}
      </footer>
    </motion.article>
  )
}
