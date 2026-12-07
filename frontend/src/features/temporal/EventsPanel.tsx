import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigationType, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as DropdownMenu from '@radix-ui/react-dropdown-menu'
import * as Switch from '@radix-ui/react-switch'
import toast from 'react-hot-toast'
import {
  AlertTriangle, CalendarClock, CalendarX2, ChevronDown, Download, GitBranch, Loader2, MoreHorizontal, RefreshCw, Search,
  Sparkles, Table2, X,
} from 'lucide-react'
import { temporalApi } from '@/services/api'
import type { TemporalGraph as TemporalGraphDoc } from '@/types'
import { ErrorState } from '@/components/ui/ErrorState'
import { Modal } from '@/components/ui/Modal'
import { Button } from '@/components/ui/Button'
import { Skeleton } from '@/components/ui/Skeleton'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { cn } from '@/utils/cn'
import { CATEGORIES, CATEGORY_BG, categoryOf, eventTitle, spanSummary, type EventCategory } from './eventModel'
import { EventDrawer } from './EventDrawer'
import { EventTableView } from './EventTableView'
import { exportJson, exportPng, exportSvg, fileSlug } from './exportImage'
import { TemporalAnswerView, TEMPORAL_EXAMPLES } from './TemporalAnswerView'
import { TimelineView } from './TimelineView'
import { buildTimeline, compareEvents } from './timelineModel'

// The graph view (and dagre, its layout engine) loads only when it is opened: it is the
// largest part of the events explorer and most visits stay on the timeline.
const GraphView = lazy(() => import('./GraphView').then((m) => ({ default: m.GraphView })))

type View = 'timeline' | 'graph' | 'table'

function errorMessage(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  return typeof detail === 'string' && detail.trim() ? detail : fallback
}

/**
 * Case Viewer "Events & Graph" tab: the events read from the judgment on a
 * timeline, as a relation graph or as a table, with one shared detail drawer,
 * plus graph-based temporal questions. `?highlight=E004,E005` (from a chat
 * answer's "View in graph") marks the events that answer used.
 */
