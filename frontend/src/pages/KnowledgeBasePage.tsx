import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import toast from 'react-hot-toast'
import {
  BotMessageSquare,
  Calendar,
  ChevronLeft,
  ChevronRight,
  FileText,
  Gavel,
  Layers,
  Library,
  Scale,
  Search,
  Trash2,
  Upload,
  GitCompareArrows,
} from 'lucide-react'
import { analyticsApi, casesApi, searchApi } from '@/services/api'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { PageHeader } from '@/components/ui/PageHeader'
import { MetricCard, MetricCardSkeleton } from '@/components/ui/MetricCard'
import { displayCaseName, courtLabel, formatCount, yearOf } from '@/lib/caseMeta'
import { reconcileAfterMutation, removeCaseOptimistically, restoreSnapshot } from '@/lib/caseCache'
import { canDeleteJudgment, DELETE_POLICY } from '@/lib/casePermissions'
import type { LegalCaseSummary } from '@/types'

const PAGE_SIZE = 10

type SortBy = 'recent' | 'name' | 'chunks'

export default function KnowledgeBasePage() {
  const qc = useQueryClient()

  const [searchInput, setSearchInput] = useState('')
  const [q, setQ] = useState('')
  const [court, setCourt] = useState('')
  const [sortBy, setSortBy] = useState<SortBy>('recent')
  const [page, setPage] = useState(1)

  // Debounce the search box so every keystroke doesn't fire a request.
  useEffect(() => {
    const t = setTimeout(() => {
      setQ(searchInput.trim())
      setPage(1)
    }, 350)
    return () => clearTimeout(t)
  }, [searchInput])

  const listParams = {
    page,
    page_size: PAGE_SIZE,
    q: q || undefined,
    court: court || undefined,
    sort_by: sortBy,
  }

  const {
    data: cases,
    isLoading: casesLoading,
    isFetching: casesFetching,
    isError: casesError,
    refetch: refetchCases,
  } = useQuery({
    queryKey: ['knowledge-base', listParams],
    queryFn: () => casesApi.list(listParams),
    staleTime: 30_000, // cached list shows at once; refreshed in the background when older
    // Keep showing the current results while a new search/filter/page
    // request is in flight (DB round trips here can take several real
    // seconds) instead of clearing to a full skeleton grid on every
    // keystroke — isFetching below drives a small inline indicator instead.
    placeholderData: keepPreviousData,
  })

  const { data: totalCount } = useQuery({
    queryKey: ['knowledge-base-count', { q: listParams.q, court: listParams.court }],
    queryFn: () => casesApi.count({ q: listParams.q, court: listParams.court }),
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  })

  // Real aggregate counts across the WHOLE knowledge base (not just the
  // current filtered/paginated page) — the existing analytics endpoint
  // already computes these from the database/Chroma, not fabricated here.
  const { data: stats } = useQuery({
    queryKey: ['analytics', 'dashboard'],
    queryFn: analyticsApi.dashboard,
    staleTime: 60_000, // corpus totals: refreshed in the background after a minute
  })

  const { data: filters } = useQuery({
    queryKey: ['search-filters'],
    queryFn: searchApi.filters,
    staleTime: 5 * 60_000,
  })

  const [deleteCase, setDeleteCase] = useState<LegalCaseSummary | null>(null)
  // Deletes the server hasn't confirmed yet. A list refetched meanwhile could
  // still contain them (the server commits last), so they stay hidden.
  const pendingRef = useRef(new Set<string>())

  async function confirmDelete() {
    const target = deleteCase
    if (!target || pendingRef.current.has(target.case_id)) return
    pendingRef.current.add(target.case_id)
    // Optimistic: the judgment disappears and every count drops by exactly
    // what it contributed, before the server has finished.
    const snapshot = await removeCaseOptimistically(qc, target)
    setDeleteCase(null)
    // Deleting the last judgment on a later page would otherwise leave an
    // empty page that reads as "no judgments at all".
    if (page > 1 && cases?.length === 1) setPage((p) => p - 1)
    // Compact, non-blocking: the card is already gone; this reports the
    // server's answer when it arrives.
    const toastId = toast.loading('Deleting…')
    try {
      await casesApi.delete(target.case_id)
      pendingRef.current.delete(target.case_id)
      toast.success('Judgment deleted.', { id: toastId })
      // Back-fill the visible page; everything else refreshes when next shown.
      if (pendingRef.current.size === 0) reconcileAfterMutation(qc, [['knowledge-base'], ['knowledge-base-count']])
    } catch (err: unknown) {
      pendingRef.current.delete(target.case_id)
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 404) {
        // Already gone on the server: keep it removed and resync.
        toast.success('This judgment had already been deleted.', { id: toastId })
        reconcileAfterMutation(qc, [['knowledge-base'], ['knowledge-base-count']])
        return
      }
      // Nothing was deleted on the server: put it back exactly as it was.
      restoreSnapshot(qc, snapshot)
      if (pendingRef.current.size > 0) reconcileAfterMutation(qc, [['knowledge-base'], ['knowledge-base-count']])
      toast.error(
        status === 403
          ? 'You don’t have permission to delete this judgment.'
          : 'Unable to delete this judgment. Your knowledge base was not changed.',
        { id: toastId },
      )
    }
  }

  const totalPages = totalCount ? Math.max(1, Math.ceil(totalCount / PAGE_SIZE)) : 1
  const hasActiveFilters = !!q || !!court

  return (
    <div className="p-6 md:p-8 max-w-6xl mx-auto space-y-6">
      <PageHeader
        eyebrow="Legal Research Workspace"
        title="Knowledge Base"
        description="Manage the judgments indexed in your legal research knowledge base."
      />

      {/* Stats — each card tracks its own query's loading state
          independently (stats and courts come from separate endpoints with
          different latency), so one being ready never shows next to a
          placeholder dash for another. */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {stats ? (
          <MetricCard icon={FileText} label="Total Judgments" value={stats.total_cases} />
        ) : (
          <MetricCardSkeleton />
        )}
        {stats ? (
          <MetricCard icon={Layers} label="Indexed Chunks" value={stats.total_embeddings} />
        ) : (
          <MetricCardSkeleton />
        )}
        {filters ? (
          <MetricCard icon={Scale} label="Courts" value={filters.courts.length} />
        ) : (
          <MetricCardSkeleton />
        )}
        {stats ? (
          <MetricCard icon={Library} label="Ready / Indexed" value={stats.total_cases} />
        ) : (
          <MetricCardSkeleton />
        )}
      </div>

      {/* Controls */}
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="flex-1 relative">
          <Input
            placeholder="Search judgments by case name..."
            leftIcon={<Search className="w-4 h-4" />}
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
          {casesFetching && !casesLoading && (
            <span className="absolute right-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
          )}
        </div>
        <div className="w-full sm:w-48">
          <Select
            value={court}
            onChange={(e) => {
              setCourt(e.target.value)
              setPage(1)
            }}
          >
            <option value="">All Courts</option>
            {filters?.courts.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-full sm:w-48">
          <Select
            value={sortBy}
            onChange={(e) => {
              setSortBy(e.target.value as SortBy)
              setPage(1)
            }}
          >
            <option value="recent">Recently Added</option>
            <option value="name">Case Name</option>
            <option value="chunks">Chunk Count</option>
          </Select>
        </div>
      </div>

      {/* List */}
      {casesLoading ? (
        <div className="space-y-3">
          {Array(4).fill(0).map((_, i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
        </div>
      ) : casesError ? (
        <ErrorState
          description="Unable to load the knowledge base."
          onRetry={() => refetchCases()}
        />
      ) : !cases || cases.length === 0 ? (
        hasActiveFilters ? (
          <EmptyState
            icon={<Search className="w-5 h-5" />}
            title="No judgments match these filters."
            description="Try a different search term or clear the filters."
          />
        ) : (
          <EmptyState
            icon={<Library className="w-5 h-5" />}
            title="No judgments in your knowledge base yet."
            description="Upload a judgment to start researching."
            action={
              <Link to="/upload">
                <Button className="gap-2">
                  <Upload className="w-4 h-4" />
                  Upload Judgment
                </Button>
              </Link>
            }
          />
        )
      ) : (
        <>
          <div className="space-y-3">
            {cases.filter((c) => !pendingRef.current.has(c.case_id)).map((c) => (
              <JudgmentCard
                key={c.case_id}
                caseData={c}
                onDelete={() => setDeleteCase(c)}
              />
            ))}
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex items-center justify-between pt-2">
              <p className="text-xs text-muted-foreground">
                Page {page} of {totalPages} · {totalCount} judgment{totalCount === 1 ? '' : 's'}
              </p>
              <div className="flex gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="w-4 h-4" />
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  <ChevronRight className="w-4 h-4" />
                </Button>
              </div>
            </div>
          )}
        </>
      )}

      {/* Delete confirmation */}
      <Modal
        open={!!deleteCase}
        onClose={() => setDeleteCase(null)}
        title="Delete judgment?"
        description="This will remove the judgment and its indexed passages from your knowledge base. This action cannot be undone."
        size="sm"
      >
        {deleteCase && (
          <div className="space-y-4">
            <div className="rounded-lg border border-border bg-muted/30 p-3 text-sm space-y-1">
              <p className="font-medium text-foreground">{displayCaseName(deleteCase.case_name)}</p>
              {deleteCase.source_file && (
                <p className="text-xs text-muted-foreground">{deleteCase.source_file}</p>
              )}
              <p className="text-xs text-muted-foreground">
                {deleteCase.chunk_count} indexed chunk{deleteCase.chunk_count === 1 ? '' : 's'}
              </p>
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" size="sm" onClick={() => setDeleteCase(null)}>
                Cancel
              </Button>
              <Button variant="destructive" size="sm" onClick={confirmDelete}>
                Delete Judgment
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}

export function JudgmentCard({
  caseData,
  onDelete,
}: {
  caseData: LegalCaseSummary
  onDelete: () => void
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      className="legal-card p-4"
    >
      <div className="flex flex-col lg:flex-row lg:items-center gap-4">
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <Link
              to={`/cases/${caseData.case_id}`}
              className="font-serif text-[15px] font-semibold text-foreground leading-snug hover:text-primary transition-colors line-clamp-2 break-words"
            >
              {displayCaseName(caseData.case_name)}
            </Link>
            <Badge variant={caseData.is_embedded ? 'gold' : 'secondary'} className="shrink-0 mt-0.5">
              {caseData.is_embedded ? 'Indexed' : 'Processing'}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {courtLabel(caseData.court) ?? 'Court not recorded'}
            <span className="mx-1.5 text-border">•</span>
            {yearOf(caseData.judgment_date) ?? 'Year not recorded'}
          </p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mt-2 text-xs text-muted-foreground">
            <span className="flex items-center gap-1">
              <Layers className="w-3 h-3" /> {formatCount(caseData.chunk_count)} chunks
            </span>
            {caseData.judges && caseData.judges.length > 0 && (
              <span className="flex items-center gap-1 min-w-0">
                <Gavel className="w-3 h-3 shrink-0" />
                <span className="truncate">
                  {caseData.judges.slice(0, 2).join(', ')}
                  {caseData.judges.length > 2 ? ` +${caseData.judges.length - 2}` : ''}
                </span>
              </span>
            )}
            {caseData.source_file && (
              <span className="flex items-center gap-1 min-w-0 max-w-full">
                <FileText className="w-3 h-3 shrink-0" />
                <span className="truncate">{caseData.source_file}</span>
              </span>
            )}
            <span className="flex items-center gap-1">
              <Calendar className="w-3 h-3" /> Added {new Date(caseData.created_at).toLocaleDateString('en-IN')}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-shrink-0 flex-wrap">
          <Link to={`/cases/${caseData.case_id}`}>
            <Button variant="secondary" size="sm">View Case</Button>
          </Link>
          <Link to={`/chat?case=${caseData.case_id}&name=${encodeURIComponent(displayCaseName(caseData.case_name))}`}>
            <Button variant="secondary" size="sm" className="gap-1.5">
              <BotMessageSquare className="w-3.5 h-3.5" />
              Research
            </Button>
          </Link>
          <Link to={`/compare?a=${caseData.case_id}`}>
            <Button variant="ghost" size="sm" className="gap-1.5" disabled={!caseData.is_embedded}>
              <GitCompareArrows className="w-3.5 h-3.5" />
              Compare
            </Button>
          </Link>
          <Link to={`/knowledge-base/${caseData.case_id}/chunks`}>
            <Button variant="ghost" size="sm">Chunks</Button>
          </Link>
          {/* Same rule as the backend's DELETE authorisation (uploader or
              admin), via the server's per-user can_delete flag. Every card
              shows the action; where it isn't allowed it is disabled and
              says why, instead of silently missing. */}
          {canDeleteJudgment(caseData) ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={onDelete}
              aria-label={`Delete judgment "${displayCaseName(caseData.case_name)}"`}
              title="Delete this judgment"
              className="gap-1.5 text-muted-foreground hover:text-destructive hover:bg-destructive/10"
            >
              <Trash2 className="w-3.5 h-3.5" />
              Delete
            </Button>
          ) : (
            // The wrapper carries the tooltip: a disabled button gets no hover events.
            <span title={DELETE_POLICY} className="inline-flex">
              <Button
                variant="ghost"
                size="sm"
                disabled
                aria-label={`Delete judgment "${displayCaseName(caseData.case_name)}" (not allowed)`}
                aria-describedby={`delete-policy-${caseData.case_id}`}
                className="gap-1.5 text-muted-foreground"
              >
                <Trash2 className="w-3.5 h-3.5" />
                Delete
              </Button>
              <span id={`delete-policy-${caseData.case_id}`} className="sr-only">{DELETE_POLICY}</span>
            </span>
          )}
        </div>
      </div>
    </motion.div>
  )
}
