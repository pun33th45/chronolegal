import type { DatePrecision, LegalEvent } from '@/types'

/**
 * Shared presentation model for extracted legal events: one category palette
 * (graph, timeline, legend, chat), human-readable titles composed only from
 * the event's own extracted fields, and date/precision/gap helpers.
 */

export type EventCategory = 'filing' | 'court' | 'judgment' | 'record' | 'custody' | 'other'

export const CATEGORIES: { key: EventCategory; label: string; types: string[] }[] = [
  { key: 'filing', label: 'Filings & complaints', types: ['PETITION_FILED', 'APPEAL_FILED', 'COMPLAINT_REGISTERED'] },
  { key: 'court', label: 'Court proceedings', types: ['HEARING', 'ORDER_PASSED', 'NOTICE_ISSUED', 'DECISION'] },
  { key: 'judgment', label: 'Judgment', types: ['JUDGMENT_DELIVERED'] },
  { key: 'record', label: 'Evidence & communication', types: ['EVIDENCE_SUBMITTED', 'COMMUNICATION', 'REPORT', 'PUBLICATION', 'RECEIPT'] },
  { key: 'custody', label: 'Custody & criminal process', types: ['ARREST', 'RELEASE', 'ACQUITTAL', 'CONVICTION', 'DEATH'] },
  { key: 'other', label: 'Other dated events', types: ['OTHER', 'DEADLINE'] },
]

const CATEGORY_OF = new Map(CATEGORIES.flatMap((c) => c.types.map((t) => [t, c.key] as const)))
export function categoryOf(eventType: string): EventCategory {
  return CATEGORY_OF.get(eventType) ?? 'other'
}
export function categoryLabel(c: EventCategory): string {
  return CATEGORIES.find((x) => x.key === c)!.label
}
/** CSS colour of a category (theme-aware token). */
export function categoryColor(c: EventCategory, alpha?: number): string {
  return alpha === undefined ? `hsl(var(--event-${c}))` : `hsl(var(--event-${c}) / ${alpha})`
}
export const CATEGORY_TEXT: Record<EventCategory, string> = {
  filing: 'text-event-filing', court: 'text-event-court', judgment: 'text-event-judgment',
  record: 'text-event-record', custody: 'text-event-custody', other: 'text-event-other',
}
export const CATEGORY_BG: Record<EventCategory, string> = {
  filing: 'bg-event-filing', court: 'bg-event-court', judgment: 'bg-event-judgment',
  record: 'bg-event-record', custody: 'bg-event-custody', other: 'bg-event-other',
}