export function EventsPanel({ caseId, caseName }: { caseId: string; caseName: string }) {
  const qc = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [view, setView] = useState<View>(() => (['timeline', 'graph', 'table'].includes(searchParams.get('view') ?? '') ? (searchParams.get('view') as View) : 'timeline'))
  // ?event=E004 (from the command palette) opens that event's details.
  const eventParam = searchParams.get('event')
  const [selectedId, setSelectedId] = useState<string | null>(eventParam)
  // Re-open on every push / back-forward, so picking the same event again in the palette works.
  const location = useLocation()
  const navigationType = useNavigationType()
  useEffect(() => {
    if (eventParam && navigationType !== 'REPLACE') setSelectedId(eventParam)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-run per navigation only
  }, [location.key])
  const closeEvent = () => {
    setSelectedId(null)
    // Drop ?event= so returning to the tab or reloading does not reopen it.
    if (searchParams.has('event')) {
      const next = new URLSearchParams(searchParams)
      next.delete('event')
      setSearchParams(next, { replace: true })
    }
  }
  const [includeCited, setIncludeCited] = useState(false)
  const [cats, setCats] = useState<Set<EventCategory>>(new Set())
  const [query, setQuery] = useState('')
  const [showAllRelations, setShowAllRelations] = useState(false)
  const [confirmRebuild, setConfirmRebuild] = useState(false)
  const svgRef = useRef<SVGSVGElement>(null)

  const { data: graph, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['temporal-graph', caseId],
    queryFn: () => temporalApi.graph(caseId),
    retry: false,
  })
  const rebuild = useMutation({
    mutationFn: () => temporalApi.extract(caseId),
    onSuccess: (doc) => {
      qc.setQueryData(['temporal-graph', caseId], doc)
      toast.success(`Events re-read: ${doc.stats.events} found`)
    },
    onError: (e) => toast.error(errorMessage(e, 'Re-extraction failed.')),
    onSettled: () => setConfirmRebuild(false),
  })

  // ── Derived data ──
  const scoped = useMemo(() => (graph?.events ?? []).filter((e) => includeCited || e.narrative_scope === 'this_case'), [graph, includeCited])
  const counts = useMemo(() => {
    const c = new Map<EventCategory, number>()
    for (const e of scoped) c.set(categoryOf(e.event_type), (c.get(categoryOf(e.event_type)) ?? 0) + 1)
    return c
  }, [scoped])
  const visible = useMemo(() => scoped.filter((e) => !cats.size || cats.has(categoryOf(e.event_type))), [scoped, cats])
  const visibleIds = useMemo(() => new Set(visible.map((e) => e.event_id)), [visible])
  const relations = useMemo(
    () => (graph?.relations ?? []).filter((r) => visibleIds.has(r.source) && visibleIds.has(r.target)),
    [graph, visibleIds],
  )
  const model = useMemo(() => buildTimeline(visible), [visible])
  const ordered = useMemo(() => [...visible].sort(compareEvents).map((e) => e.event_id), [visible])
  const conflictIds = useMemo(() => new Set((graph?.contradictions ?? []).flatMap((c) => c.events)), [graph])

  const highlightParam = searchParams.get('highlight')
  const highlighted = useMemo(() => {
    if (!highlightParam || !graph) return null
    const known = new Set(graph.events.map((e) => e.event_id))
    const ids = highlightParam.split(',').map((s) => s.trim()).filter((id) => known.has(id))
    return ids.length ? new Set(ids) : null
  }, [highlightParam, graph])
  const focusSpan = useMemo<[number, number] | null>(() => {
    if (!highlighted) return null
    const ts = model.placed.filter((p) => highlighted.has(p.event.event_id)).map((p) => p.t)
    return ts.length ? [Math.min(...ts), Math.max(...ts)] : null
  }, [highlighted, model])

  const q = query.trim().toLowerCase()
  const matches = useMemo(() => {
    if (!q) return null
    return new Set(
      visible
        .filter((e) => [eventTitle(e), e.event_label, e.event_description, e.source_passage.sentence, e.temporal_expression ?? '', ...Object.values(e.entities ?? {}).flat()]
          .join(' ').toLowerCase().includes(q))
        .map((e) => e.event_id),
    )
  }, [visible, q])
  const isDimmed = (id: string) => (!!highlighted && !highlighted.has(id)) || (!!matches && !matches.has(id))
  const tableEvents = useMemo(() => (matches ? visible.filter((e) => matches.has(e.event_id)) : visible), [visible, matches])

  const selected = graph?.events.find((e) => e.event_id === selectedId) ?? null

  if (isLoading) {
    return (
      <div className="space-y-4 rounded-xl border border-border bg-card p-5" aria-busy="true">
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Reading events and dates from the judgment…
        </p>
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }
  if (isError || !graph) {
    return <ErrorState variant="banner" description={errorMessage(error, 'Events could not be extracted.')} onRetry={() => refetch()} />
  }

  const span = spanSummary(scoped)
  const dated = scoped.filter((e) => e.event_date).length
  const name = `${fileSlug(caseName)}-${view}`

  const clearHighlight = () => {
    const next = new URLSearchParams(searchParams)
    next.delete('highlight')
    setSearchParams(next, { replace: true })
  }

  return (
    <div className="space-y-5">
      <section className="space-y-4 rounded-xl border border-border bg-card p-4 sm:p-5" aria-labelledby="events-h">
        {/* Header */}
        <div className="flex flex-col-reverse items-start gap-3 sm:flex-row">
          <div className="min-w-0 flex-1">
            <h2 id="events-h" className="flex items-center gap-2 font-serif text-lg font-semibold">
              <CalendarClock className="h-5 w-5 text-interactive-ink" aria-hidden="true" /> What happened, and when
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {scoped.length} event{scoped.length === 1 ? '' : 's'} read from the judgment
              {span && <> between <strong className="font-medium text-foreground">{span.from}</strong> and <strong className="font-medium text-foreground">{span.to}</strong>{span.years >= 1 && ` (${span.years} years)`}</>}
              . {dated} with a stated date{scoped.length - dated > 0 && `, ${scoped.length - dated} without`}. Every event links to the sentence it comes from.
            </p>
          </div>
          <div className="flex items-center gap-1.5 self-end sm:self-auto">
            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="secondary" size="sm" className="gap-1.5">
                  <Download className="h-3.5 w-3.5" aria-hidden="true" /> Export <ChevronDown className="h-3 w-3" aria-hidden="true" />
                </Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={4} className="z-dropdown min-w-[12rem] rounded-lg border border-border bg-popover p-1 text-sm shadow-lg">
                  <MenuItem disabled={view === 'table'} onSelect={() => svgRef.current && exportPng(svgRef.current, name).catch((e) => toast.error(String(e.message ?? e)))}>
                    Image (PNG){view === 'table' && ' — switch to a chart'}
                  </MenuItem>
                  <MenuItem disabled={view === 'table'} onSelect={() => svgRef.current && exportSvg(svgRef.current, name)}>Vector (SVG)</MenuItem>
                  <MenuItem onSelect={() => exportJson(graph, `${fileSlug(caseName)}-events`)}>Events and relations (JSON)</MenuItem>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
            <DropdownMenu.Root>
              <DropdownMenu.Trigger asChild>
                <Button variant="ghost" size="sm" aria-label="More actions"><MoreHorizontal className="h-4 w-4" /></Button>
              </DropdownMenu.Trigger>
              <DropdownMenu.Portal>
                <DropdownMenu.Content align="end" sideOffset={4} className="z-dropdown min-w-[14rem] rounded-lg border border-border bg-popover p-1 text-sm shadow-lg">
                  <MenuItem onSelect={() => setConfirmRebuild(true)}>
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Re-extract events…
                  </MenuItem>
                  <p className="px-2 py-1.5 text-[11px] text-muted-foreground">Extractor {graph.extractor_version} · rule-based</p>
                </DropdownMenu.Content>
              </DropdownMenu.Portal>
            </DropdownMenu.Root>
          </div>
        </div>

        {/* Banners */}
        {highlighted && (
          <div role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-interactive/30 bg-interactive/[0.06] px-3 py-2 text-sm">
            <Sparkles className="h-4 w-4 text-interactive-ink" aria-hidden="true" />
            <span>Showing the <strong className="font-semibold">{highlighted.size}</strong> event{highlighted.size === 1 ? '' : 's'} used in your chat answer; others are faded.</span>
            <button type="button" onClick={clearHighlight} className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-interactive-ink hover:underline">
              <X className="h-3.5 w-3.5" aria-hidden="true" /> Show all equally
            </button>
          </div>
        )}
        {graph.contradictions.length > 0 && <ContradictionBanner graph={graph} onSelect={setSelectedId} />}

        {/* Toolbar */}
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <SegmentedControl
              label="View"
              value={view}
              onChange={setView}
              segments={[
                { value: 'timeline', label: 'Timeline', icon: <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" /> },
                { value: 'graph', label: 'Graph', icon: <GitBranch className="h-3.5 w-3.5" aria-hidden="true" /> },
                { value: 'table', label: 'Table', icon: <Table2 className="h-3.5 w-3.5" aria-hidden="true" /> },
              ]}
            />
            <label className="relative min-w-[12rem] flex-1 sm:max-w-xs">
              <span className="sr-only">Search events</span>
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search events, people, courts…"
                className="h-8 w-full rounded-lg border border-border bg-background pl-8 pr-2 text-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </label>
            {matches && <span className="text-xs text-muted-foreground" aria-live="polite">{matches.size} match{matches.size === 1 ? '' : 'es'}</span>}
            <div className="ml-auto flex flex-wrap items-center gap-4">
              {view === 'timeline' && (
                <ToggleSwitch checked={showAllRelations} onChange={setShowAllRelations} label="Show all relations" />
              )}
              {graph.stats.cited_case_events > 0 && (
                <ToggleSwitch checked={includeCited} onChange={setIncludeCited} label={`Cited precedents (${graph.stats.cited_case_events})`} />
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by category">
            {CATEGORIES.filter((c) => counts.get(c.key)).map((c) => {
              const on = cats.has(c.key)
              return (
                <button
                  key={c.key}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setCats((s) => { const n = new Set(s); if (n.has(c.key)) n.delete(c.key); else n.add(c.key); return n })}
                  className={cn(
                    'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    on ? 'border-foreground/40 bg-accent font-medium text-foreground' : 'border-border text-muted-foreground hover:text-foreground',
                    cats.size > 0 && !on && 'opacity-60',
                  )}
                >
                  <span className={cn('h-2.5 w-2.5 rounded-full', CATEGORY_BG[c.key])} aria-hidden="true" />
                  {c.label}
                  <span className="tabular-nums text-muted-foreground">{counts.get(c.key)}</span>
                </button>
              )
            })}
            {cats.size > 0 && (
              <button type="button" onClick={() => setCats(new Set())} className="text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
                Show all categories
              </button>
            )}
          </div>
        </div>

        {/* View */}
        {view === 'timeline' && (
          <>
            <TimelineView
              model={model}
              relations={relations}
              selectedId={selectedId}
              onSelect={setSelectedId}
              isDimmed={isDimmed}
              highlighted={highlighted}
              conflictIds={conflictIds}
              showAllRelations={showAllRelations}
              svgRef={svgRef}
              focusSpan={focusSpan}
            />
            <TimelineKey model={model} />
            {model.undated.length > 0 && <UndatedTray events={model.undated} selectedId={selectedId} onSelect={setSelectedId} isDimmed={isDimmed} />}
          </>
        )}
        {view === 'graph' && (
          <Suspense fallback={<div role="status" className="flex h-64 items-center justify-center rounded-xl border border-border text-sm text-muted-foreground">Loading graph…</div>}>
            <GraphView events={visible} relations={relations} selectedId={selectedId} onSelect={setSelectedId}
              isDimmed={isDimmed} highlighted={highlighted} conflictIds={conflictIds} svgRef={svgRef} />
          </Suspense>
        )}
        {view === 'table' && (
          <EventTableView events={tableEvents} selectedId={selectedId} onSelect={setSelectedId}
            isDimmed={(id) => !!highlighted && !highlighted.has(id)} highlighted={highlighted} conflictIds={conflictIds} />
        )}
      </section>

      <TemporalQA caseId={caseId} />

      <EventDrawer event={selected} graph={graph} caseId={caseId} caseName={caseName} ordered={ordered}
        onSelect={setSelectedId} onClose={closeEvent} />

      <Modal
        open={confirmRebuild}
        onClose={() => !rebuild.isPending && setConfirmRebuild(false)}
        title="Re-extract events?"
        description="Reads this judgment’s indexed passages again and replaces the stored events and relations. Use it after the extractor has been updated."
        size="sm"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setConfirmRebuild(false)} disabled={rebuild.isPending}>Cancel</Button>
            <Button size="sm" onClick={() => rebuild.mutate()} disabled={rebuild.isPending}>
              {rebuild.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />} Re-extract
            </Button>
          </div>
        }
      >
        <p className="text-sm text-muted-foreground">Event IDs may change, so links from earlier chat answers may no longer highlight the same events.</p>
      </Modal>
    </div>
  )
}

