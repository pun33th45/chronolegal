import type { LegalEvent, TemporalRelation } from '@/types'

/** Horizontal lanes group event types so the chronology stays readable. */
export const LANES: { key: string; label: string; types: string[] }[] = [
  { key: 'filing', label: 'Filings & complaints', types: ['PETITION_FILED', 'APPEAL_FILED', 'COMPLAINT_REGISTERED'] },
  { key: 'court', label: 'Court proceedings', types: ['HEARING', 'ORDER_PASSED', 'NOTICE_ISSUED', 'DECISION', 'JUDGMENT_DELIVERED'] },
  { key: 'record', label: 'Evidence & communication', types: ['EVIDENCE_SUBMITTED', 'COMMUNICATION', 'REPORT', 'PUBLICATION', 'RECEIPT'] },
  { key: 'custody', label: 'Custody & criminal process', types: ['ARREST', 'RELEASE', 'ACQUITTAL', 'CONVICTION', 'DEATH'] },
  { key: 'other', label: 'Other dated events', types: ['OTHER', 'DEADLINE'] },
]

export const COL_W = 132
export const LANE_H = 96
export const MARGIN = { left: 150, top: 36, right: 40, bottom: 36 }

export interface NodePos {
  event: LegalEvent
  x: number
  y: number
  column: number
  lane: number
  dated: boolean
}

export interface GraphLayout {
  nodes: NodePos[]
  edges: { relation: TemporalRelation; from: NodePos; to: NodePos }[]
  width: number
  height: number
  columns: { x: number; label: string }[]
  undatedFrom: number | null
}

export function laneOf(type: string): number {
  const i = LANES.findIndex((l) => l.types.includes(type))
  return i === -1 ? LANES.length - 1 : i
}

/** Start of the interval a stored date stands for ("1983-04" -> "1983-04-01"). */
export function sortKey(e: LegalEvent): string | null {
  if (!e.event_date) return null
  const start = e.event_date.split('/')[0]
  if (/^\d{4}$/.test(start)) return `${start}-01-01`
  if (/^\d{4}-\d{2}$/.test(start)) return `${start}-01`
  return start
}

/**
 * Chronological columns for dated events (same date -> same column), undated
 * events placed right after the event their ordering cue points to, and
 * remaining undated events in document order at the end. Lanes group types.
 */
export function layoutGraph(events: LegalEvent[], relations: TemporalRelation[]): GraphLayout {
  const dated = events.filter((e) => sortKey(e)).sort((a, b) =>
    (sortKey(a)! < sortKey(b)! ? -1 : sortKey(a)! > sortKey(b)! ? 1 : a.doc_position - b.doc_position),
  )
  const columnOf = new Map<string, number>()
  const columns: { x: number; label: string }[] = []
  let col = -1
  let lastKey: string | null = null
  for (const e of dated) {
    const key = e.event_date!
    if (key !== lastKey) {
      col += 1
      columns.push({ x: MARGIN.left + col * COL_W, label: key })
      lastKey = key
    }
    columnOf.set(e.event_id, col)
  }

  const byId = new Map(events.map((e) => [e.event_id, e]))
  const undated = events.filter((e) => !sortKey(e)).sort((a, b) => a.doc_position - b.doc_position)
  const loose: LegalEvent[] = []
  // Up to three passes so chains of cue-linked undated events resolve.
  let pending = undated
  for (let pass = 0; pass < 3 && pending.length; pass++) {
    const next: LegalEvent[] = []
    for (const e of pending) {
      const ante = e.cue?.antecedent ? byId.get(e.cue.antecedent) : undefined
      const anteCol = ante ? columnOf.get(ante.event_id) : undefined
      if (anteCol !== undefined) {
        const shift = e.cue?.relation === 'SIMULTANEOUS' ? 0 : e.cue?.relation === 'BEFORE' ? -0.5 : 0.5
        columnOf.set(e.event_id, anteCol + shift)
      } else next.push(e)
    }
    pending = next
  }
  loose.push(...pending)
  const undatedFrom = loose.length ? col + 1.5 : null
  loose.forEach((e, i) => columnOf.set(e.event_id, col + 1.5 + i))

  // Stack events sharing a (column, lane) cell vertically.
  const cellCount = new Map<string, number>()
  const nodes: NodePos[] = events
    .filter((e) => columnOf.has(e.event_id))
    .map((e) => {
      const column = columnOf.get(e.event_id)!
      const lane = laneOf(e.event_type)
      const cell = `${column}:${lane}`
      const k = cellCount.get(cell) ?? 0
      cellCount.set(cell, k + 1)
      return {
        event: e,
        column,
        lane,
        dated: !!sortKey(e),
        x: MARGIN.left + column * COL_W,
        y: MARGIN.top + lane * LANE_H + 24 + k * 22,
      }
    })
  const pos = new Map(nodes.map((n) => [n.event.event_id, n]))
  const edges = relations
    .filter((r) => pos.has(r.source) && pos.has(r.target))
    .map((relation) => ({ relation, from: pos.get(relation.source)!, to: pos.get(relation.target)! }))
  const maxCol = Math.max(0, ...nodes.map((n) => n.column))
  return {
    nodes,
    edges,
    columns,
    undatedFrom,
    width: MARGIN.left + (maxCol + 1) * COL_W + MARGIN.right,
    height: MARGIN.top + LANES.length * LANE_H + MARGIN.bottom,
  }
}

export function formatEventDate(e: Pick<LegalEvent, 'event_date' | 'date_precision' | 'date_qualifier'>): string {
  if (!e.event_date) return 'Date not stated'
  const q = e.date_qualifier === 'approximate' ? ' (approx.)' : ''
  if (e.date_precision === 'range') {
    const [a, b] = e.event_date.split('/')
    return `${a} – ${b}${q}`
  }
  if (e.date_precision === 'day') return e.event_date + q
  return `${e.event_date} (${e.date_precision} precision)${q}`
}
