import type { LegalEvent, TemporalRelation } from '@/types'
import { CATEGORIES, categoryOf, formatGap, parseEventDate, type EventCategory, type ParsedDate } from './eventModel'

/**
 * Pure layout model for the case timeline: where each event sits in time,
 * which lanes are needed, how close events collapse into clusters, which
 * long gaps get annotated, and which events go to the "undated" tray.
 * Nothing here invents a date: undated events are only put on the axis when
 * the judgment's own wording ties them to a dated event, and are marked so.
 */

export type ScaleMode = 'proportional' | 'compact'

export interface PlacedEvent {
  event: LegalEvent
  category: EventCategory
  /** Start of the stated interval (ms, UTC). For cue-placed events: the antecedent's. */
  t: number
  /** End of the stated interval (same as t for exact days). */
  tEnd: number
  date: ParsedDate | null
  /** Placed on the axis by an ordering cue in the text, not by a stated date. */
  placedBy: { antecedent: LegalEvent; relation: string; cue: string } | null
}

export interface TimelineModel {
  placed: PlacedEvent[]
  undated: LegalEvent[]
  lanes: EventCategory[]
  /** Distinct start times in order: the anchors of the compact scale. */
  anchors: number[]
  min: number
  max: number
}

/** Exact sort key for a stored date (start of its interval), or null. */
export function sortKey(e: Pick<LegalEvent, 'event_date'>): string | null {
  if (!e.event_date) return null
  const start = e.event_date.split('/')[0]
  if (/^\d{4}$/.test(start)) return `${start}-01-01`
  if (/^\d{4}-\d{2}$/.test(start)) return `${start}-01`
  return start
}

/** Chronological order: dated first by start date, then by position in the judgment. */
export function compareEvents(a: LegalEvent, b: LegalEvent): number {
  const ka = sortKey(a)
  const kb = sortKey(b)
  if (ka && kb && ka !== kb) return ka < kb ? -1 : 1
  if (ka && !kb) return -1
  if (!ka && kb) return 1
  return a.doc_position - b.doc_position
}

export function buildTimeline(events: LegalEvent[]): TimelineModel {
  const byId = new Map(events.map((e) => [e.event_id, e]))
  const placed: PlacedEvent[] = []
  const dated = new Map<string, PlacedEvent>()
  for (const e of events) {
    const d = parseEventDate(e.event_date)
    if (!d) continue
    const p: PlacedEvent = { event: e, category: categoryOf(e.event_type), t: d.start, tEnd: d.end, date: d, placedBy: null }
    placed.push(p)
    dated.set(e.event_id, p)
  }
  // Undated events whose ordering cue names a dated event sit at that event's
  // time (resolved in up to three passes for chains); the rest go to the tray.
  let pending = events.filter((e) => !dated.has(e.event_id))
  for (let pass = 0; pass < 3 && pending.length; pass++) {
    const next: LegalEvent[] = []
    for (const e of pending) {
      const anteId = e.cue?.antecedent
      const ante = anteId ? dated.get(anteId) : undefined
      if (ante && e.cue) {
        const p: PlacedEvent = {
          event: e, category: categoryOf(e.event_type), t: ante.t, tEnd: ante.t, date: null,
          placedBy: { antecedent: byId.get(anteId!)!, relation: e.cue.relation, cue: e.cue.text },
        }
        placed.push(p)
        dated.set(e.event_id, p)
      } else next.push(e)
    }
    pending = next
  }
  placed.sort((a, b) => a.t - b.t || a.event.doc_position - b.event.doc_position)
  const present = new Set(placed.map((p) => p.category))
  const anchors = Array.from(new Set(placed.map((p) => p.t))).sort((a, b) => a - b)
  const [min, max] = paddedDomain(anchors[0] ?? 0, Math.max(anchors[anchors.length - 1] ?? 0, ...placed.map((p) => p.tEnd)))
  return {
    placed,
    undated: pending.sort((a, b) => a.doc_position - b.doc_position),
    lanes: CATEGORIES.map((c) => c.key).filter((k) => present.has(k)),
    anchors,
    min,
    max,
  }
}

