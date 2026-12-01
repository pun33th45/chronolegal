import { useMemo, useState } from 'react'
import type { LegalEvent, TemporalRelation } from '@/types'
import { cn } from '@/utils/cn'
import { COL_W, LANE_H, LANES, MARGIN, layoutGraph } from './layout'

const LANE_COLORS = ['#2563eb', '#7c3aed', '#0d9488', '#dc2626', '#64748b']
const RELATION_STYLE: Record<string, { color: string; dash?: string }> = {
  BEFORE: { color: '#94a3b8' },
  AFTER: { color: '#0ea5e9', dash: '5 3' },
  SIMULTANEOUS: { color: '#f59e0b', dash: '2 3' },
  INCLUDES: { color: '#a855f7', dash: '6 2' },
  DURING: { color: '#a855f7', dash: '6 2' },
  OVERLAP: { color: '#ec4899', dash: '4 4' },
}

interface Props {
  events: LegalEvent[]
  relations: TemporalRelation[]
  selectedId: string | null
  conflictIds: Set<string>
  onSelect: (eventId: string) => void
}

/**
 * Temporal knowledge graph: events laid out left-to-right in date order (one
 * column per distinct stated date), in lanes by event type. Edges are the
 * graph's temporal relations — grey for order derived from dates, coloured
 * and dashed for order stated by the judgment's own wording ("thereafter",
 * "on that date", "in pursuance of the order"). Undated events sit next to
 * the event their cue refers to, or at the far right in document order.
 */