function MenuItem({ children, onSelect, disabled }: { children: React.ReactNode; onSelect: () => void; disabled?: boolean }) {
  return (
    <DropdownMenu.Item
      disabled={disabled}
      onSelect={onSelect}
      className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 outline-none data-[disabled]:cursor-default data-[highlighted]:bg-accent data-[disabled]:opacity-50"
    >
      {children}
    </DropdownMenu.Item>
  )
}

function ToggleSwitch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
      <Switch.Root
        checked={checked}
        onCheckedChange={onChange}
        className="relative h-5 w-9 flex-shrink-0 rounded-full bg-muted-foreground/30 transition-colors data-[state=checked]:bg-interactive focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Switch.Thumb className="block h-4 w-4 translate-x-0.5 rounded-full bg-card shadow-sm transition-transform duration-150 data-[state=checked]:translate-x-[18px]" />
      </Switch.Root>
      {label}
    </label>
  )
}

/** What the marks mean (categories are the filter chips above). */
function TimelineKey({ model }: { model: ReturnType<typeof buildTimeline> }) {
  const cuePlaced = model.placed.filter((p) => p.placedBy).length
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted-foreground" aria-label="Timeline key">
      <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-muted-foreground" aria-hidden="true" /> Stated date</span>
      <span className="inline-flex items-center gap-1.5"><span className="h-2 w-5 rounded-full bg-muted-foreground/30" aria-hidden="true" /> Month or year only</span>
      {cuePlaced > 0 && (
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full border-2 border-dashed border-muted-foreground" aria-hidden="true" />
          No date; placed by the judgment’s wording ({cuePlaced})
        </span>
      )}
      <span className="inline-flex items-center gap-1.5"><span className="flex h-4 w-4 items-center justify-center rounded-full border border-muted-foreground text-[9px] font-bold" aria-hidden="true">3</span> Events close together</span>
      <span className="inline-flex items-center gap-1.5"><span className="h-3 w-3 rounded-full ring-2 ring-destructive" aria-hidden="true" /> Inconsistent in the source</span>
    </div>
  )
}