/**
 * The axis covers whole calendar periods around the case: from 1 January of
 * the first event's year to the end of the last event's year (whole months
 * for a case shorter than two years). Without this the axis started and ended
 * exactly at the first and last event, so with year ticks every two years the
 * first and last years (Rudul Sah: 1967 and 1983) had no label.
 */
export function paddedDomain(first: number, last: number): [number, number] {
  if (!(last > first)) return [first, last]
  const a = new Date(first)
  const b = new Date(last)
  if (last - first >= 2 * YEAR) return [Date.UTC(a.getUTCFullYear(), 0, 1), Date.UTC(b.getUTCFullYear() + 1, 0, 1) - 1]
  return [Date.UTC(a.getUTCFullYear(), a.getUTCMonth(), 1), Date.UTC(b.getUTCFullYear(), b.getUTCMonth() + 1, 1) - 1]
}

// ─── Scales ─────────────────────────────────────────────────────────────────

export interface TimeScale {
  /** Time (ms) -> base x in [0, width]. */
  x: (t: number) => number
  /** Base x -> time (inverse, for ticks and the minimap). */
  t: (x: number) => number
  mode: ScaleMode
}

/**
 * proportional: distance = elapsed time. compact: every distinct date gets an
 * equal step (long gaps are annotated instead of drawn), piecewise-linear in
 * between so ranges still have a length.
 */
export function makeScale(model: Pick<TimelineModel, 'anchors' | 'min' | 'max'>, mode: ScaleMode, width: number): TimeScale {
  const { anchors } = model
  const lo = model.min
  const hi = Math.max(model.max, anchors[anchors.length - 1] ?? lo)
  if (mode === 'proportional' || anchors.length < 2) {
    const span = hi - lo || 1
    const pad = anchors.length < 2 ? width / 2 : 0
    return {
      mode,
      x: (t) => (anchors.length < 2 ? pad : ((t - lo) / span) * width),
      t: (x) => lo + (x / width) * span,
    }
  }
  const xs = anchors.map((_, i) => (i / (anchors.length - 1)) * width)
  const ts = anchors
  const interp = (v: number, from: number[], to: number[]) => {
    if (v <= from[0]) return to[0]
    if (v >= from[from.length - 1]) return to[to.length - 1]
    let a = 0
    let b = from.length - 1
    while (b - a > 1) {
      const m = (a + b) >> 1
      if (from[m] <= v) a = m
      else b = m
    }
    const f = (v - from[a]) / (from[b] - from[a] || 1)
    return to[a] + f * (to[b] - to[a])
  }
  return { mode, x: (t) => interp(t, ts, xs), t: (x) => interp(x, xs, ts) }
}

// ─── Axis ticks ─────────────────────────────────────────────────────────────

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const YEAR = 365.2425 * 86_400_000

export interface Tick {
  t: number
  label: string
  major: boolean
}

/**
 * Calendar ticks for the visible time window, at least ~minPx apart. Year
 * ticks are counted from `originYear` (the first year of the case), so the
 * first year is labelled and labels do not jump while panning; the last full
 * year in the window is labelled too when there is room.
 */
export function timeTicks(t0: number, t1: number, pxPerMs: number, minPx = 72, originYear?: number): Tick[] {
  if (!(t1 > t0) || !(pxPerMs > 0)) return []
  const yearPx = YEAR * pxPerMs
  const out: Tick[] = []
  if (yearPx >= minPx * 2) {
    // Month ticks: step 1, 3 or 6 months.
    const step = [1, 3, 6].find((s) => (yearPx / 12) * s >= minPx) ?? 12
    const d0 = new Date(t0)
    let y = d0.getUTCFullYear()
    let m = Math.floor(d0.getUTCMonth() / step) * step
    for (let guard = 0; guard < 500; guard++) {
      const t = Date.UTC(y, m, 1)
      if (t > t1) break
      if (t >= t0) out.push({ t, label: m === 0 ? String(y) : MONTHS[m], major: m === 0 })
      m += step
      if (m >= 12) { m -= 12; y += 1 }
    }
    return out
  }
  const step = [1, 2, 5, 10, 20, 25, 50, 100].find((s) => s * yearPx >= minPx) ?? 100
  const first = new Date(t0).getUTCFullYear()
  const origin = originYear ?? 0
  const y0 = origin + Math.ceil((first - origin) / step) * step
  for (let y = y0; ; y += step) {
    const t = Date.UTC(y, 0, 1)
    if (t > t1) break
    if (t >= t0) out.push({ t, label: String(y), major: (y - origin) % (step * 5) === 0 })
  }
  // The last year whose 1 January is inside the window, if the step skipped it and there is room.
  const lastYear = new Date(t1).getUTCFullYear()
  const lastT = Date.UTC(lastYear, 0, 1)
  const prev = out[out.length - 1]
  if (originYear !== undefined && lastT >= t0 && lastT <= t1 && prev?.t !== lastT) {
    // Too close to the previous label: the case's last year matters more than an
    // intermediate step, so it takes that label's place (never the first one's).
    if (prev && (lastT - prev.t) * pxPerMs < minPx * 0.6 && out.length > 1) out.pop()
    const before = out[out.length - 1]
    if (!before || (lastT - before.t) * pxPerMs >= minPx * 0.6) out.push({ t: lastT, label: String(lastYear), major: false })
  }
  return out
}

