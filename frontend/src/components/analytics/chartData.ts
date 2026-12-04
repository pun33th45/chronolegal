// Pure data shaping for the Analytics charts (unit-tested in chartData.test.ts).

import type { AnalyticsInsights, OutcomeCategory, ProvisionGraphNode } from '@/types'

// ─── Colour ──────────────────────────────────────────────────────────────────
// One bar colour everywhere; categorical slots are fixed per entity, in the
// brand order navy → gold → teal → brick, with a neutral gray for "Other".
// Values are theme tokens (styles/globals.css --chart-*), with separate light
// and dark steps, each validated with the dataviz palette checker.
// Gold is below 3:1 on white, so every chart also has text labels/legends and
// a table view.
export const BAR = 'var(--chart-1)'
export const SERIES = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)'] as const
export const NEUTRAL = 'var(--chart-neutral)'
export const OUTCOME_COLORS: Record<OutcomeCategory, string> = {
  Allowed: SERIES[0],
  'Partly allowed': SERIES[1],
  'Disposed with directions': SERIES[2],
  Dismissed: SERIES[3],
  Other: NEUTRAL,
}

export const fmt = (n: number) => n.toLocaleString('en-IN')
export const plural = (n: number, one: string, many = `${one}s`) => `${fmt(n)} ${n === 1 ? one : many}`

// ─── Timeline ────────────────────────────────────────────────────────────────

export type TimelineBucket = { label: string; count: number; title: string }
export type Timeline = { mode: 'year' | 'decade'; buckets: TimelineBucket[] }

/**
 * Judgments per year, chosen so the chart is never mostly empty:
 *  - a short span (≤ 12 years) shows every year, gaps included;
 *  - a long span with few distinct years shows only the years that have judgments;
 *  - otherwise years are grouped by decade (every decade in the range shown).
 */
export function buildTimeline(trends: NonNullable<AnalyticsInsights['case_trends']>): Timeline {
  if (trends.length === 0) return { mode: 'year', buckets: [] }
  const years = trends.map((t) => t.year)
  const first = Math.min(...years)
  const last = Math.max(...years)
  const byYear = new Map(trends.map((t) => [t.year, t.count]))
  const yearBucket = (y: number, count: number) => ({ label: String(y), count, title: String(y) })

  if (last - first <= 12) {
    return {
      mode: 'year',
      buckets: Array.from({ length: last - first + 1 }, (_, i) => yearBucket(first + i, byYear.get(first + i) ?? 0)),
    }
  }
  if (trends.length <= 12) {
    return { mode: 'year', buckets: [...trends].sort((a, b) => a.year - b.year).map((t) => yearBucket(t.year, t.count)) }
  }
  const buckets: TimelineBucket[] = []
  for (let d = Math.floor(first / 10) * 10; d <= last; d += 10) {
    const count = trends.filter((t) => t.year >= d && t.year < d + 10).reduce((s, t) => s + t.count, 0)
    buckets.push({ label: `${d}s`, count, title: `${d}–${d + 9}` })
  }
  return { mode: 'decade', buckets }
}

// ─── Research activity ──────────────────────────────────────────────────────

export type SearchPoint = { label: string; title: string; count: number; avgLatencyMs: number | null }

const DAY_MS = 86_400_000
const isoDay = (t: number) => new Date(t).toISOString().slice(0, 10)
const dayLabel = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' })

/**
 * Searches over time as a continuous series (zero-filled): daily for up to
 * ~6 weeks of history, weekly beyond. At least 14 days are shown so a single
 * day of activity still reads as a line, not a lone dot.
 */
export function buildSearchSeries(byDay: NonNullable<AnalyticsInsights['research']>['by_day'], today: string): SearchPoint[] {
  if (byDay.length === 0) return []
  const end = Date.parse(`${today}T00:00:00Z`)
  const firstData = Date.parse(`${byDay[0].day}T00:00:00Z`)
  const start = Math.min(firstData, end - 13 * DAY_MS)
  const map = new Map(byDay.map((d) => [d.day, d]))
  const days = Math.round((end - start) / DAY_MS) + 1
  const step = days > 45 ? 7 : 1
  const points: SearchPoint[] = []
  for (let t = start; t <= end; t += step * DAY_MS) {
    let count = 0
    let latencySum = 0
    let latencyN = 0
    for (let i = 0; i < step && t + i * DAY_MS <= end; i++) {
      const d = map.get(isoDay(t + i * DAY_MS))
      if (!d) continue
      count += d.count
      if (d.avg_latency_ms != null) {
        latencySum += d.avg_latency_ms * d.count
        latencyN += d.count
      }
    }
    const label = dayLabel(isoDay(t))
    points.push({
      label,
      title: step === 1 ? label : `Week of ${label}`,
      count,
      avgLatencyMs: latencyN ? latencySum / latencyN : null,
    })
  }
  return points
}

