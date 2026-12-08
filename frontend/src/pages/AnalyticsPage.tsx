import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { BookOpen, CalendarRange, Gauge, Landmark, Scale, Search, ServerCog, Timer, Users } from 'lucide-react'
import { analyticsApi } from '@/services/api'
import type { AnalyticsInsights, InsightSection } from '@/types'
import { ChartCard } from '@/components/analytics/ChartCard'
import { KpiCard } from '@/components/analytics/KpiCard'
import { ErrorState } from '@/components/ui/ErrorState'
import { PageHeader } from '@/components/ui/PageHeader'
import { displayCaseName } from '@/lib/caseMeta'
import { ProvisionGraph } from '@/components/analytics/ProvisionGraph'
import { DonutChart, HBarChart, SearchActivityChart, TimelineChart, type DonutSlice } from '@/components/analytics/Charts'
import {
  NEUTRAL,
  OUTCOME_COLORS,
  SERIES,
  buildSearchSeries,
  buildTimeline,
  fmt,
  formatLatency,
  plural,
} from '@/components/analytics/chartData'
import { INSIGHTS_KEY } from '@/lib/caseCache'
import { cn } from '@/utils/cn'

type Status = 'loading' | 'error' | 'ready'
/** A section's status: the whole request, or that section alone, can fail. */
type StatusOf = (section: InsightSection) => Status

export default function AnalyticsPage() {
  const query = useQuery({
    queryKey: INSIGHTS_KEY,
    queryFn: analyticsApi.insights,
    staleTime: 60_000,
  })
  const failed = new Set(query.data?.errors ?? [])
  const statusOf: StatusOf = (section) =>
    query.isLoading ? 'loading' : query.isError || !query.data || failed.has(section) ? 'error' : 'ready'
  const retry = () => void query.refetch()

  return (
    // pb-24 keeps the last row clear of the floating chat button.
    <div className="p-4 sm:p-6 md:p-8 pb-24 md:pb-24 max-w-7xl mx-auto space-y-6">
      <PageHeader
        eyebrow="Insights"
        title="Analytics"
        description="What your indexed judgments cover, how they connect, and how research on ChronoLegal is performing. Every chart can be switched to a table."
      />

      <Kpis data={query.data} status={statusOf('summary')} retry={retry} />
      <Corpus data={query.data} statusOf={statusOf} retry={retry} />
      <Research data={query.data} status={statusOf('research')} retry={retry} />
      {failed.has('system') ? (
        <ErrorState variant="banner" description="Couldn’t load the System figures." onRetry={retry} />
      ) : (
        query.data?.system && <SystemSection system={query.data.system} />
      )}
    </div>
  )
}

// ─── KPI row ─────────────────────────────────────────────────────────────────

function Kpis({ data: all, status, retry }: { data?: AnalyticsInsights; status: Status; retry: () => void }) {
  const loading = status === 'loading'
  const data = status === 'ready' ? all : undefined
  const trends = useMemo(() => data?.case_trends ?? [], [data])
  const years =
    data?.year_from == null ? '—' : data.year_from === data.year_to ? `${data.year_from}` : `${data.year_from}–${data.year_to}`
  const withoutCourt = data?.cases_without_court ?? 0
  const withoutDate = data?.cases_without_date ?? 0
  return (
    <section aria-label="Key figures" className="space-y-3">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
      <KpiCard
        loading={loading}
        icon={BookOpen}
        tint="brass"
        label="Judgments"
        value={data?.total_cases != null ? fmt(data.total_cases) : '—'}
        context="In the knowledge base"
      />
      <KpiCard
        loading={loading}
        icon={Landmark}
        tint="teal"
        label="Courts"
        value={data?.courts_count != null ? fmt(data.courts_count) : '—'}
        context={withoutCourt > 0 ? `${fmt(withoutCourt)} without a recorded court` : 'Distinct courts'}
      />
      <KpiCard
        loading={loading}
        icon={CalendarRange}
        tint="navy"
        label="Years covered"
        value={years}
        context={
          withoutDate > 0
            ? `${fmt(withoutDate)} undated`
            : trends.length
              ? plural(trends.length, 'distinct year')
              : data
                ? 'No judgment dates yet'
                : 'Distinct years'
        }
      />
      <KpiCard
        loading={loading}
        icon={Scale}
        label="Statutes referenced"
        value={data?.statutes_referenced != null ? fmt(data.statutes_referenced) : '—'}
        context="Distinct Acts and Codes applied"
      />
      </div>
      {status === 'error' && (
        <ErrorState variant="banner" description="Couldn’t load the key figures." onRetry={retry} />
      )}
    </section>
  )
}