// ─── Clusters ───────────────────────────────────────────────────────────────

export interface Cluster {
  lane: EventCategory
  items: PlacedEvent[]
  /** Screen x of the cluster's mark (mean of its members). */
  x: number
}

/**
 * Within each lane, events closer than minGap px merge into one cluster mark
 * ("+3"); a single-member cluster is just the event.
 */
export function clusterLane(items: { p: PlacedEvent; x: number }[], minGap: number): Cluster[] {
  const sorted = [...items].sort((a, b) => a.x - b.x)
  const out: Cluster[] = []
  let cur: { p: PlacedEvent; x: number }[] = []
  const flush = () => {
    if (!cur.length) return
    out.push({ lane: cur[0].p.category, items: cur.map((c) => c.p), x: cur.reduce((s, c) => s + c.x, 0) / cur.length })
    cur = []
  }
  for (const it of sorted) {
    if (cur.length && it.x - cur[cur.length - 1].x >= minGap) flush()
    cur.push(it)
  }
  flush()
  return out
}

// ─── Gaps ───────────────────────────────────────────────────────────────────

export interface Gap {
  from: PlacedEvent
  to: PlacedEvent
  label: string
  ms: number
}

/**
 * Long silences between consecutive dated events of this case ("≈ 14 yr 4
 * mo"), largest first. Only stated dates count; cue-placed events don't.
 */
export function longGaps(placed: PlacedEvent[], minMs = YEAR): Gap[] {
  const dated = placed.filter((p) => p.date && p.event.narrative_scope === 'this_case')
  const out: Gap[] = []
  for (let i = 1; i < dated.length; i++) {
    const a = dated[i - 1]
    const b = dated[i]
    const ms = b.t - a.t
    if (ms < minMs) continue
    const label = formatGap(a.date!, b.date!)
    if (label) out.push({ from: a, to: b, label, ms })
  }
  return out.sort((a, b) => b.ms - a.ms)
}

// ─── Relations ──────────────────────────────────────────────────────────────

/** Relations touching an event, with the other end, for the detail drawer. */
export function relationsOf(eventId: string, relations: TemporalRelation[]) {
  return relations.filter((r) => r.source === eventId || r.target === eventId)
}

/**
 * Plain-language reading of "A REL B" from A's side:
 * "before", "after", "at the same time as", "during", "includes", "overlaps".
 */
export const RELATION_WORDS: Record<string, string> = {
  BEFORE: 'before',
  AFTER: 'after',
  SIMULTANEOUS: 'at the same time as',
  INCLUDES: 'includes',
  DURING: 'during',
  OVERLAP: 'overlaps',
}
const INVERSE: Record<string, string> = {
  BEFORE: 'AFTER', AFTER: 'BEFORE', SIMULTANEOUS: 'SIMULTANEOUS', INCLUDES: 'DURING', DURING: 'INCLUDES', OVERLAP: 'OVERLAP',
}
/** The relation read from `eventId`'s side, and the other event's id. */
export function relationFrom(eventId: string, r: TemporalRelation): { relation: string; other: string } {
  return r.source === eventId ? { relation: r.relation, other: r.target } : { relation: INVERSE[r.relation] ?? r.relation, other: r.source }
}