/** "Hearing / listing" -> "Hearing"; "Decision (allowed / dismissed)" -> "Decision". */
export function shortLabel(label: string): string {
  return label.split(/\s*[/(]\s*/)[0].trim() || label
}

type EntityBearing = Pick<LegalEvent, 'event_type' | 'event_label'> & { entities?: LegalEvent['entities'] }

/** Which extracted entity best names the actor of an event of this category. */
function keyEntity(e: EntityBearing): string | null {
  const en = e.entities
  if (!en) return null
  const cat = categoryOf(e.event_type)
  const order: (keyof LegalEvent['entities'])[] =
    cat === 'court' || cat === 'judgment' || cat === 'custody'
      ? ['courts', 'persons', 'organizations', 'parties']
      : ['persons', 'organizations', 'courts', 'parties']
  for (const k of order) {
    const v = en[k]?.find((x) => x && x.length <= 40)
    if (v) return v.replace(/\b([A-Z])([A-Z]+)\b/g, (_m, a: string, b: string) => a + b.toLowerCase())
  }
  return null
}

/** Readable title from the event's own fields: "Acquittal · Court of Sessions". */
export function eventTitle(e: EntityBearing): string {
  const base = shortLabel(e.event_label)
  const who = keyEntity(e)
  return who ? `${base} · ${who}` : base
}

// ─── Dates ──────────────────────────────────────────────────────────────────

export interface ParsedDate {
  start: number // ms since epoch (UTC)
  end: number // end of the stated interval
  precision: DatePrecision
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function parseOne(s: string): { start: number; end: number; precision: DatePrecision } | null {
  let m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (m) {
    const t = Date.UTC(+m[1], +m[2] - 1, +m[3])
    return { start: t, end: t, precision: 'day' }
  }
  m = s.match(/^(\d{4})-(\d{2})$/)
  if (m) return { start: Date.UTC(+m[1], +m[2] - 1, 1), end: Date.UTC(+m[1], +m[2], 0), precision: 'month' }
  m = s.match(/^(\d{4})$/)
  if (m) return { start: Date.UTC(+m[1], 0, 1), end: Date.UTC(+m[1], 11, 31), precision: 'year' }
  return null
}

export function parseEventDate(date: string | null | undefined): ParsedDate | null {
  if (!date) return null
  const [a, b] = date.split('/')
  const pa = parseOne(a)
  if (!pa) return null
  if (b) {
    const pb = parseOne(b)
    return { start: pa.start, end: pb ? pb.end : pa.end, precision: 'range' }
  }
  return pa
}

export function formatDateLabel(date: string | null | undefined): string {
  if (!date) return 'Undated'
  const one = (s: string) => {
    const p = parseOne(s)
    if (!p) return s
    const d = new Date(p.start)
    if (p.precision === 'year') return String(d.getUTCFullYear())
    if (p.precision === 'month') return `${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`
    return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`
  }
  const [a, b] = date.split('/')
  return b ? `${one(a)} – ${one(b)}` : one(a)
}

export const PRECISION_LABEL: Record<DatePrecision, string> = {
  day: 'exact day',
  month: 'month only',
  year: 'year only',
  range: 'date range',
  unknown: 'date unknown',
}

/** Calendar difference "14 yr 4 mo", "3 days", with ≈ when a date is not exact to the day. */
export function formatGap(from: ParsedDate, to: ParsedDate): string | null {
  const a = new Date(from.start)
  const b = new Date(to.start)
  if (to.start < from.start) return null
  let months = (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + (b.getUTCMonth() - a.getUTCMonth())
  if (b.getUTCDate() < a.getUTCDate()) months -= 1
  const approx = from.precision !== 'day' || to.precision !== 'day'
  const pre = approx ? '≈ ' : ''
  if (months >= 12) {
    const y = Math.floor(months / 12)
    const mo = months % 12
    return `${pre}${y} yr${mo ? ` ${mo} mo` : ''}`
  }
  if (months >= 1) return `${pre}${months} mo`
  if (approx) return null // sub-month gap between imprecise dates says nothing
  const days = Math.round((to.start - from.start) / 86_400_000)
  if (days === 0) return 'same day'
  return `${days} day${days === 1 ? '' : 's'}`
}

export type PointPrecision = 'day' | 'month' | 'year'

/** Precision of the start (or, for a range, the end) of a stored date, as written. */
export function pointPrecision(date: string | null | undefined, which: 'start' | 'end' = 'start'): PointPrecision | null {
  if (!date) return null
  const [a, b] = date.split('/')
  const p = parseOne(which === 'end' && b ? b : a)
  return p ? (p.precision as PointPrecision) : null
}

/** A point in time written no finer than the judgment states it: "1968", "Jun 1968", "3 Jun 1968". */
export function formatInstant(t: number, precision: PointPrecision): string {
  const d = new Date(t)
  if (precision === 'year') return String(d.getUTCFullYear())
  if (precision === 'month') return `${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`
}

export function spanSummary(events: Pick<LegalEvent, 'event_date'>[]): { from: string; to: string; years: number } | null {
  const ds = events
    .map((e) => ({ d: parseEventDate(e.event_date), raw: e.event_date }))
    .filter((x): x is { d: ParsedDate; raw: string } => !!x.d && !!x.raw)
  if (!ds.length) return null
  const min = ds.reduce((m, x) => (x.d.start < m.d.start ? x : m))
  const max = ds.reduce((m, x) => (x.d.end > m.d.end ? x : m))
  // Month and year, or the year alone when that is all the judgment gives.
  const fmt = (t: number, p: PointPrecision | null) => formatInstant(t, p === 'year' ? 'year' : 'month')
  const years = Math.round(((max.d.end - min.d.start) / (365.25 * 86_400_000)) * 10) / 10
  return { from: fmt(min.d.start, pointPrecision(min.raw)), to: fmt(max.d.end, pointPrecision(max.raw, 'end')), years }
}
