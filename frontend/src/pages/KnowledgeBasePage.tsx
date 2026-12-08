import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient, keepPreviousData } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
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
  LayoutGrid,
  MoreHorizontal,
  List,
  X,
  ArrowDown,
  ArrowUp,
  Landmark,
  ArrowUpDown,
} from 'lucide-react'
import { analyticsApi, casesApi, searchApi } from '@/services/api'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { SelectMenu } from '@/components/ui/SelectMenu'
import { TopBarActions } from '@/components/shell/TopBar'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { PageHeader } from '@/components/ui/PageHeader'
import { MetricCard, MetricCardSkeleton } from '@/components/ui/MetricCard'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { cn } from '@/lib/utils'
import { displayCaseName, courtLabel, formatCount, judgeNames, yearOf } from '@/lib/caseMeta'
import { reconcileAfterMutation, removeCaseOptimistically, restoreSnapshot } from '@/lib/caseCache'
import { canDeleteJudgment, DELETE_POLICY } from '@/lib/casePermissions'
import type { LegalCaseSummary } from '@/types'

const PAGE_SIZE = 10

type SortBy = 'recent' | 'name' | 'chunks'
type LibraryView = 'list' | 'grid'
const VIEW_KEY = 'chronolegal-library-view'

/** Grid (default) or list, remembered on this device. */
function useLibraryView(): [LibraryView, (v: LibraryView) => void] {
  const [view, setViewState] = useState<LibraryView>(() => {
    try {
      return localStorage.getItem(VIEW_KEY) === 'list' ? 'list' : 'grid'
    } catch {
      return 'grid'
    }
  })
  const setView = (v: LibraryView) => {
    setViewState(v)
    try {
      localStorage.setItem(VIEW_KEY, v)
    } catch {
      /* storage unavailable: the choice just isn't remembered */
    }
  }
  return [view, setView]
}

const SORT_OPTIONS = [
  { value: 'recent', label: 'Newest first' },
  { value: 'name', label: 'Name A–Z' },
  { value: 'chunks', label: 'Most passages' },
]

const gridClass = (view: LibraryView) =>
  view === 'grid' ? 'grid gap-3 sm:grid-cols-2 xl:grid-cols-3' : 'space-y-2'

