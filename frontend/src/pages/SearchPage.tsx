import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import { Calendar, Filter, Loader2, Scale, Search } from 'lucide-react'
import { searchApi } from '@/services/api'
import { cn } from '@/utils/cn'
import { ErrorState } from '@/components/ui/ErrorState'
import { EmptyState } from '@/components/ui/EmptyState'
import type { SearchFilters, SearchResult } from '@/types'
import { displayCaseName } from '@/lib/caseMeta'
import { getDefaultResults } from '@/lib/preferences'
import { BAND_CLASS, relevanceBand } from '@/lib/relevance'
import { apiErrorText } from '@/lib/apiErrors'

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

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-bold text-foreground mb-1">Search Legal Cases</h2>
        <p className="text-sm text-muted-foreground">
          Semantic search across landmark Indian legal judgments
        </p>
      </div>

      {/* Search bar */}
      <form onSubmit={handleSearch} className="space-y-3">
        <div className="flex gap-3">
          <div className="flex-1 relative">
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
            <input
              type="text"
              data-primary-search
              aria-label="Search legal judgments"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search legal judgments semantically..."
              className="w-full pl-11 pr-4 py-3 bg-card border border-border rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-primary/50 focus:border-primary"
            />
          </div>
          <button
            type="button"
            onClick={() => setShowFilters(!showFilters)}
            className={cn(
              'flex items-center gap-2 px-4 py-2 rounded-xl border text-sm transition-colors',
              showFilters
                ? 'border-primary bg-primary/10 text-primary'
                : 'border-border text-muted-foreground hover:text-foreground',
            )}
          >
            <Filter className="w-4 h-4" />
            Filters
          </button>
          <button
            type="submit"
            disabled={!query.trim() || search.isFetching}
            className="px-6 py-2 bg-primary text-primary-foreground rounded-xl text-sm font-medium hover:bg-primary/90 disabled:opacity-50 transition-colors flex items-center gap-2"
          >
            {search.isFetching ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Search className="w-4 h-4" />
            )}
            Search
          </button>
        </div>

        {/* Filters panel */}
        <AnimatePresence>
          {showFilters && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="glass rounded-xl p-4 overflow-hidden"
            >
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <div>
                  <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Court</label>
                  <select
                    value={filters.court || ''}
                    onChange={(e) => setFilters({ ...filters, court: e.target.value || null })}
                    className="w-full px-3 py-2 bg-card border border-border rounded-lg text-sm"
                  >
                    <option value="">All Courts</option>
                    {filterOptions?.courts?.map((c: string) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Date From</label>
                  <input
                    type="date"
                    value={filters.date_from || ''}
                    onChange={(e) => setFilters({ ...filters, date_from: e.target.value || null })}
                    className="w-full px-3 py-2 bg-card border border-border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Date To</label>
                  <input
                    type="date"
                    value={filters.date_to || ''}
                    onChange={(e) => setFilters({ ...filters, date_to: e.target.value || null })}
                    className="w-full px-3 py-2 bg-card border border-border rounded-lg text-sm"
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground mb-1.5 block">Results</label>
                  <select
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value))}
                    className="w-full px-3 py-2 bg-card border border-border rounded-lg text-sm"
                  >
                    {[5, 10, 20, 30, 50].map((n) => (
                      <option key={n} value={n}>Top {n}</option>
                    ))}
                  </select>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </form>

      {/* Results */}
      {urlQuery && urlQuery.length < MIN_QUERY_LENGTH && (
        <p role="alert" className="text-sm text-muted-foreground">
          Enter at least {MIN_QUERY_LENGTH} characters to search.
        </p>
      )}
      {search.isError && (
        <ErrorState
          variant="banner"
          description={searchErrorMessage(search.error)}
          onRetry={() => search.refetch()}
        />
      )}

      {search.data && (
        <div className="space-y-4">
          <div className="flex items-center justify-between text-sm text-muted-foreground">
            <span>
              {search.data.total_results} results in {search.data.latency_ms}ms
              {search.data.rewritten_query && (
                <span className="ml-2 text-primary/70">
                  → "{search.data.rewritten_query}"
                </span>
              )}
            </span>
          </div>

          {search.data.results.map((result, i) => (
            <SearchResultCard key={result.chunk_id || i} result={result} rank={i + 1} />
          ))}
        </div>
      )}

      {search.data?.results.length === 0 && (
        <EmptyState
          icon={<Scale className="w-5 h-5" />}
          title="No matching judgments found."
          description={`Nothing matched "${urlQuery}". Try different keywords, a broader search type, or fewer filters.`}
        />
      )}
    </div>
  )
}

function SearchResultCard({ result, rank }: { result: SearchResult; rank: number }) {
  const [expanded, setExpanded] = useState(false)
  // Results arrive ordered by relevance_score; shown as a band (see lib/relevance).
  const band = relevanceBand(result.relevance_score)

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: rank * 0.04 }}
      className="legal-card"
    >
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3 flex-1">
          <span className="text-xs font-bold text-muted-foreground bg-muted w-6 h-6 rounded flex items-center justify-center flex-shrink-0 mt-0.5">
            {rank}
          </span>
          <div className="flex-1">
            <Link
              to={`/cases/${result.case_id}`}
              className="font-semibold text-foreground hover:text-primary transition-colors"
            >
              {displayCaseName(result.case_name)}
            </Link>
            <div className="flex flex-wrap gap-2 mt-1.5">
              {result.court && (
                <span className="text-xs text-muted-foreground">{result.court}</span>
              )}
              {result.judgment_date && (
                <span className="text-xs text-muted-foreground flex items-center gap-1">
                  <Calendar className="w-3 h-3" />
                  {result.judgment_date}
                </span>
              )}
              {result.acts?.slice(0, 2).map((act) => (
                <span key={act} className="citation-badge">{act}</span>
              ))}
            </div>

            <p className={cn(
              'text-sm text-muted-foreground mt-2 leading-relaxed',
              !expanded && 'line-clamp-3',
            )}>
              {result.chunk_content}
            </p>
            {result.chunk_content.length > 200 && (
              <button
                onClick={() => setExpanded(!expanded)}
                className="text-xs text-primary hover:underline mt-1"
              >
                {expanded ? 'Show less' : 'Show more'}
              </button>
            )}
          </div>
        </div>

        {band && (
          <div className="text-right flex-shrink-0" data-relevance={band}>
            <div className={cn('text-sm font-semibold', BAND_CLASS[band])}>{band}</div>
            <div className="text-xs text-muted-foreground">relevance</div>
          </div>
        )}
      </div>
    </motion.div>
  )
}
