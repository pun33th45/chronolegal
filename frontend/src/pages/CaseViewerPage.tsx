import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigationType, useParams, useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import ReactMarkdown from 'react-markdown'
import { SAFE_MARKDOWN } from '@/lib/markdown'
import {
  AlertTriangle,
  ArrowRight,
  BotMessageSquare,
  Calendar,
  ChevronDown,
  Clock,
  FileText,
  Gavel,
  GitBranch,
  GitCompareArrows,
  List,
  Loader2,
  Quote,
  ScanSearch,
  Scale,
  Tag,
  X,
} from 'lucide-react'
import { casesApi, summaryApi, nerApi, temporalApi, timelineApi } from '@/services/api'
import { Skeleton } from '@/components/ui/Skeleton'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { cn } from '@/utils/cn'
import type { CasePassage, LegalCase, LegalCaseSummary, LegalEntities, SummaryType } from '@/types'
import { displayCaseName, judgeNames } from '@/lib/caseMeta'
import { chatHref } from '@/lib/chatScope'
import { EventsPanel } from '@/features/temporal/EventsPanel'

const SUMMARY_TYPES: { value: SummaryType; label: string }[] = [
  { value: 'concise', label: 'Concise' },
  { value: 'detailed', label: 'Detailed' },
  { value: 'bullet', label: 'Bullet Points' },
]

type ViewerTab = 'judgment' | 'entities' | 'timeline' | 'events' | 'summary'
const VIEWER_TABS: ViewerTab[] = ['judgment', 'entities', 'timeline', 'events', 'summary']

/** The API's own message (e.g. the AI model's rate limit: "wait about a
 * minute and try again"), else a fallback. */
function apiErrorMessage(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  return typeof detail === 'string' && detail.trim() ? detail : fallback
}

const ENTITY_LABELS: Partial<Record<keyof LegalEntities, string>> = {
  judges: 'Judges',
  courts: 'Courts',
  acts: 'Acts',
  sections: 'Sections',
  organizations: 'Organizations',
  dates: 'Dates',
  locations: 'Locations',
  parties: 'Parties',
}

// Indian Kanoon's raw export prefixes judgments with a citation-count line
// like "[Cites 98, Cited by 467]" — real, useful metadata, but it isn't part
// of the judgment text itself, so it's parsed out of the body and shown as a
// small metadata item instead. If the pattern isn't present, nothing is
// shown or inferred.
function extractCitationCounts(text: string): { cites: string; citedBy: string } | null {
  const m = text.slice(0, 300).match(/\[?\s*Cites\s+(\d+)\s*,?\s*Cited by\s+(\d+)\s*\]?/i)
  if (!m) return null
  return { cites: m[1], citedBy: m[2] }
}

function stripCitationHeader(text: string): string {
  return text.replace(/^\s*\[?\s*Cites\s+\d+\s*,?\s*Cited by\s+\d+\s*\]?\s*/i, '')
}

// The stored text is extracted straight from PDFs/HTML with the source's
// own line wrapping intact (a hard \r\n roughly every 60-80 characters, not
// at paragraph boundaries). Rendering that verbatim with white-space:pre
// produces a wall of oddly short lines instead of real paragraphs, so
// paragraphs are identified by blank-line gaps and the wrapping within each
// one is collapsed to let the browser reflow it naturally — the words
// themselves are never changed.
function splitIntoParagraphs(text: string): string[] {
  return text
    .split(/\r?\n\s*\r?\n/)
    .map((p) => p.replace(/\r?\n/g, ' ').replace(/\s+/g, ' ').trim())
    .filter(Boolean)
}

function formatDate(value: string | null | undefined): string | null {
  if (!value) return null
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
}

export default function CaseViewerPage() {
  // One instance per case: the route is reused across /cases/:caseId, and with a cached
  // summary as placeholder the page never unmounts, so tab, event selection, filters and
  // entity results would otherwise carry over to the next case.
  const { caseId } = useParams<{ caseId: string }>()
  return <CaseViewer key={caseId} />
}