// ─── Corpus charts ───────────────────────────────────────────────────────────

function Corpus({ data, statusOf, retry }: { data?: AnalyticsInsights; statusOf: StatusOf; retry: () => void }) {
  const navigate = useNavigate()
  const search = (q: string) => navigate(`/search?q=${encodeURIComponent(q)}`)
  // Outcome counts cover every judgment, so they stand in for the total if
  // the summary section failed.
  const total = data?.total_cases ?? (data?.outcomes ?? []).reduce((n, o) => n + o.count, 0)
  const timeline = useMemo(() => buildTimeline(data?.case_trends ?? []), [data])
  const topActs = data?.top_acts ?? []
  const topArticles = data?.top_articles ?? []
  const withoutCourt = data?.cases_without_court ?? 0
  const withoutDate = data?.cases_without_date ?? 0
  const graph = data?.provision_graph
  const caseNodes = graph?.nodes.filter((n) => n.type === 'case').length ?? 0
  const graphTable = useMemo(() => {
    if (!graph) return undefined
    const byId = new Map(graph.nodes.map((n) => [n.id, n]))
    const rows = graph.nodes
      .filter((n) => n.type !== 'case')
      .map((n) => {
        const citing = graph.links
          .filter((l) => l.target === n.id)
          .map((l) => byId.get(l.source))
          .filter((c): c is NonNullable<typeof c> => !!c && c.type === 'case')
          .map((c) => displayCaseName(c.label))
        return { name: n.label, citing, shared: n.shared }
      })
      .sort((a, b) => b.citing.length - a.citing.length || a.name.localeCompare(b.name))
    return {
      columns: ['Provision', 'Judgments', 'Cited by'],
      numeric: [1],
      rows: rows.map((r) => [r.shared ? `${r.name} (shared)` : r.name, r.citing.length, r.citing.join('; ')]),
    }
  }, [graph])

  const courtSlices: DonutSlice[] = useMemo(() => {
    if (!data?.top_courts) return []
    // Up to four courts keep their own colour; the rest fold into "Other courts".
    const named: DonutSlice[] = data.top_courts.slice(0, 4).map((c, i) => ({
      name: c.court, count: c.count, percentage: c.percentage, color: SERIES[i],
    }))
    const rest = data.top_courts.slice(4).reduce((s, c) => s + c.count, 0)
    const out = [...named]
    if (rest && total) out.push({ name: 'Other courts', count: rest, percentage: (rest / total) * 100, color: NEUTRAL })
    if (withoutCourt && total)
      out.push({
        name: 'Court not recorded',
        count: withoutCourt,
        percentage: (withoutCourt / total) * 100,
        color: 'hsl(var(--muted))',
      })
    return out
  }, [data, total, withoutCourt])

  const outcomeSlices: DonutSlice[] = (data?.outcomes ?? []).map((o) => ({
    name: o.category, count: o.count, percentage: o.percentage, color: OUTCOME_COLORS[o.category] ?? NEUTRAL,
  }))

  const concepts = data?.top_concepts ?? []
  const showConcepts = statusOf('concepts') !== 'ready' || concepts.length > 0
  const yearWord = timeline.mode === 'decade' ? 'decade' : 'year'
  // A timeline with only a few bars takes half the row (next to Outcomes) so
  // it is never a wide, mostly empty axis; the cards below fill the grid.
  const wideTimeline = timeline.buckets.length > 6

  return (
    <>
      <ChartCard
        title="Provision overlap"
        subtitle="Judgments linked by the constitutional articles and statutory provisions they cite. Shared provisions are gold."
        status={statusOf('provision_graph')}
        onRetry={retry}
        empty={!graph || caseNodes === 0}
        emptyMessage="No articles or provisions have been extracted yet. Upload more judgments to see how they connect."
        skeletonHeight="h-72"
        table={graphTable}
        action={
          graph && graph.shared.length > 0 ? (
            <span className="hidden sm:inline-flex shrink-0 items-center rounded-full border border-border bg-surface-sunken px-2.5 py-1 text-xs font-medium text-foreground">
              {plural(graph.shared.length, 'shared provision')}
            </span>
          ) : undefined
        }
      >
        {graph && <ProvisionGraph graph={graph} />}
      </ChartCard>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <ChartCard
          title="Timeline"
          subtitle={timeline.mode === 'decade' ? 'Judgments delivered per decade.' : 'Judgments delivered per year.'}
          status={statusOf('timeline')}
          onRetry={retry}
          empty={timeline.buckets.length === 0}
          emptyMessage="No judgment dates have been recorded yet. Upload more judgments to see trends."
          summary={timeline.buckets
            .filter((b) => b.count > 0)
            .map((b) => `${b.title}: ${plural(b.count, 'judgment')}`)
            .join('; ')}
          className={wideTimeline ? 'lg:col-span-2' : undefined}
          table={{
            columns: [timeline.mode === 'decade' ? 'Decade' : 'Year', 'Judgments'],
            numeric: [1],
            rows: timeline.buckets.map((b) => [b.title, b.count]),
          }}
          action={
            withoutDate > 0 ? (
              <span className="text-xs text-muted-foreground shrink-0">{fmt(withoutDate)} undated</span>
            ) : undefined
          }
        >
          <TimelineChart timeline={timeline} compact={!wideTimeline} />
          {timeline.buckets.length > 0 && timeline.buckets.length < 4 && (
            <p className="text-xs text-muted-foreground mt-2">
              {plural(timeline.buckets.filter((b) => b.count > 0).length, yearWord)} with judgments so far. Upload more
              judgments to see trends over time.
            </p>
          )}
        </ChartCard>

        <ChartCard
          title="Outcomes"
          subtitle="How each judgment was disposed of."
          status={statusOf('outcomes')}
          onRetry={retry}
          empty={outcomeSlices.length === 0}
          emptyMessage="No judgments yet. Upload judgments to see their outcomes."
          summary={outcomeSlices.map((s) => `${s.name}: ${plural(s.count, 'judgment')}, ${s.percentage.toFixed(0)}%`).join('; ')}
          table={{
            columns: ['Outcome', 'Judgments', 'Share'],
            numeric: [1, 2],
            rows: outcomeSlices.map((s) => [s.name, s.count, `${s.percentage.toFixed(0)}%`]),
          }}
        >
          <DonutChart slices={outcomeSlices} centerLabel={total === 1 ? 'judgment' : 'judgments'} />
        </ChartCard>

        <ChartCard
          title="Courts"
          subtitle="Where the indexed judgments come from."
          status={statusOf('courts')}
          onRetry={retry}
          empty={courtSlices.length === 0}
          emptyMessage="No court information yet. Upload more judgments to see the court mix."
          summary={courtSlices.map((s) => `${s.name}: ${plural(s.count, 'judgment')}, ${s.percentage.toFixed(0)}%`).join('; ')}
          table={{
            columns: ['Court', 'Judgments', 'Share'],
            numeric: [1, 2],
            rows: courtSlices.map((s) => [s.name, s.count, `${s.percentage.toFixed(0)}%`]),
          }}
        >
          <DonutChart slices={courtSlices} centerLabel={total === 1 ? 'judgment' : 'judgments'} />
        </ChartCard>

        <ChartCard
          title="Most-referenced statutes"
          subtitle="Share of judgments applying each Act or Code."
          status={statusOf('statutes')}
          onRetry={retry}
          empty={topActs.length === 0}
          emptyMessage="No statutes have been extracted yet. Upload more judgments to see which laws they apply."
          summary={topActs.map((a) => `${a.name}: ${a.count} of ${total}`).join('; ')}
          table={{
            columns: ['Act or Code', 'Judgments', 'Of all'],
            numeric: [1, 2],
            rows: topActs.map((a) => [a.name, a.count, total ? `${Math.round((a.count / total) * 100)}%` : '—']),
          }}
        >
          <HBarChart items={topActs.slice(0, 8)} total={total} />
        </ChartCard>

        <ChartCard
          title="Constitutional articles"
          subtitle="Share of judgments citing each Article. Click a bar to search."
          status={statusOf('concepts')}
          onRetry={retry}
          empty={topArticles.length === 0}
          emptyMessage="No constitutional articles have been extracted yet."
          summary={topArticles.map((a) => `${a.name}: ${a.count} of ${total}`).join('; ')}
          table={{
            columns: ['Article', 'Judgments', 'Of all'],
            numeric: [1, 2],
            rows: topArticles.map((a) => [a.name, a.count, total ? `${Math.round((a.count / total) * 100)}%` : '—']),
          }}
          className={!wideTimeline && !showConcepts ? 'lg:col-span-2' : undefined}
        >
          <HBarChart items={topArticles.slice(0, 8)} total={total} onSelect={search} />
        </ChartCard>

        {showConcepts && (
          <ChartCard
            title="Top legal concepts"
            subtitle="Articles and provisions cited most often. Click one to search for it."
            status={statusOf('concepts')}
            onRetry={retry}
            className={wideTimeline ? 'lg:col-span-2' : undefined}
            skeletonHeight="h-20"
          >
            <ConceptChips concepts={concepts.slice(0, 16)} total={total} onSelect={search} />
          </ChartCard>
        )}
      </div>
    </>
  )
}