export function formatLatency(ms: number | null | undefined): string {
  if (ms == null) return '—'
  return ms >= 1000 ? `${(ms / 1000).toFixed(ms >= 10_000 ? 0 : 1)} s` : `${Math.round(ms)} ms`
}

// ─── Provision overlap graph layout ──────────────────────────────────────────

export type PlacedNode = ProvisionGraphNode & { x: number; y: number; degree: number }
export type GraphLayout = {
  cases: PlacedNode[]
  provisions: PlacedNode[]
  links: { source: PlacedNode; target: PlacedNode; shared: boolean }[]
  height: number
}

/**
 * Two-column (bipartite) layout: judgments on the left, provisions on the
 * right, provisions ordered shared-first and then by the average position of
 * the judgments citing them (fewer crossings). Coordinates are in a
 * 0..1 horizontal space × pixel rows; the component maps x to its width.
 */
export function layoutGraph(graph: NonNullable<AnalyticsInsights['provision_graph']>, rowHeight = 30, pad = 22): GraphLayout {
  const cases = graph.nodes.filter((n) => n.type === 'case')
  const provs = graph.nodes.filter((n) => n.type !== 'case')
  const caseIndex = new Map(cases.map((c, i) => [c.id, i]))
  const neighbours = new Map<string, string[]>()
  for (const l of graph.links) {
    neighbours.set(l.source, [...(neighbours.get(l.source) ?? []), l.target])
    neighbours.set(l.target, [...(neighbours.get(l.target) ?? []), l.source])
  }
  const bary = (id: string) => {
    const idx = (neighbours.get(id) ?? []).map((c) => caseIndex.get(c) ?? 0)
    return idx.length ? idx.reduce((a, b) => a + b, 0) / idx.length : 0
  }
  const orderedProvs = [...provs].sort(
    (a, b) => Number(b.shared) - Number(a.shared) || bary(a.id) - bary(b.id) || (b.count ?? 0) - (a.count ?? 0),
  )

  const rows = Math.max(orderedProvs.length, cases.length * 2, 3)
  const height = pad * 2 + (rows - 1) * rowHeight
  const spread = (i: number, n: number) => (n <= 1 ? height / 2 : pad + (i * (height - pad * 2)) / (n - 1))

  // Judgments sit evenly over the full height (shared provisions are at the
  // top, so a 2-judgment corpus fans out to them from both sides).
  const placedCases: PlacedNode[] = cases.map((c, i) => ({
    ...c, x: 0, y: spread(i, cases.length), degree: neighbours.get(c.id)?.length ?? 0,
  }))
  const placedProvs: PlacedNode[] = orderedProvs.map((p, i) => ({
    ...p, x: 1, y: spread(i, orderedProvs.length), degree: neighbours.get(p.id)?.length ?? 0,
  }))
  const byId = new Map([...placedCases, ...placedProvs].map((n) => [n.id, n]))
  const links = graph.links
    .map((l) => ({ source: byId.get(l.source)!, target: byId.get(l.target)! }))
    .filter((l) => l.source && l.target)
    .map((l) => ({ ...l, shared: l.target.shared }))
  return { cases: placedCases, provisions: placedProvs, links, height }
}

/** Plain-language summary of the overlap graph for screen readers. */
export function describeGraph(graph: NonNullable<AnalyticsInsights['provision_graph']>, caseName: (n: ProvisionGraphNode) => string): string {
  const cases = graph.nodes.filter((n) => n.type === 'case')
  const provs = graph.nodes.filter((n) => n.type !== 'case')
  const parts = [`${plural(cases.length, 'judgment')} linked through ${plural(provs.length, 'provision')}.`]
  for (const s of graph.shared) {
    const citing = graph.links
      .filter((l) => l.target === `prov:${s.name}`)
      .map((l) => cases.find((c) => c.id === l.source))
      .filter((c): c is ProvisionGraphNode => !!c)
      .map(caseName)
    parts.push(`${s.name} is cited by ${citing.join(' and ')}.`)
  }
  if (graph.shared.length === 0 && cases.length > 1) parts.push('No provision is shared between judgments yet.')
  return parts.join(' ')
}