export function TemporalGraph({ events, relations, selectedId, conflictIds, onSelect }: Props) {
  const layout = useMemo(() => layoutGraph(events, relations), [events, relations])
  const [hoverEdge, setHoverEdge] = useState<number | null>(null)
  const [showLabels, setShowLabels] = useState(false)

  if (!layout.nodes.length) {
    return <p className="text-sm text-muted-foreground">No events to display.</p>
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        {Object.entries({ BEFORE: 'before (from dates)', AFTER: 'after (stated in text)', SIMULTANEOUS: 'same time (stated)', INCLUDES: 'includes / during' }).map(
          ([rel, label]) => (
            <span key={rel} className="inline-flex items-center gap-1.5">
              <svg width="22" height="6" aria-hidden>
                <line x1="0" y1="3" x2="22" y2="3" stroke={RELATION_STYLE[rel].color} strokeWidth="2" strokeDasharray={RELATION_STYLE[rel].dash} />
              </svg>
              {label}
            </span>
          ),
        )}
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full ring-2 ring-red-500" /> involved in a contradiction
        </span>
        <label className="ml-auto inline-flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" checked={showLabels} onChange={(e) => setShowLabels(e.target.checked)} />
          Relation labels
        </label>
      </div>
      <div className="overflow-x-auto rounded-lg border border-border bg-background">
        <svg
          width={layout.width}
          height={layout.height}
          role="img"
          aria-label={`Temporal knowledge graph with ${layout.nodes.length} events`}
          className="block"
        >
          <defs>
            {Object.entries(RELATION_STYLE).map(([rel, s]) => (
              <marker key={rel} id={`arrow-${rel}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 0 L 10 5 L 0 10 z" fill={s.color} />
              </marker>
            ))}
          </defs>

          {LANES.map((lane, i) => (
            <g key={lane.key}>
              <rect x={0} y={MARGIN.top + i * LANE_H} width={layout.width} height={LANE_H} className={i % 2 ? 'fill-muted/30' : 'fill-transparent'} />
              <text x={10} y={MARGIN.top + i * LANE_H + 16} className="fill-muted-foreground" fontSize="10" fontWeight={600}>
                {lane.label.toUpperCase()}
              </text>
            </g>
          ))}

          {layout.columns.map((c) => (
            <g key={c.label}>
              <line x1={c.x} x2={c.x} y1={MARGIN.top - 6} y2={layout.height - MARGIN.bottom} className="stroke-border" strokeDasharray="2 4" />
              <text x={c.x} y={MARGIN.top - 12} textAnchor="middle" fontSize="10" className="fill-muted-foreground">
                {c.label}
              </text>
            </g>
          ))}
          {layout.undatedFrom !== null && (
            <text x={MARGIN.left + layout.undatedFrom * COL_W} y={MARGIN.top - 12} fontSize="10" className="fill-muted-foreground">
              undated (document order) →
            </text>
          )}

          {layout.edges.map(({ relation, from, to }, i) => {
            const s = RELATION_STYLE[relation.relation] ?? RELATION_STYLE.BEFORE
            // Point the arrow forward in time: "A AFTER B" is drawn B -> A.
            const [a, b] = relation.relation === 'AFTER' || relation.relation === 'DURING' ? [to, from] : [from, to]
            const mx = (a.x + b.x) / 2
            const my = Math.min(a.y, b.y) - 18 - (i % 3) * 6
            const d = `M ${a.x} ${a.y} Q ${mx} ${my} ${b.x - (b.x > a.x ? 9 : -9)} ${b.y}`
            const active = hoverEdge === i || (selectedId && (relation.source === selectedId || relation.target === selectedId))
            const label = `${relation.source} ${relation.relation} ${relation.target}`
            return (
              <g key={i} onMouseEnter={() => setHoverEdge(i)} onMouseLeave={() => setHoverEdge(null)}>
                <path d={d} fill="none" stroke="transparent" strokeWidth={10} />
                <path
                  d={d}
                  fill="none"
                  stroke={s.color}
                  strokeWidth={active ? 2.4 : 1.3}
                  strokeOpacity={selectedId && !active ? 0.25 : 0.9}
                  strokeDasharray={s.dash}
                  markerEnd={relation.relation === 'SIMULTANEOUS' || relation.relation === 'OVERLAP' ? undefined : `url(#arrow-${relation.relation === 'AFTER' ? 'AFTER' : relation.relation})`}
                >
                  <title>
                    {`${relation.source} ${relation.relation} ${relation.target} — ${relation.basis === 'textual_cue' ? `stated in the judgment ("${relation.cue}")` : `from dates: ${relation.evidence}`}`}
                  </title>
                </path>
                {(showLabels || hoverEdge === i) && (
                  <text x={mx} y={my + 4} textAnchor="middle" fontSize="9" fill={s.color} fontWeight={600}>
                    {label}
                  </text>
                )}
              </g>
            )
          })}

          {layout.nodes.map((n) => {
            const selected = n.event.event_id === selectedId
            const conflict = conflictIds.has(n.event.event_id)
            const cited = n.event.narrative_scope === 'cited_case'
            return (
              <g
                key={n.event.event_id}
                transform={`translate(${n.x}, ${n.y})`}
                onClick={() => onSelect(n.event.event_id)}
                onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onSelect(n.event.event_id)}
                tabIndex={0}
                role="button"
                aria-pressed={selected}
                aria-label={`${n.event.event_id}: ${n.event.event_label}, ${n.event.event_date ?? 'undated'}`}
                className="cursor-pointer outline-none"
              >
                {conflict && <circle r={11} fill="none" stroke="#ef4444" strokeWidth={2} />}
                <circle
                  r={selected ? 9 : 7}
                  fill={n.dated ? LANE_COLORS[n.lane] : 'white'}
                  stroke={LANE_COLORS[n.lane]}
                  strokeWidth={n.dated ? 0 : 2}
                  strokeDasharray={cited ? '2 2' : undefined}
                  opacity={cited ? 0.6 : 1}
                />
                {selected && <circle r={13} fill="none" stroke={LANE_COLORS[n.lane]} strokeWidth={1.5} />}
                <text y={-12} textAnchor="middle" fontSize="9" fontWeight={700} className="fill-foreground">
                  {n.event.event_id}
                </text>
                <text y={20} textAnchor="middle" fontSize="9.5" className={cn('fill-foreground', selected && 'font-semibold')}>
                  {n.event.event_label.length > 22 ? n.event.event_label.slice(0, 21) + '…' : n.event.event_label}
                </text>
                <title>{`${n.event.event_label} — ${n.event.event_date ?? 'date not stated'}\n${n.event.event_description}`}</title>
              </g>
            )
          })}
        </svg>
      </div>
    </div>
  )
}