function UndatedTray({ events, selectedId, onSelect, isDimmed }: {
  events: TemporalGraphDoc['events']; selectedId: string | null; onSelect: (id: string) => void; isDimmed: (id: string) => boolean
}) {
  return (
    <div className="rounded-lg border border-dashed border-border bg-muted/20 p-3" data-testid="undated-tray">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
        <CalendarX2 className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" /> Without a stated date ({events.length})
      </p>
      <p className="mt-0.5 text-[11px] text-muted-foreground">The judgment gives no date for these and no wording ties them to a dated event, so they are not placed on the axis. Listed in the order they appear in the judgment.</p>
      <ul className="mt-2 flex flex-wrap gap-1.5">
        {events.map((e) => (
          <li key={e.event_id}>
            <button
              type="button"
              onClick={() => onSelect(e.event_id)}
              aria-pressed={selectedId === e.event_id}
              className={cn(
                'inline-flex max-w-[18rem] items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-left text-xs transition-colors hover:border-foreground/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                selectedId === e.event_id && 'border-foreground/50 ring-1 ring-foreground/20',
                isDimmed(e.event_id) && 'opacity-45',
              )}
            >
              <span className={cn('h-2 w-2 flex-shrink-0 rounded-full', CATEGORY_BG[categoryOf(e.event_type)])} aria-hidden="true" />
              <span className="truncate">{eventTitle(e)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function ContradictionBanner({ graph, onSelect }: { graph: TemporalGraphDoc; onSelect: (id: string) => void }) {
  const [open, setOpen] = useState(false)
  const byId = new Map(graph.events.map((e) => [e.event_id, e]))
  const n = graph.contradictions.length
  return (
    <div role="note" className="rounded-lg border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <AlertTriangle className="h-4 w-4 text-destructive" aria-hidden="true" />
        <span>The judgment is inconsistent about the dates or order of <strong className="font-semibold">{n}</strong> event group{n === 1 ? '' : 's'}. They are ringed in red; ChronoLegal reports both sides and does not pick one.</span>
        <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="ml-auto text-xs font-medium text-destructive hover:underline">
          {open ? 'Hide' : 'Show'} details
        </button>
      </div>
      {open && (
        <ul className="mt-2 space-y-1.5 text-xs">
          {graph.contradictions.map((c, i) => (
            <li key={i} className="flex flex-wrap items-baseline gap-x-1.5">
              <span className="font-medium">{c.severity === 'conflict' ? 'Conflict' : c.severity === 'possible' ? 'Possible conflict' : 'Warning'}:</span>
              <span>{c.detail}</span>
              {c.events.map((id) => (
                <button key={id} type="button" onClick={() => onSelect(id)} className="font-medium text-interactive-ink hover:underline">
                  {byId.get(id) ? eventTitle(byId.get(id)!) : id}
                </button>
              ))}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function TemporalQA({ caseId }: { caseId: string }) {
  const [question, setQuestion] = useState('')
  const ask = useMutation({ mutationFn: (q: string) => temporalApi.query(caseId, q) })
  function submit(q: string) {
    if (q.trim().length < 3) return
    setQuestion(q)
    ask.mutate(q.trim())
  }
  return (
    <section className="space-y-3 rounded-xl border border-border bg-card p-4 sm:p-5" aria-labelledby="tqa-h">
      <div>
        <h3 id="tqa-h" className="font-serif font-semibold">Ask about order and durations</h3>
        <p className="mt-0.5 text-xs text-muted-foreground">
          Answered from the events above by rules, without a language model: order and time gaps come from the stated dates and the
          judgment’s own ordering words. For a written answer, ask in Research Chat.
        </p>
      </div>
      <form onSubmit={(e) => { e.preventDefault(); submit(question) }} className="flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. What happened after the acquittal?"
          className="h-9 flex-1 rounded-lg border border-border bg-background px-3 text-sm placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          aria-label="Temporal question"
        />
        <Button type="submit" size="sm" disabled={ask.isPending} className="h-9 gap-1.5">
          {ask.isPending ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Search className="h-4 w-4" aria-hidden="true" />} Ask
        </Button>
      </form>
      <div className="flex flex-wrap gap-1.5">
        {TEMPORAL_EXAMPLES.map((ex) => (
          <button key={ex} type="button" onClick={() => submit(ex)} className="rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground">
            {ex}
          </button>
        ))}
      </div>
      {ask.isError && <ErrorState variant="banner" description={errorMessage(ask.error, 'The question could not be answered.')} />}
      {ask.data && <TemporalAnswerView answer={ask.data} />}
    </section>
  )
}