function CaseViewer() {
  const { caseId } = useParams<{ caseId: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  // ?passage=<chunk index> — set by a citation's "View Source" link.
  const passageParam = searchParams.get('passage')
  const passageIndex = passageParam !== null && /^\d+$/.test(passageParam) ? Number(passageParam) : null
  // ?tab=events — set by links from a chat answer's temporal analysis.
  const tabParam = searchParams.get('tab') as ViewerTab | null
  const [railOpen, setRailOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<ViewerTab>(
    tabParam && VIEWER_TABS.includes(tabParam) && passageIndex === null ? tabParam : 'judgment',
  )
  // A link to this same page (command palette: ?tab=events&event=…) does not remount it, so
  // follow ?tab on every push or back/forward. The page's own replace() updates are ignored.
  const location = useLocation()
  const navigationType = useNavigationType()
  useEffect(() => {
    if (navigationType !== 'REPLACE' && tabParam && VIEWER_TABS.includes(tabParam) && passageIndex === null) setActiveTab(tabParam)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-run per navigation only
  }, [location.key])
  const [summaryType, setSummaryType] = useState<SummaryType>('concise')

  const qc = useQueryClient()
  const { data: caseData, isLoading, isError, refetch, isPlaceholderData } = useQuery({
    queryKey: ['case', caseId],
    queryFn: () => casesApi.get(caseId!),
    enabled: !!caseId,
    // Opened from a list: show its header straight away from the cached
    // summary while the full text (the slow part) loads.
    placeholderData: () => cachedSummary(qc, caseId),
  })

  const summaryMutation = useMutation({
    mutationFn: () => summaryApi.generate(caseId!, summaryType),
  })

  const nerMutation = useMutation({
    mutationFn: () => nerApi.extract(caseId),
  })

  const { data: timelineResult, isError: timelineFailed, error: timelineError, refetch: refetchTimeline, isFetching: timelineFetching } = useQuery({
    queryKey: ['timeline', caseId],
    queryFn: () => timelineApi.get(caseId!),
    enabled: activeTab === 'timeline' && !!caseId,
    // Each attempt is a dozen LLM calls; retrying a rate limit at once only
    // repeats it. The tab shows the error with a Try Again button instead.
    retry: false,
  })
  const timeline = timelineResult?.events
  // Set when some sections of the judgment could not be analysed (e.g. the
  // AI model's rate limit): the events shown are real but the list is partial.
  const timelinePartial = timelineResult?.incomplete ?? null

  // Event count for the tab label, only once the Events tab has loaded the
  // graph (fetching it here would trigger an extraction for uncached cases).
  const { data: cachedGraph } = useQuery({
    queryKey: ['temporal-graph', caseId],
    queryFn: () => temporalApi.graph(caseId!),
    enabled: false,
  })
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([])

  const { data: similar } = useQuery({
    queryKey: ['similar', caseId],
    queryFn: () => casesApi.getSimilar(caseId!, 5),
    enabled: !!caseId,
  })

  const { data: passage, isLoading: passageLoading, isError: passageError } = useQuery({
    queryKey: ['case-passage', caseId, passageIndex],
    queryFn: () => casesApi.getPassage(caseId!, passageIndex!),
    enabled: !!caseId && passageIndex !== null,
    retry: false,
  })

  const citationCounts = useMemo(
    () => (caseData?.full_text ? extractCitationCounts(caseData.full_text) : null),
    [caseData?.full_text],
  )
  const paragraphs = useMemo(() => {
    if (!caseData?.full_text) return []
    const body = citationCounts ? stripCitationHeader(caseData.full_text) : caseData.full_text
    return splitIntoParagraphs(body)
  }, [caseData?.full_text, citationCounts])

  // The paragraph of the full judgment that contains the referenced passage.
  const highlightedParagraph = useMemo(
    () => (passage ? findPassageParagraph(paragraphs, passage.content) : -1),
    [paragraphs, passage],
  )
  const highlightRef = useRef<HTMLParagraphElement | null>(null)
  useEffect(() => {
    if (highlightedParagraph >= 0 && activeTab === 'judgment') {
      highlightRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }, [highlightedParagraph, activeTab])

  function clearPassage() {
    const next = new URLSearchParams(searchParams)
    next.delete('passage')
    setSearchParams(next, { replace: true })
  }

  if (isLoading) {
    return (
      <div className="p-6 space-y-4">
        <Skeleton className="h-8 w-2/3 rounded-lg" />
        <Skeleton className="h-4 w-1/3 rounded" />
        <div className="grid grid-cols-3 gap-4 mt-6">
          {Array(3).fill(0).map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}
        </div>
        <Skeleton className="h-96 rounded-xl" />
      </div>
    )
  }

  if (isError) {
    return (
      <ErrorState
        description="Unable to retrieve this case from the knowledge base."
        onRetry={() => refetch()}
      />
    )
  }

  if (!caseData) {
    return (
      <EmptyState
        title="Case not found"
        description="This case may have been removed, or the link may be incorrect."
      />
    )
  }

  const formattedDate = formatDate(caseData.judgment_date)

  const judges = judgeNames(caseData.judges)
  // One string ("3-judge bench (A, B +1)") so each name appears on its own only in the rail.
  const bench = judges.length
    ? `${judges.length}-judge bench (${judges.slice(0, 2).join(', ')}${judges.length > 2 ? ` +${judges.length - 2}` : ''})`
    : null

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 pb-6 sm:px-6 lg:flex-row">
      {/* Main content */}
      <div className="min-w-0 flex-1 space-y-4">
        {/* Case header: name, court · date, bench, actions, then the tabs. Sticky
            from md up; on phones it would cover most of the screen. */}
        <div className="-mx-4 md:sticky md:top-14 md:z-[9] border-b border-border/70 bg-background/90 px-4 pt-4 backdrop-blur-md sm:-mx-6 sm:px-6 lg:mr-0 lg:pr-0">
          <motion.header
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18 }}
            className="flex flex-col gap-3 pb-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4"
          >
            <div className="min-w-0 flex-1">
              <p className="eyebrow mb-1">Judgment</p>
              <h1 className="font-serif text-xl font-bold leading-snug text-foreground line-clamp-2 sm:text-2xl">
                {displayCaseName(caseData.case_name)}
              </h1>
              <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-muted-foreground">
                {[
                  caseData.court,
                  formattedDate,
                  citationCounts ? `Cites ${citationCounts.cites} · Cited by ${citationCounts.citedBy}` : null,
                ]
                  .filter(Boolean)
                  .map((item, i) => (
                    <span key={i} className="inline-flex items-center gap-2">
                      {i > 0 && <span aria-hidden="true" className="text-border">•</span>}
                      {item}
                    </span>
                  ))}
              </p>
              {bench && <p className="mt-0.5 text-sm text-muted-foreground">{bench}</p>}
            </div>
            <div className="flex flex-shrink-0 flex-wrap items-center gap-2">
              <Link
                to={`/compare?a=${encodeURIComponent(caseData.case_id)}`}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-sm font-medium text-foreground transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <GitCompareArrows className="h-4 w-4" aria-hidden="true" />
                Compare
              </Link>
              <Link
                to={chatHref(null, { id: caseData.case_id, name: displayCaseName(caseData.case_name) })}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary px-3 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
              >
                <BotMessageSquare className="h-4 w-4" aria-hidden="true" />
                Research in Chat
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          </motion.header>

        {/* Tabs — scroll sideways on narrow screens so every tab stays reachable. */}
        <CaseTabs
          active={activeTab}
          tabRefs={tabRefs}
          onSelect={(id) => {
            setActiveTab(id)
            if (id === 'entities' && !nerMutation.data) nerMutation.mutate()
          }}
          counts={{
            events: cachedGraph?.stats.events ?? null,
            timeline: timeline?.length ?? null,
            entities: nerMutation.data
              ? Object.values(nerMutation.data).reduce((n, v) => n + (Array.isArray(v) ? v.length : 0), 0)
              : null,
          }}
        />
        </div>

        {(caseData.core_issue || caseData.source_file) && (
          <div className="space-y-1.5">
            {caseData.core_issue && (
              <p className="max-w-[72ch] text-sm text-foreground/85">
                <span className="font-medium text-foreground">Issue: </span>
                {caseData.core_issue}
              </p>
            )}
            {caseData.source_file && (
              <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <ScanSearch className="h-3 w-3" aria-hidden="true" />
                Uploaded document · metadata read automatically from the text
              </span>
            )}
          </div>
        )}

        <div role="tabpanel" id="case-tabpanel" aria-labelledby={`case-tab-${activeTab}`} className="space-y-4">
        {/* Tab Content */}
        {activeTab === 'judgment' && passageIndex !== null && (
          <ReferencedPassage
            loading={passageLoading}
            failed={passageError}
            passage={passage}
            locatedInJudgment={highlightedParagraph >= 0}
            onJump={() => highlightRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })}
            onClose={clearPassage}
          />
        )}

        {activeTab === 'judgment' && (
          <div className="rounded-xl border border-border bg-card overflow-hidden">
            {/* Document header */}
            <div className="px-8 pt-8 pb-6 border-b border-border text-center">
              {caseData.court && (
                <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-3">
                  {caseData.court}
                </p>
              )}
              <h2 className="font-serif text-lg font-bold text-foreground leading-snug max-w-xl mx-auto text-balance">
                {displayCaseName(caseData.case_name)}
              </h2>
              {formattedDate && (
                <p className="text-sm text-muted-foreground mt-2">{formattedDate}</p>
              )}
              {citationCounts && (
                <div className="flex items-center justify-center gap-3 mt-4 text-[11px] text-muted-foreground">
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-muted">
                    <Quote className="w-2.5 h-2.5" />
                    Cites {citationCounts.cites}
                  </span>
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-muted">
                    <Quote className="w-2.5 h-2.5" />
                    Cited by {citationCounts.citedBy}
                  </span>
                </div>
              )}
            </div>

            {/* Document body — a real reflowed document, not a code block */}
            <div className="px-8 py-8">
              {isPlaceholderData ? (
                <div className="max-w-[72ch] mx-auto space-y-4" aria-busy="true" aria-label="Loading judgment text">
                  {[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-16 rounded" />)}
                </div>
              ) : paragraphs.length > 0 ? (
                <div className="max-w-[72ch] mx-auto space-y-4">
                  {paragraphs.map((para, i) => (
                    <p
                      key={i}
                      ref={i === highlightedParagraph ? highlightRef : undefined}
                      className={cn(
                        'text-foreground/90 leading-[1.8] text-[15px]',
                        i === highlightedParagraph &&
                          'rounded-md bg-interactive/10 ring-1 ring-interactive/40 -mx-3 px-3 py-2 scroll-mt-24',
                      )}
                    >
                      {para}
                    </p>
                  ))}
                </div>
              ) : caseData.summary ? (
                <p className="max-w-[72ch] mx-auto text-foreground/90 leading-[1.8] text-[15px]">
                  {caseData.summary}
                </p>
              ) : (
                <p className="text-muted-foreground text-center py-12">Full text not available.</p>
              )}
            </div>
          </div>
        )}

        {activeTab === 'entities' && (
          <div className="rounded-xl border border-border bg-card p-6">
            {nerMutation.isPending && (
              <div className="flex items-center gap-2 text-muted-foreground text-sm">
                <Loader2 className="w-4 h-4 animate-spin" />
                Extracting entities...
              </div>
            )}
            {nerMutation.isError && (
              <ErrorState variant="banner" className="mb-4"
                description={apiErrorMessage(nerMutation.error, 'Entity extraction failed.')}
                onRetry={() => nerMutation.mutate()} />
            )}
            {nerMutation.data && (
              <div className="grid sm:grid-cols-2 gap-x-8 gap-y-5">
                {(Object.entries(ENTITY_LABELS) as [keyof LegalEntities, string][]).map(([key, label]) => {
                  const list = nerMutation.data?.[key] ?? []
                  return (
                    <div key={key} className="space-y-2">
                      <h4 className="text-[11px] font-semibold text-muted-foreground uppercase tracking-wider">
                        {label}
                      </h4>
                      {list.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5">
                          {/* Real NER extraction can return the same value
                              twice within one category — index is part of
                              the key so that doesn't collide. */}
                          {list.map((v, i) => (
                            <span
                              key={`${key}-${i}`}
                              className="inline-block text-xs px-2 py-1 rounded-md bg-muted text-foreground/80 break-words max-w-full"
                            >
                              {v}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-muted-foreground/70 italic">No entities detected</p>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
            {!nerMutation.data && !nerMutation.isPending && !nerMutation.isError && (
              <button
                onClick={() => nerMutation.mutate()}
                className="px-4 py-2 border border-input/60 bg-card text-foreground rounded-lg text-sm shadow-sm hover:bg-accent transition-colors"
              >
                Extract Entities
              </button>
            )}
          </div>
        )}

        {activeTab === 'timeline' && (
          <div className="rounded-xl border border-border bg-card p-6">
            {timelineFailed && !timelineFetching && (
              <ErrorState variant="banner"
                description={apiErrorMessage(timelineError, 'The timeline could not be generated.')}
                onRetry={() => refetchTimeline()} />
            )}
            {!timeline && (!timelineFailed || timelineFetching) && (
              <div className="flex items-center gap-2 text-muted-foreground text-sm">
                <Loader2 className="w-4 h-4 animate-spin" />
                Generating timeline...
              </div>
            )}
            {timeline && timelinePartial && !timelineFetching && (
              <div role="status" className="mb-5 flex items-start justify-between gap-4 rounded-lg border border-verify-partial/30 bg-verify-partial/10 p-3">
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 mt-0.5 text-verify-partial shrink-0" />
                  <p className="text-sm text-foreground">
                    <span className="font-medium">Partial timeline.</span>{' '}
                    {timelinePartial.failed} of {timelinePartial.total} sections of this judgment could not be
                    analysed (the AI model was busy), so some events may be missing. Try again in a minute for
                    a complete timeline.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => refetchTimeline()}
                  className="shrink-0 text-xs font-medium text-foreground underline underline-offset-2 hover:no-underline"
                >
                  Try Again
                </button>
              </div>
            )}
            {timeline && timeline.length > 0 && (
              <div className="space-y-0">
                {timeline.map((event, i) => (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0, x: -12 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ delay: i * 0.05 }}
                    className="flex gap-4"
                  >
                    <div className="flex flex-col items-center">
                      <div className="w-2.5 h-2.5 rounded-full bg-interactive ring-4 ring-interactive/15 mt-1.5 flex-shrink-0" />
                      {i < timeline.length - 1 && (
                        <div className="w-px flex-1 bg-border my-1" />
                      )}
                    </div>
                    <div className="pb-6">
                      <p className="text-xs text-interactive-ink font-semibold mb-1">{event.date}</p>
                      <p className="font-serif text-sm font-medium text-foreground">{event.event}</p>
                      {event.description && (
                        <p className="text-xs text-muted-foreground mt-1 leading-relaxed">
                          {event.description}
                        </p>
                      )}
                    </div>
                  </motion.div>
                ))}
              </div>
            )}
            {timeline?.length === 0 && (
              <p className="text-sm text-muted-foreground">No timeline events extracted.</p>
            )}
          </div>
        )}

        {activeTab === 'events' && caseId && (
          <EventsPanel caseId={caseId} caseName={caseData.case_name} />
        )}

        {activeTab === 'summary' && (
          <div className="rounded-xl border border-border bg-card p-6 space-y-5">
            <div className="flex flex-wrap items-center gap-2">
              {SUMMARY_TYPES.map((t) => (
                <button
                  key={t.value}
                  onClick={() => setSummaryType(t.value)}
                  className={cn(
                    'px-3 py-1.5 rounded-lg text-sm transition-colors',
                    summaryType === t.value
                      ? 'bg-interactive/15 text-interactive-ink font-medium'
                      : 'text-muted-foreground hover:text-foreground bg-muted',
                  )}
                >
                  {t.label}
                </button>
              ))}
              <button
                onClick={() => summaryMutation.mutate()}
                disabled={summaryMutation.isPending}
                className="ml-auto px-4 py-1.5 bg-primary text-primary-foreground rounded-lg text-sm font-medium hover:bg-primary/90 disabled:opacity-50 flex items-center gap-2"
              >
                {summaryMutation.isPending && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Generate
              </button>
            </div>

            {summaryMutation.isError && !summaryMutation.isPending && (
              <ErrorState variant="banner"
                description={apiErrorMessage(summaryMutation.error, 'The summary could not be generated.')}
                onRetry={() => summaryMutation.mutate()} />
            )}
            {summaryMutation.isPending && (
              <div className="flex items-center gap-2 text-sm text-muted-foreground py-4">
                <Loader2 className="w-4 h-4 animate-spin" />
                Generating case summary...
              </div>
            )}

            {summaryMutation.data && (
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className="legal-prose max-w-[72ch]"
              >
                <ReactMarkdown {...SAFE_MARKDOWN}>
                  {summaryMutation.data.summary}
                </ReactMarkdown>
              </motion.div>
            )}

            {caseData.summary && !summaryMutation.data && !summaryMutation.isPending && (
              <div className="legal-prose max-w-[72ch]">
                <p className="text-sm text-muted-foreground italic mb-2">Existing summary:</p>
                <ReactMarkdown {...SAFE_MARKDOWN}>{caseData.summary}</ReactMarkdown>
              </div>
            )}
          </div>
        )}
        </div>
      </div>

      {/* Right rail — case dossier. Below lg it folds behind a "Case details" toggle. */}
      <aside aria-label="Case details" className="w-full flex-shrink-0 lg:sticky lg:top-20 lg:mt-4 lg:max-h-[calc(100dvh-6rem)] lg:w-72 lg:self-start lg:overflow-y-auto">
        <button
          type="button"
          onClick={() => setRailOpen((o) => !o)}
          aria-expanded={railOpen}
          aria-controls="case-rail"
          className="flex w-full items-center justify-between rounded-xl border border-border bg-card px-4 py-3 text-sm font-medium text-foreground transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden"
        >
          Case details: parties, panel, document, similar cases
          <ChevronDown className={cn('h-4 w-4 text-muted-foreground transition-transform', railOpen && 'rotate-180')} aria-hidden="true" />
        </button>
        <div id="case-rail" className={cn('space-y-4 lg:block', railOpen ? 'mt-4 lg:mt-0' : 'hidden')}>
        <SidebarSection title="Case Information">
          <Field label="Court" value={caseData.court} icon={Scale} />
          <Field label="Date" value={formattedDate} icon={Calendar} />
          <Field label="Case Number" value={caseData.case_number} />
          {caseData.decision_type && (
            <div>
              <p className="text-xs text-muted-foreground mb-1">Decision</p>
              <span className="inline-block text-xs px-2 py-0.5 rounded-md bg-muted text-foreground/80">
                {caseData.decision_type}
              </span>
            </div>
          )}
        </SidebarSection>

        {(caseData.petitioner || caseData.respondent || (caseData.parties && caseData.parties.length > 0)) && (
          <SidebarSection title="Parties">
            {caseData.petitioner || caseData.respondent ? (
              <>
                <Field label="Petitioner" value={caseData.petitioner} />
                <Field label="Respondent" value={caseData.respondent} />
              </>
            ) : (
              <Field label="Parties" value={caseData.parties?.join(' v. ')} />
            )}
          </SidebarSection>
        )}

        {judgeNames(caseData.judges).length > 0 && (
          <SidebarSection title="Judicial Panel">
            <div className="flex items-start gap-1.5">
              <Gavel className="w-3.5 h-3.5 text-muted-foreground flex-shrink-0 mt-0.5" />
              <ul className="space-y-1">
                {judgeNames(caseData.judges).map((j) => (
                  <li key={j} className="text-foreground text-sm">{j}</li>
                ))}
              </ul>
            </div>
          </SidebarSection>
        )}

        {((caseData.acts && caseData.acts.length > 0) || (caseData.sections && caseData.sections.length > 0)) && (
          <SidebarSection title="Legal References">
            {caseData.acts && caseData.acts.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs text-muted-foreground">Acts</p>
                <div className="flex flex-wrap gap-1.5">
                  {caseData.acts.map((act, i) => (
                    <span
                      key={`act-${i}`}
                      className="inline-block text-xs px-2 py-1 rounded-md bg-accent text-accent-foreground break-words max-w-full"
                    >
                      {act}
                    </span>
                  ))}
                </div>
              </div>
            )}
            {caseData.sections && caseData.sections.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs text-muted-foreground">Sections</p>
                <div className="flex flex-wrap gap-1.5">
                  {caseData.sections.slice(0, 15).map((s, i) => (
                    <span key={`section-${i}`} className="text-xs px-2 py-0.5 bg-muted rounded text-muted-foreground break-words">
                      {s}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </SidebarSection>
        )}

        <SidebarSection title="Document">
          <Field label="Source File" value={caseData.source_file} icon={FileText} />
          <Field label="Indexed Chunks" value={caseData.chunk_count} />
          {caseData.text_length ? (
            <Field label="Text Length" value={`${caseData.text_length.toLocaleString()} chars`} />
          ) : null}
        </SidebarSection>

        {similar && similar.length > 0 && (
          <SidebarSection title="Similar Cases">
            {similar.slice(0, 5).map((c) => (
              <Link
                key={c.case_id}
                to={`/cases/${c.case_id}`}
                className="block text-xs hover:text-interactive-ink transition-colors"
              >
                <p className="font-medium text-foreground">{displayCaseName(c.case_name)}</p>
                {c.court && <p className="text-muted-foreground">{c.court}</p>}
              </Link>
            ))}
          </SidebarSection>
        )}
        </div>
      </aside>
    </div>
  )
}

// Locates a retrieved passage inside the reflowed judgment text. Matching is
// whitespace-insensitive on the passage's opening words (chunking can split
// mid-paragraph, so the paragraph may contain the passage or vice versa).
function normalize(text: string): string {
  return text.replace(/\s+/g, ' ').trim().toLowerCase()
}

function findPassageParagraph(paragraphs: string[], passage: string): number {
  const p = normalize(passage)
  if (p.length < 20) return -1
  const head = p.slice(0, 80)
  const byHead = paragraphs.findIndex((para) => normalize(para).includes(head))
  if (byHead >= 0) return byHead
  return paragraphs.findIndex((para) => {
    const n = normalize(para)
    return n.length >= 40 && p.includes(n.slice(0, 80))
  })
}

function ReferencedPassage({
  loading,
  failed,
  passage,
  locatedInJudgment,
  onJump,
  onClose,
}: {
  loading: boolean
  failed: boolean
  passage: CasePassage | undefined
  locatedInJudgment: boolean
  onJump: () => void
  onClose: () => void
}) {
  return (
    <div className="mb-4 rounded-xl border border-interactive/40 bg-interactive/5 p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3 mb-2">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-interactive-ink">
            Referenced Passage
          </p>
          {passage && (
            <p className="text-xs text-muted-foreground mt-0.5">
              Passage {passage.chunk_index + 1}
              {passage.page_number ? ` · Page ${passage.page_number}` : ''}
              {passage.section_header ? ` · ${passage.section_header}` : ''}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close referenced passage"
          className="rounded-md p-1 text-muted-foreground hover:text-foreground hover:bg-muted transition-colors"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {loading ? (
        <div className="space-y-2">
          <Skeleton className="h-3 w-full rounded" />
          <Skeleton className="h-3 w-11/12 rounded" />
          <Skeleton className="h-3 w-4/5 rounded" />
        </div>
      ) : failed || !passage ? (
        <p className="text-sm text-muted-foreground">Source information unavailable for this citation.</p>
      ) : (
        <>
          <blockquote className="text-sm text-foreground/90 leading-relaxed border-l-2 border-interactive/60 pl-3 whitespace-pre-line max-h-64 overflow-y-auto">
            {passage.content}
          </blockquote>
          {locatedInJudgment && (
            <button
              type="button"
              onClick={onJump}
              className="mt-3 text-xs font-medium text-interactive-ink hover:underline"
            >
              Show in full judgment ↓
            </button>
          )}
        </>
      )}
    </div>
  )
}

function SidebarSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4 space-y-3 text-sm">
      <h3 className="font-semibold text-foreground text-xs uppercase tracking-wider">{title}</h3>
      <div className="space-y-3">{children}</div>
    </div>
  )
}

function Field({
  label,
  value,
  icon: Icon,
}: {
  label: string
  value: string | number | null | undefined
  icon?: React.ElementType
}) {
  if (value === null || value === undefined || value === '') return null
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-foreground flex items-center gap-1.5">
        {Icon && <Icon className="w-3.5 h-3.5 text-muted-foreground flex-shrink-0" />}
        {value}
      </p>
    </div>
  )
}

/** A judgment's summary from any cached list (Knowledge Base, Dashboard, Profile). */
function cachedSummary(qc: QueryClient, caseId: string | undefined): LegalCase | undefined {
  if (!caseId) return undefined
  for (const prefix of [['knowledge-base'], ['cases']]) {
    for (const [, list] of qc.getQueriesData<LegalCaseSummary[]>({ queryKey: prefix })) {
      const hit = Array.isArray(list) ? list.find((c) => c.case_id === caseId) : undefined
      if (hit) return { ...hit, full_text: '' } as LegalCase
    }
  }
  return undefined
}

const CASE_TABS: { id: ViewerTab; label: string; icon: typeof FileText; title?: string }[] = [
  { id: 'judgment', label: 'Judgment', icon: FileText },
  { id: 'events', label: 'Timeline & graph', icon: GitBranch, title: 'Events and dates read from the judgment, each linked to its sentence' },
  { id: 'summary', label: 'Summary', icon: List },
  { id: 'timeline', label: 'AI chronology', icon: Clock, title: 'A chronology written by the language model, section by section' },
  { id: 'entities', label: 'Entities', icon: Tag },
]

/** Case views as an ARIA tablist (arrow keys move between tabs), with counts once known. */
function CaseTabs({
  active,
  onSelect,
  counts,
  tabRefs,
}: {
  active: ViewerTab
  onSelect: (id: ViewerTab) => void
  counts: Partial<Record<ViewerTab, number | null>>
  tabRefs: React.MutableRefObject<(HTMLButtonElement | null)[]>
}) {
  return (
    <div role="tablist" aria-label="Case views" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-border">
      {CASE_TABS.map((tab, i) => {
        const on = active === tab.id
        const count = counts[tab.id]
        return (
          <button
            key={tab.id}
            ref={(el) => { tabRefs.current[i] = el }}
            role="tab"
            id={`case-tab-${tab.id}`}
            aria-selected={on}
            aria-controls="case-tabpanel"
            tabIndex={on ? 0 : -1}
            title={tab.title}
            onClick={() => onSelect(tab.id)}
            onKeyDown={(e) => {
              const d = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
              if (!d) return
              e.preventDefault()
              const n = (i + d + CASE_TABS.length) % CASE_TABS.length
              onSelect(CASE_TABS[n].id)
              tabRefs.current[n]?.focus()
            }}
            className={cn(
              'relative flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-t-md px-4 py-2.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
              on ? 'font-medium text-foreground' : 'text-muted-foreground hover:text-foreground',
            )}
          >
            <tab.icon className="h-3.5 w-3.5" aria-hidden="true" />
            {tab.label}
            {typeof count === 'number' && (
              <span className={cn('rounded-full px-1.5 text-[11px] tabular-nums', on ? 'bg-interactive/10' : 'bg-muted')}>{count}</span>
            )}
            {on && (
              <motion.div
                layoutId="case-viewer-tab"
                className="absolute bottom-0 left-0 right-0 h-0.5 rounded-full bg-interactive"
                transition={{ type: 'spring', stiffness: 400, damping: 30 }}
              />
            )}
          </button>
        )
      })}
    </div>
  )
}
