import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, GitBranch } from 'lucide-react'
import { temporalApi } from '@/services/api'
import { displayCaseName } from '@/lib/caseMeta'
import { CATEGORIES, categoryColor, categoryOf, eventTitle, formatDateLabel, parseEventDate, spanSummary } from '@/features/temporal/eventModel'
import type { LegalCaseSummary } from '@/types'

const W = 560
const H = 92
const PAD = 14
const AXIS_Y = 58

/**
 * A static picture of one real judgment's extracted timeline: each dated event
 * is a dot on a time axis, coloured by category. The graph comes from the
 * rules-based extractor (GET /temporal/{id}/graph, no language model).
 */
export function TimelineSpotlight({ kase, loading = false }: { kase: LegalCaseSummary | undefined; loading?: boolean }) {
  const graph = useQuery({
    queryKey: ['temporal-graph', kase?.case_id],
    queryFn: () => temporalApi.graph(kase!.case_id),
    enabled: !!kase,
    staleTime: 10 * 60_000,
    retry: false,
  })

  const plot = useMemo(() => {
    const events = (graph.data?.events ?? [])
      .map((e) => ({ e, d: parseEventDate(e.event_date) }))
      .filter((x): x is { e: (typeof x)['e']; d: NonNullable<(typeof x)['d']> } => !!x.d)
      .sort((a, b) => a.d.start - b.d.start)
    if (events.length < 2) return null
    const t0 = events[0].d.start
    const t1 = Math.max(events[events.length - 1].d.start, t0 + 1)
    const x = (t: number) => PAD + ((t - t0) / (t1 - t0)) * (W - 2 * PAD)
    // Dots on the same spot stack upward instead of hiding each other.
    const seen = new Map<number, number>()
    const dots = events.map(({ e, d }) => {
      const cx = Math.round(x(d.start))
      const bucket = Math.round(cx / 8)
      const n = seen.get(bucket) ?? 0
      seen.set(bucket, n + 1)
      return { e, cx, cy: AXIS_Y - Math.min(n, 4) * 11, cat: categoryOf(e.event_type) }
    })
    const present = CATEGORIES.filter((c) => dots.some((d) => d.cat === c.key))
    return { dots, present, span: spanSummary(events.map(({ e }) => e)) }
  }, [graph.data])

  const name = kase ? displayCaseName(kase.case_name) : ''
  const href = kase ? `/cases/${kase.case_id}?tab=events` : '/knowledge-base'

  return (
    <section aria-labelledby="spotlight-heading" className="flex h-full flex-col rounded-2xl border border-border bg-card p-5 shadow-sm">
      <div className="flex items-start gap-3">
        <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-interactive/10 text-interactive-ink" aria-hidden="true">
          <GitBranch className="h-4 w-4" />
        </span>
        <div className="min-w-0 flex-1">
          <h2 id="spotlight-heading" className="eyebrow">Timeline spotlight</h2>
          <p className="truncate font-serif text-lg font-semibold text-foreground">
            {loading ? ' ' : name || 'No timeline yet'}
          </p>
          {plot?.span && (
            <p className="text-xs text-muted-foreground">
              {plot.dots.length} dated events · {plot.span.from} – {plot.span.to}
            </p>
          )}
        </div>
      </div>

      <div className="mt-4 flex-1">
        {loading || (kase && graph.isLoading) ? (
          <div className="h-[92px] animate-pulse rounded-lg bg-surface-sunken" aria-label="Loading timeline" role="status" />
        ) : !kase ? (
          <p className="text-sm text-muted-foreground">Once a judgment is indexed, its dated events appear here on a timeline.</p>
        ) : graph.isError ? (
          <p className="text-sm text-muted-foreground">This judgment’s events couldn’t be loaded. Its timeline is on the judgment page.</p>
        ) : !plot ? (
          <p className="text-sm text-muted-foreground">Not enough dated events in this judgment to draw a timeline.</p>
        ) : (
          <>
            <svg
              viewBox={`0 0 ${W} ${H}`}
              className="h-auto w-full"
              role="img"
              aria-label={`Timeline of ${plot.dots.length} dated events${plot.span ? ` from ${plot.span.from} to ${plot.span.to}` : ''}`}
            >
              <line x1={PAD} x2={W - PAD} y1={AXIS_Y + 10} y2={AXIS_Y + 10} stroke="hsl(var(--border))" strokeWidth={1} />
              {plot.dots.map(({ e, cx, cy, cat }) => (
                <circle key={e.event_id} cx={cx} cy={cy} r={5} fill={categoryColor(cat)} stroke="hsl(var(--card))" strokeWidth={2}>
                  <title>{`${eventTitle(e)} — ${formatDateLabel(e.event_date)}`}</title>
                </circle>
              ))}
              {plot.span && plot.span.from === plot.span.to && (
                <text x={W / 2} y={H - 4} textAnchor="middle" className="fill-muted-foreground text-[11px]">{plot.span.from}</text>
              )}
              {plot.span && plot.span.from !== plot.span.to && (
                <>
                  <text x={PAD} y={H - 4} className="fill-muted-foreground text-[11px]">{plot.span.from}</text>
                  <text x={W - PAD} y={H - 4} textAnchor="end" className="fill-muted-foreground text-[11px]">{plot.span.to}</text>
                </>
              )}
            </svg>
            <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Event categories">
              {plot.present.map((c) => (
                <li key={c.key} className="flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full" style={{ background: categoryColor(c.key) }} aria-hidden="true" />
                  {c.label}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>

      {kase && (
        <Link to={href} className="link mt-4 inline-flex items-center gap-1 self-start text-sm font-medium">
          Explore timeline <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="sr-only">of {name}</span>
        </Link>
      )}
    </section>
  )
}