export default function KnowledgeBasePage() {
  const qc = useQueryClient()

  const [searchInput, setSearchInput] = useState('')
  const [q, setQ] = useState('')
  const [court, setCourt] = useState('')
  const [sortBy, setSortBy] = useState<SortBy>('recent')
  const [page, setPage] = useState(1)
  const [view, setView] = useLibraryView()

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
  const { data: stats, isError: statsError, refetch: refetchStats } = useQuery({
    queryKey: ['analytics', 'dashboard'],
    queryFn: analyticsApi.dashboard,
    staleTime: 60_000, // corpus totals: refreshed in the background after a minute
  })

  const { data: filters, isError: filtersError, refetch: refetchFilters } = useQuery({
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
  const visible = (cases ?? []).filter((c) => !pendingRef.current.has(c.case_id))
  const years = stats?.case_trends.map((t) => t.year) ?? []
  const yearSpan = years.length ? `${Math.min(...years)}–${Math.max(...years)}` : '—'

  function clearFilters() {
    setSearchInput('')
    setQ('')
    setCourt('')
    setPage(1)
  }

  return (
    <div className="p-4 sm:p-6 md:p-8 max-w-6xl mx-auto space-y-6">
      <TopBarActions>
        <Link
          to="/upload"
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-border bg-card px-3 text-sm font-medium text-foreground shadow-sm transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Upload className="h-4 w-4" aria-hidden="true" />
          <span className="hidden sm:inline">Upload judgment</span>
          <span className="sr-only sm:hidden">Upload judgment</span>
        </Link>
      </TopBarActions>
      <PageHeader
        eyebrow="Knowledge base"
        title="Library"
        description="Every judgment indexed for research. Open one to read it, explore its timeline, or ask questions about it."
      />

      {/* Corpus totals — each card follows its own query, so one being ready
          never sits next to a placeholder for another. */}
      <section aria-label="Library totals" className="space-y-2">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          {stats ? <MetricCard icon={FileText} tint="brass" label="Judgments" value={formatCount(stats.total_cases)} /> : <MetricCardSkeleton />}
          {stats ? <MetricCard icon={Layers} tint="teal" label="Indexed passages" value={formatCount(stats.total_embeddings)} /> : <MetricCardSkeleton />}
          {filters ? <MetricCard icon={Scale} tint="navy" label="Courts" value={filters.courts.length} /> : <MetricCardSkeleton />}
          {stats ? <MetricCard icon={Calendar} tint="slate" label="Years covered" value={yearSpan} /> : <MetricCardSkeleton />}
        </div>
        {statsError && (
          <ErrorState variant="banner" description="Library totals could not be loaded." onRetry={() => refetchStats()} />
        )}
        {filtersError && (
          <ErrorState variant="banner" description="The list of courts could not be loaded." onRetry={() => refetchFilters()} />
        )}
      </section>

      {/* Toolbar: sticks under the top bar while the list scrolls. */}
      <div className="sticky top-14 z-[9] -mx-4 flex flex-col gap-3 border-b border-border/60 bg-background/85 px-4 py-3 backdrop-blur-md supports-[backdrop-filter]:bg-background/70 sm:-mx-6 sm:px-6 md:-mx-8 md:px-8 lg:flex-row lg:items-center">
        <div className="flex-1 relative">
          <Input
            aria-label="Search judgments by case name"
            placeholder="Search by case name…"
            leftIcon={<Search className="w-4 h-4" />}
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
          {casesFetching && !casesLoading && (
            <span
              role="status"
              aria-label="Updating results"
              className="absolute right-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 rounded-full border-2 border-interactive/25 border-t-interactive animate-spin"
            />
          )}
        </div>
        <div className="flex gap-3 items-center">
          <div className="min-w-0 flex-1 sm:w-48 sm:flex-none">
            <SelectMenu
              label="Filter by court"
              icon={<Landmark className="h-4 w-4" />}
              value={court}
              onChange={(v) => {
                setCourt(v)
                setPage(1)
              }}
              options={[{ value: '', label: 'All courts' }, ...(filters?.courts ?? []).map((c) => ({ value: c, label: c }))]}
            />
          </div>
          <div className="min-w-0 flex-1 sm:w-44 sm:flex-none">
            <SelectMenu
              label="Sort judgments"
              icon={<ArrowUpDown className="h-4 w-4" />}
              value={sortBy}
              onChange={(v) => {
                setSortBy(v as SortBy)
                setPage(1)
              }}
              options={SORT_OPTIONS}
            />
          </div>
          <SegmentedControl
            label="Layout"
            value={view}
            onChange={setView}
            segments={[
              { value: 'grid', label: '', icon: <LayoutGrid className="w-4 h-4" />, ariaLabel: 'Grid view', title: 'Grid view' },
              { value: 'list', label: '', icon: <List className="w-4 h-4" />, ariaLabel: 'List view', title: 'List view' },
            ]}
          />
        </div>
      </div>

      {/* Result line — fixed height so nothing below jumps when it fills in. */}
      <div className="flex items-center justify-between gap-3 h-8 -mt-2">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {totalCount != null && !casesError
            ? `${formatCount(totalCount)} judgment${totalCount === 1 ? '' : 's'}${hasActiveFilters ? (totalCount === 1 ? ' matches' : ' match') : ''}`
            : ''}
        </p>
        {hasActiveFilters && (
          <Button variant="ghost" size="sm" className="gap-1.5" onClick={clearFilters}>
            <X className="w-3.5 h-3.5" />
            Clear filters
          </Button>
        )}
      </div>

      {/* List */}
      {casesLoading ? (
        <div className={gridClass(view)} aria-busy="true" aria-label="Loading judgments">
          {Array.from({ length: view === 'grid' ? 6 : 4 }, (_, i) => (
            <Skeleton key={i} className={cn('rounded-xl', view === 'grid' ? 'h-52' : 'h-12')} />
          ))}
        </div>
      ) : casesError ? (
        <ErrorState
          title="The library could not be loaded"
          description="Check your connection and try again. Nothing in your library was changed."
          onRetry={() => refetchCases()}
          className="legal-card"
        />
      ) : visible.length === 0 ? (
        hasActiveFilters ? (
          <EmptyState
            className="legal-card"
            icon={<Search className="w-5 h-5" />}
            title="No judgments match these filters"
            description={
              q
                ? `No case name contains “${q}”${court ? ` in ${court}` : ''}.`
                : 'No judgments from this court yet.'
            }
            action={
              <Button variant="secondary" onClick={clearFilters}>
                Clear filters
              </Button>
            }
          />
        ) : (
          <EmptyState
            className="legal-card"
            icon={<Library className="w-5 h-5" />}
            title="Your library is empty"
            description="Upload a judgment and ChronoLegal will index it for search, chat and timelines."
            action={
              <Link to="/upload">
                <Button className="gap-2">
                  <Upload className="w-4 h-4" />
                  Upload judgment
                </Button>
              </Link>
            }
          />
        )
      ) : (
        <>
          {view === 'grid' ? (
            <ul className={gridClass(view)} aria-label="Judgments">
              {visible.map((c, i) => (
                <li key={c.case_id} className="min-w-0">
                  <JudgmentCard caseData={c} layout={view} index={i} onDelete={() => setDeleteCase(c)} />
                </li>
              ))}
            </ul>
          ) : (
            <JudgmentTable
              cases={visible}
              sortBy={sortBy}
              onSort={(s) => {
                setSortBy(s)
                setPage(1)
              }}
              onDelete={setDeleteCase}
            />
          )}

          {/* Pagination */}
          {totalPages > 1 && (
            <nav aria-label="Pagination" className="flex items-center justify-between pt-2">
              <p className="text-xs text-muted-foreground">
                Page {page} of {totalPages}
              </p>
              <div className="flex gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label="Previous page"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  <ChevronLeft className="w-4 h-4" />
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label="Next page"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                >
                  <ChevronRight className="w-4 h-4" />
                </Button>
              </div>
            </nav>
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
  layout = 'grid',
  index = 0,
}: {
  caseData: LegalCaseSummary
  onDelete: () => void
  layout?: LibraryView
  /** Position in the list, for the staggered entrance. */
  index?: number
}) {
  const name = displayCaseName(caseData.case_name)
  const judges = judgeNames(caseData.judges)
  const grid = layout === 'grid'
  const added = new Date(caseData.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })
  return (
    <motion.article
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.18, delay: Math.min(index, 8) * 0.03 }}
      aria-label={name}
      className={cn('legal-card card-lift p-4 sm:p-5 h-full', grid && 'flex flex-col')}
    >
      <div className={cn('flex gap-4', grid ? 'flex-col flex-1' : 'flex-col md:flex-row md:items-start')}>
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
            <Scale className="h-3.5 w-3.5" aria-hidden />
            <span>{courtLabel(caseData.court) ?? 'Court not recorded'}</span>
            <span aria-hidden className="text-border">·</span>
            <span className="tabular-nums">{yearOf(caseData.judgment_date) ?? 'Year not recorded'}</span>
            <StatusDot embedded={caseData.is_embedded} className="ml-auto" />
          </p>
          <Link
            to={`/cases/${caseData.case_id}`}
            className="mt-2 block font-serif text-[17px] font-semibold text-foreground leading-snug hover:text-interactive-ink transition-colors line-clamp-2 break-words rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {name}
          </Link>
          <div className={cn('mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground', grid && 'flex-col items-start')}>
            {judges.length > 0 && (
              <span className="flex items-center gap-1 min-w-0 max-w-full">
                <Gavel className="w-3 h-3 shrink-0" aria-hidden />
                <span className="truncate">
                  {judges.slice(0, 2).join(', ')}
                  {judges.length > 2 ? ` +${judges.length - 2}` : ''}
                </span>
              </span>
            )}
            <span className="flex items-center gap-1 tabular-nums">
              <Layers className="w-3 h-3" aria-hidden /> {formatCount(caseData.chunk_count)} passages
            </span>
            {!grid && caseData.source_file && (
              <span className="flex items-center gap-1 min-w-0 max-w-full">
                <FileText className="w-3 h-3 shrink-0" aria-hidden />
                <span className="truncate">{caseData.source_file}</span>
              </span>
            )}
            <span className="flex items-center gap-1">
              <Calendar className="w-3 h-3" aria-hidden /> Added {added}
            </span>
          </div>
        </div>

        {/* Research (primary) and Open; the rest, Delete included, in the overflow menu. */}
        <div className={cn('flex items-center gap-1.5 flex-shrink-0', grid && 'mt-auto pt-3 border-t border-border')}>
          <ResearchLink caseData={caseData} />
          <Link to={`/cases/${caseData.case_id}`} tabIndex={-1}>
            <Button variant="ghost" size="sm">Open</Button>
          </Link>
          <JudgmentMenu caseData={caseData} onDelete={onDelete} className={cn(grid && 'ml-auto')} />
        </div>
      </div>
    </motion.article>
  )
}

function StatusDot({ embedded, className }: { embedded: boolean; className?: string }) {
  // Status: a dot + text, never a coloured badge.
  return (
    <span className={cn('inline-flex items-center gap-1.5 text-xs text-muted-foreground', className)}>
      <span className={cn('h-2 w-2 rounded-full', embedded ? 'bg-verify-supported' : 'bg-verify-partial animate-pulse')} aria-hidden />
      {embedded ? 'Indexed' : 'Processing'}
    </span>
  )
}

function ResearchLink({ caseData, compact }: { caseData: LegalCaseSummary; compact?: boolean }) {
  const name = displayCaseName(caseData.case_name)
  return (
    <Link to={`/chat?case=${caseData.case_id}&name=${encodeURIComponent(name)}`} tabIndex={-1}>
      <Button size="sm" className="gap-1.5" aria-label={compact ? `Research ${name}` : undefined}>
        <BotMessageSquare className="w-3.5 h-3.5" aria-hidden />
        {!compact && 'Research'}
      </Button>
    </Link>
  )
}

/** Compare, indexed passages and Delete (with its own confirmation) for one judgment. */
function JudgmentMenu({ caseData, onDelete, className }: { caseData: LegalCaseSummary; onDelete: () => void; className?: string }) {
  const name = displayCaseName(caseData.case_name)
  const canDelete = canDeleteJudgment(caseData)
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <Button variant="ghost" size="icon-sm" className={cn('text-muted-foreground', className)} aria-label={`More actions for ${name}`} title="More actions">
          <MoreHorizontal className="w-4 h-4" aria-hidden />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={6} className="z-dropdown min-w-[14rem] rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-lg animate-fade-in">
          {caseData.is_embedded ? (
            <DropdownMenu.Item asChild className={MENU_ITEM}>
              <Link to={`/compare?a=${caseData.case_id}`} aria-label={`Compare ${name}`}>
                <GitCompareArrows className="w-4 h-4 text-muted-foreground" aria-hidden /> Compare with…
              </Link>
            </DropdownMenu.Item>
          ) : (
            <DropdownMenu.Item disabled className={MENU_ITEM} aria-label={`Compare ${name}`}>
              <GitCompareArrows className="w-4 h-4" aria-hidden /> Compare with…
            </DropdownMenu.Item>
          )}
          <DropdownMenu.Item asChild className={MENU_ITEM}>
            <Link to={`/knowledge-base/${caseData.case_id}/chunks`} aria-label={`Indexed passages of ${name}`}>
              <Layers className="w-4 h-4 text-muted-foreground" aria-hidden /> Indexed passages
            </Link>
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          {/* Same rule as the backend's DELETE authorisation (uploader or
              admin), via the server's per-user can_delete flag. Where it
              isn't allowed the item stays visible, disabled, and says why. */}
          {canDelete ? (
            <DropdownMenu.Item
              onSelect={onDelete}
              aria-label={`Delete judgment "${name}"`}
              className={cn(MENU_ITEM, 'text-destructive data-[highlighted]:bg-destructive/10')}
            >
              <Trash2 className="w-4 h-4" aria-hidden /> Delete…
            </DropdownMenu.Item>
          ) : (
            <DropdownMenu.Item
              disabled
              aria-label={`Delete judgment "${name}" (not allowed)`}
              aria-describedby={`delete-policy-${caseData.case_id}`}
              className={cn(MENU_ITEM, 'flex-col items-start gap-0.5')}
            >
              <span className="flex items-center gap-2.5"><Trash2 className="w-4 h-4" aria-hidden /> Delete</span>
              <span id={`delete-policy-${caseData.case_id}`} className="pl-[26px] text-[11px] leading-snug text-muted-foreground">{DELETE_POLICY}</span>
            </DropdownMenu.Item>
          )}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}

/** Sortable on what the server can sort by: name, passages, date added. */
const COLUMNS: { key: SortBy; label: string; dir: 'ascending' | 'descending' }[] = [
  { key: 'name', label: 'Judgment', dir: 'ascending' },
  { key: 'chunks', label: 'Passages', dir: 'descending' },
  { key: 'recent', label: 'Added', dir: 'descending' },
]

function SortHeader({ col, sortBy, onSort, className }: { col: (typeof COLUMNS)[number]; sortBy: SortBy; onSort: (s: SortBy) => void; className?: string }) {
  const active = sortBy === col.key
  const Icon = !active ? ArrowUpDown : col.dir === 'ascending' ? ArrowUp : ArrowDown
  return (
    <th scope="col" aria-sort={active ? col.dir : 'none'} className={cn('px-3 py-2.5 font-medium', className)}>
      <button
        type="button"
        onClick={() => onSort(col.key)}
        className={cn('inline-flex items-center gap-1 rounded-sm hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring', active && 'text-foreground')}
      >
        {col.label}
        <Icon className="h-3.5 w-3.5" aria-hidden />
        <span className="sr-only">{active ? `, sorted ${col.dir}` : ', sort'}</span>
      </button>
    </th>
  )
}

/** List view: a compact table. */
function JudgmentTable({
  cases,
  sortBy,
  onSort,
  onDelete,
}: {
  cases: LegalCaseSummary[]
  sortBy: SortBy
  onSort: (s: SortBy) => void
  onDelete: (c: LegalCaseSummary) => void
}) {
  const [nameCol, passagesCol, addedCol] = COLUMNS
  return (
    <div className="legal-card overflow-x-auto p-0">
      <table className="w-full min-w-[44rem] text-sm">
        <caption className="sr-only">Judgments</caption>
        <thead className="border-b border-border text-left text-xs text-muted-foreground">
          <tr>
            <SortHeader col={nameCol} sortBy={sortBy} onSort={onSort} className="pl-4" />
            <th scope="col" className="px-3 py-2.5 font-medium">Court</th>
            <th scope="col" className="px-3 py-2.5 font-medium">Year</th>
            <SortHeader col={passagesCol} sortBy={sortBy} onSort={onSort} className="text-right" />
            <SortHeader col={addedCol} sortBy={sortBy} onSort={onSort} />
            <th scope="col" className="px-3 py-2.5 font-medium">Status</th>
            <th scope="col" className="px-3 py-2.5 pr-4 text-right font-medium"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {cases.map((c) => {
            const name = displayCaseName(c.case_name)
            return (
              <tr key={c.case_id} className="transition-colors hover:bg-accent/50">
                <th scope="row" className="max-w-[22rem] px-3 py-2.5 pl-4 text-left font-medium">
                  <Link to={`/cases/${c.case_id}`} className="line-clamp-1 rounded-sm text-foreground hover:text-interactive-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    {name}
                  </Link>
                </th>
                <td className="px-3 py-2.5 text-muted-foreground">{courtLabel(c.court) ?? '—'}</td>
                <td className="px-3 py-2.5 tabular-nums text-muted-foreground">{yearOf(c.judgment_date) ?? '—'}</td>
                <td className="px-3 py-2.5 text-right tabular-nums text-muted-foreground">{formatCount(c.chunk_count)}</td>
                <td className="whitespace-nowrap px-3 py-2.5 text-muted-foreground">
                  {new Date(c.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
                </td>
                <td className="px-3 py-2.5"><StatusDot embedded={c.is_embedded} /></td>
                <td className="px-3 py-1.5 pr-4">
                  <div className="flex items-center justify-end gap-1">
                    <ResearchLink caseData={c} compact />
                    <JudgmentMenu caseData={c} onDelete={() => onDelete(c)} />
                  </div>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

const MENU_ITEM =
  'flex cursor-pointer select-none items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-foreground outline-none transition-colors data-[highlighted]:bg-accent data-[disabled]:cursor-not-allowed data-[disabled]:text-muted-foreground'