function ConceptChips({
  concepts,
  total,
  onSelect,
}: {
  concepts: NonNullable<AnalyticsInsights['top_concepts']>
  total: number
  onSelect: (q: string) => void
}) {
  const max = Math.max(...concepts.map((c) => c.count), 1)
  return (
    <ul className="flex flex-wrap gap-2" aria-label="Top legal concepts">
      {concepts.map((c) => {
        const top = c.count === max && max > 1
        return (
          <li key={c.name}>
            <button
              type="button"
              onClick={() => onSelect(c.name)}
              title={`${c.name}: cited in ${c.count} of ${plural(total, 'judgment')}. Click to search.`}
              aria-label={`Search for ${c.name}, cited in ${c.count} of ${plural(total, 'judgment')}`}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-foreground transition-colors',
                'hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                top ? 'border-interactive/40 bg-interactive/[0.06] text-[13px] font-medium' : 'border-border bg-card text-xs',
              )}
            >
              {c.name}
              <span className="text-[11px] text-muted-foreground tabular-nums">{c.count}</span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

// ─── Research activity ───────────────────────────────────────────────────────

function Research({ data, status, retry }: { data?: AnalyticsInsights; status: Status; retry: () => void }) {
  const navigate = useNavigate()
  const r = data?.research
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }) // YYYY-MM-DD, IST like the backend
  const points = useMemo(() => buildSearchSeries(r?.by_day ?? [], today), [r, today])
  const topics = r?.my_top_queries ?? []
  const maxTopic = Math.max(...topics.map((t) => t.count), 1)

  return (
    <section aria-labelledby="research-heading" className="space-y-3 pt-2">
      <div>
        <h2 id="research-heading" className="text-lg font-semibold text-foreground">
          Research activity
        </h2>
        <p className="text-xs text-muted-foreground mt-0.5">How Case Search is being used and how fast it answers.</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <ChartCard
          title="Searches over time"
          subtitle="All users, last 12 months."
          status={status}
          onRetry={retry}
          empty={points.length === 0}
          emptyMessage="No searches yet. Run a few searches from Case Search to see activity here."
          className="lg:col-span-2"
          table={{
            columns: ['Period', 'Searches', 'Average response'],
            numeric: [1, 2],
            rows: points.filter((p) => p.count > 0).map((p) => [p.title, p.count, formatLatency(p.avgLatencyMs)]),
          }}
          summary={
            r ? `${plural(r.total_searches, 'search', 'searches')} in total. ${points.filter((p) => p.count).map((p) => `${p.title}: ${p.count}`).join('; ')}` : undefined
          }
        >
          <SearchActivityChart points={points} />
        </ChartCard>

        <ChartCard title="Response time" subtitle="Case Search, end to end." status={status} onRetry={retry} skeletonHeight="h-40"
          empty={!r || r.avg_latency_ms == null}
          emptyMessage="Response times appear after the first search."
        >
          {r && (
            <div className="grid grid-cols-2 lg:grid-cols-1 gap-4">
              <Metric icon={Timer} label="Average" value={formatLatency(r.avg_latency_ms)} />
              <Metric icon={Gauge} label="95th percentile" value={formatLatency(r.p95_latency_ms)} hint="95% of searches answer faster" />
              <Metric icon={Search} label="Total searches" value={fmt(r.total_searches)} />
            </div>
          )}
        </ChartCard>

        <ChartCard
          title="Your frequent searches"
          subtitle="Your own most repeated queries. Click one to run it again."
          status={status}
          onRetry={retry}
          empty={topics.length === 0}
          emptyMessage="You haven’t searched yet. Your most frequent topics will appear here."
          className="lg:col-span-3"
          skeletonHeight="h-32"
        >
          <ul className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-3">
            {topics.map((t) => (
              <li key={t.name}>
                <button
                  type="button"
                  onClick={() => navigate(`/search?q=${encodeURIComponent(t.name)}`)}
                  className="group w-full text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
                  aria-label={`Search again: ${t.name}, searched ${plural(t.count, 'time')}`}
                >
                  <span className="flex items-baseline justify-between gap-3 mb-1">
                    <span className="text-sm text-foreground truncate group-hover:underline">{t.name}</span>
                    <span className="text-xs text-muted-foreground tabular-nums shrink-0">{plural(t.count, 'time')}</span>
                  </span>
                  <span className="block h-1.5 rounded-full bg-muted overflow-hidden" aria-hidden="true">
                    <span
                      className="block h-full rounded-full"
                      style={{ width: `${(t.count / maxTopic) * 100}%`, backgroundColor: SERIES[0] }}
                    />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </ChartCard>
      </div>
    </section>
  )
}

function Metric({ icon: Icon, label, value, hint }: { icon: React.ElementType; label: string; value: string; hint?: string }) {
  return (
    <div className="flex items-start gap-3">
      <div className="w-8 h-8 rounded-lg bg-accent flex items-center justify-center shrink-0">
        <Icon className="w-4 h-4 text-interactive-ink" aria-hidden="true" />
      </div>
      <div className="min-w-0">
        {/* Plain text, not dt/dd: the icon column made the definition list invalid (axe). */}
        <p className="text-[11px] text-muted-foreground uppercase tracking-wider">{label}</p>
        <p className="text-xl font-semibold text-foreground tabular-nums leading-tight">{value}</p>
        {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
      </div>
    </div>
  )
}

// ─── System (admins only; the backend sends `system` only to admins) ─────────

function SystemSection({ system }: { system: NonNullable<AnalyticsInsights['system']> }) {
  const rate = system.rewrite_timeout_rate
  return (
    <section aria-labelledby="system-heading" className="rounded-xl border border-dashed border-border bg-muted/30 p-4 sm:p-5">
      <div className="flex items-center gap-2 mb-4">
        <ServerCog className="w-4 h-4 text-muted-foreground" aria-hidden="true" />
        <h2 id="system-heading" className="text-sm font-semibold text-foreground">
          System
        </h2>
        <span className="text-[11px] rounded-full bg-card border border-border px-2 py-0.5 text-muted-foreground">Admin only</span>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Metric icon={BookOpen} label="Indexed chunks" value={fmt(system.indexed_chunks)} hint="Searchable passages in the vector index" />
        <Metric icon={Users} label="Total users" value={fmt(system.total_users)} hint="Registered accounts" />
        <Metric
          icon={Timer}
          label="Rewrite-timeout rate"
          value={rate == null ? '—' : `${(rate * 100).toFixed(1)}%`}
          hint={
            system.rewrite_searches
              ? `${fmt(system.rewrite_timeouts)} of ${plural(system.rewrite_searches, 'search', 'searches')} since the backend started`
              : 'No searches since the backend started'
          }
        />
      </div>
    </section>
  )
}
