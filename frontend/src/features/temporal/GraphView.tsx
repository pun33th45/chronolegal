import { useCallback, useEffect, useId, useMemo, useRef, useState, type RefObject } from 'react'
import { Graph, layout } from '@dagrejs/dagre'
import { Maximize2, ZoomIn, ZoomOut } from 'lucide-react'
import type { LegalEvent, TemporalRelation } from '@/types'
import { useElementWidth } from '@/hooks/useElementSize'
import { cn } from '@/utils/cn'
import { relationKey } from './graphKeys'
import { categoryColor, categoryOf, entityTypeLabel, eventTitle, formatDateLabel, type GraphEntity } from './eventModel'
import { compareEvents } from './timelineModel'

const NODE_W = 200
const NODE_H = 52
const ENT_W = 168
const ENT_H = 34
const VIEW_H = 520

interface Laid {
  nodes: { e: LegalEvent; x: number; y: number }[]
  edges: { r: TemporalRelation; points: { x: number; y: number }[] }[]
  /** Entity nodes (courts, people, …) and their undirected "named in" links to events. */
  entities: { ent: GraphEntity; x: number; y: number }[]
  links: { key: string; entKey: string; eventId: string; points: { x: number; y: number }[] }[]
  w: number
  h: number
}

export { relationKey }

// Stable default: a fresh [] per render would re-run the layout (and its fit-to-view) forever.
const NO_ENTITIES: GraphEntity[] = []

/**
 * Directed layout (dagre, left to right = earlier to later) of the events and
 * the temporal relations between them. Layout edges always point forward in
 * time; "same time" / "overlap" relations are drawn but do not shape the layout.
 */
export function layoutRelations(events: LegalEvent[], relations: TemporalRelation[], entities: GraphEntity[] = []): Laid {
  const g = new Graph({ multigraph: true })
  g.setGraph({ rankdir: 'LR', nodesep: 18, ranksep: 64, marginx: 16, marginy: 16 })
  g.setDefaultEdgeLabel(() => ({}))
  const ids = new Set(events.map((e) => e.event_id))
  for (const e of events) g.setNode(e.event_id, { width: NODE_W, height: NODE_H })
  // Entities sit just before the first event that names them (layout only; the
  // link has no direction in time).
  for (const ent of entities) {
    g.setNode(ent.key, { width: ENT_W, height: ENT_H })
    ent.eventIds.forEach((id, j) => { if (ids.has(id)) g.setEdge(ent.key, id, {}, `e${j}`) })
  }
  relations.forEach((r, i) => {
    if (!ids.has(r.source) || !ids.has(r.target)) return
    if (r.relation === 'SIMULTANEOUS' || r.relation === 'OVERLAP') return
    const [v, w] = r.relation === 'AFTER' || r.relation === 'DURING' ? [r.target, r.source] : [r.source, r.target]
    g.setEdge(v, w, { r }, `r${i}`)
  })
  layout(g)
  const pos = new Map<string, { x: number; y: number }>()
  const nodes = events.map((e) => {
    const n = g.node(e.event_id) as { x: number; y: number }
    pos.set(e.event_id, { x: n.x, y: n.y })
    return { e, x: n.x, y: n.y }
  })
  const edges: Laid['edges'] = []
  relations.forEach((r, i) => {
    const a = pos.get(r.source)
    const b = pos.get(r.target)
    if (!a || !b) return
    const laid = g.edge({ v: r.relation === 'AFTER' || r.relation === 'DURING' ? r.target : r.source, w: r.relation === 'AFTER' || r.relation === 'DURING' ? r.source : r.target, name: `r${i}` }) as { points?: { x: number; y: number }[] } | undefined
    edges.push({ r, points: laid?.points?.length ? laid.points : [a, b] })
  })
  const entNodes = entities.map((ent) => {
    const n = g.node(ent.key) as { x: number; y: number }
    return { ent, x: n.x, y: n.y }
  })
  const links: Laid['links'] = []
  for (const ent of entities) {
    ent.eventIds.forEach((id, j) => {
      if (!ids.has(id)) return
      const laid = g.edge({ v: ent.key, w: id, name: `e${j}` }) as { points?: { x: number; y: number }[] } | undefined
      const n = g.node(ent.key) as { x: number; y: number }
      const b = pos.get(id)!
      links.push({ key: `${ent.key}~${id}`, entKey: ent.key, eventId: id, points: laid?.points?.length ? laid.points : [n, b] })
    })
  }
  const gl = g.graph() as { width?: number; height?: number }
  return { nodes, edges, entities: entNodes, links, w: gl.width ?? 0, h: gl.height ?? 0 }
}

const DASH: Record<string, string | undefined> = {
  BEFORE: undefined, AFTER: undefined, SIMULTANEOUS: '1.5 3', INCLUDES: '7 3', DURING: '7 3', OVERLAP: '3 3',
}

const truncate = (s: string, n: number) => (s.length <= n ? s : `${s.slice(0, n - 1).trimEnd()}…`)
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

export function GraphView({
  events, relations, selectedId, onSelect, isDimmed, highlighted, conflictIds, svgRef,
  entities = NO_ENTITIES, selectedRelation = null, onSelectRelation, selectedEntity = null, onSelectEntity,
}: {
  events: LegalEvent[]
  relations: TemporalRelation[]
  selectedId: string | null
  onSelect: (id: string) => void
  isDimmed: (id: string) => boolean
  highlighted: Set<string> | null
  conflictIds: Set<string>
  svgRef: RefObject<SVGSVGElement | null>
  /** Entity nodes to draw (already filtered and capped by the caller). */
  entities?: GraphEntity[]
  selectedRelation?: string | null
  /** Click on a relation edge: open its evidence. */
  onSelectRelation?: (r: TemporalRelation) => void
  selectedEntity?: string | null
  onSelectEntity?: (ent: GraphEntity) => void
}) {
  const laid = useMemo(() => layoutRelations(events, relations, entities), [events, relations, entities])
  const wrapRef = useRef<HTMLDivElement>(null)
  const width = useElementWidth(wrapRef)
  const height = Math.min(VIEW_H, Math.max(240, laid.h + 32))

  // Whole graph scaled to fit (may be tiny for long chronologies).
  const fitView = useCallback(() => {
    const k = clamp(Math.min((width - 24) / (laid.w || 1), (height - 24) / (laid.h || 1)), 0.2, 1)
    return { k, x: (width - laid.w * k) / 2, y: (height - laid.h * k) / 2 }
  }, [width, height, laid])
  // Initial view: readable size, starting from the earliest events; the
  // minimap and panning reach the rest.
  const startView = useCallback(() => {
    const fit = fitView()
    if (fit.k >= 0.75) return fit
    const k = clamp((height - 24) / (laid.h || 1), 0.75, 1)
    return { k, x: 12, y: (height - laid.h * k) / 2 }
  }, [fitView, height, laid])
  const [view, setView] = useState(startView)
  useEffect(() => setView(startView()), [startView])

  const zoomAt = useCallback((px: number, py: number, f: number) => setView((v) => {
    const k = clamp(v.k * f, 0.2, 2.5)
    return { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k }
  }), [])

  useEffect(() => {
    const el = wrapRef.current?.querySelector('[data-graph-plot]') as HTMLElement | null
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return
      e.preventDefault()
      const r = el.getBoundingClientRect()
      zoomAt(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * 0.0025))
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [zoomAt])

  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null)
  const [hoverId, setHoverId] = useState<string | null>(null)
  // Per-instance marker ids: two graphs on one page must not resolve each
  // other's arrowheads. useId output can contain characters url(#…) dislikes.
  const markerId = 'g-arrow-' + useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const focusId = hoverId ?? selectedId
  const neighbours = useMemo(() => {
    if (!focusId) return null
    const s = new Set([focusId])
    for (const r of relations) {
      if (r.source === focusId) s.add(r.target)
      if (r.target === focusId) s.add(r.source)
    }
    return s
  }, [focusId, relations])

  // Keyboard order: chronological.
  const order = useMemo(() => [...events].sort(compareEvents).map((e) => e.event_id), [events])
  const [focusKey, setFocusKey] = useState<string | null>(null)
  const nodeRefs = useRef(new Map<string, SVGGElement>())
  const active = (focusKey && order.includes(focusKey) ? focusKey : null) ?? (selectedId && order.includes(selectedId) ? selectedId : order[0])
  const moveFocus = (id: string | undefined) => {
    if (!id) return
    setFocusKey(id)
    const n = laid.nodes.find((x) => x.e.event_id === id)
    if (n) {
      setView((v) => {
        const sx = v.x + n.x * v.k
        const sy = v.y + n.y * v.k
        const inView = sx > 40 && sx < width - 40 && sy > 30 && sy < height - 30
        return inView ? v : { ...v, x: width / 2 - n.x * v.k, y: height / 2 - n.y * v.k }
      })
    }
    requestAnimationFrame(() => nodeRefs.current.get(id)?.focus())
  }

  if (!events.length) return <p className="text-sm text-muted-foreground">No events to display.</p>

  const posOf = new Map(laid.nodes.map((n) => [n.e.event_id, n]))
  const pathOf = (pts: { x: number; y: number }[]) => pts.map((p, i) => `${i ? 'L' : 'M'}${p.x} ${p.y}`).join(' ')

  return (
    <div ref={wrapRef} className="space-y-2" data-testid="graph-view">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        <LegendLine stroke="hsl(var(--ring))" label="Order stated in the judgment" />
        <LegendLine stroke="hsl(var(--muted-foreground))" dash="4 3" label="Order computed from dates" />
        <LegendLine stroke="hsl(var(--muted-foreground))" dash="1.5 3" label="Same time" arrow={false} />
        <LegendLine stroke="hsl(var(--muted-foreground))" dash="7 3" label="During / includes" />
        <div className="ml-auto flex items-center gap-1" role="group" aria-label="Zoom">
          <GBtn label="Zoom out" onClick={() => zoomAt(width / 2, height / 2, 1 / 1.3)}><ZoomOut className="h-3.5 w-3.5" /></GBtn>
          <span className="w-10 text-center tabular-nums">{Math.round(view.k * 100)}%</span>
          <GBtn label="Zoom in" onClick={() => zoomAt(width / 2, height / 2, 1.3)}><ZoomIn className="h-3.5 w-3.5" /></GBtn>
          <GBtn label="Fit graph" onClick={() => setView(fitView())}><Maximize2 className="h-3.5 w-3.5" /></GBtn>
        </div>
      </div>
      <div className="graph-canvas relative overflow-hidden rounded-lg border border-border bg-card" data-graph-plot data-export-bg style={{ height }}>
        <svg
          ref={svgRef}
          width={width}
          height={height}
          role="group"
          aria-label={`Relation graph of ${events.length} events, earliest on the left. Use the arrow keys to move between events.`}
          className="block cursor-grab select-none active:cursor-grabbing"
          onPointerDown={(e) => {
            if ((e.target as Element).closest('[data-node],[data-edge]')) return
            drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }
            e.currentTarget.setPointerCapture?.(e.pointerId)
          }}
          onPointerMove={(e) => {
            const d = drag.current
            if (d) setView((v) => ({ ...v, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y }))
          }}
          onPointerUp={() => { drag.current = null }}
        >
          <defs>
            <marker id={`${markerId}-cue`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0 0 L10 5 L0 10 z" style={{ fill: 'hsl(var(--ring))' }} />
            </marker>
            <marker id={`${markerId}-date`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0 0 L10 5 L0 10 z" style={{ fill: 'hsl(var(--muted-foreground))' }} />
            </marker>
          </defs>
          <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
            {laid.links.map((l) => (
              <path key={l.key} d={pathOf(l.points)} fill="none" aria-hidden="true"
                style={{
                  stroke: 'hsl(var(--muted-foreground))', strokeWidth: l.entKey === selectedEntity ? 1.6 : 0.9,
                  strokeDasharray: '2 3', opacity: selectedEntity && l.entKey !== selectedEntity ? 0.1 : 0.55,
                }} />
            ))}
            {laid.edges.map(({ r, points }, i) => {
              const stated = r.basis === 'textual_cue'
              const on = !neighbours || (neighbours.has(r.source) && neighbours.has(r.target) && (r.source === focusId || r.target === focusId))
              const directed = r.relation !== 'SIMULTANEOUS' && r.relation !== 'OVERLAP'
              const dash = stated ? DASH[r.relation] : DASH[r.relation] ?? '4 3'
              // Stop the arrowhead at the node border.
              const pts = points.slice()
              if (directed && pts.length >= 2) {
                const end = pts[pts.length - 1]
                const prev = pts[pts.length - 2]
                const dx = end.x - prev.x
                const dy = end.y - prev.y
                const len = Math.hypot(dx, dy) || 1
                pts[pts.length - 1] = { x: end.x - (dx / len) * 3, y: end.y - (dy / len) * 3 }
              }
              const key = relationKey(r)
              const picked = key === selectedRelation
              return (
                <g key={i}>
                  <path d={pathOf(pts)} fill="none"
                    markerEnd={directed ? `url(#${markerId}-${stated ? 'cue' : 'date'})` : undefined}
                    style={{
                      // --ring is the teal focus colour, 3:1-safe on card in both modes
                      stroke: picked ? 'hsl(var(--interactive))' : stated ? 'hsl(var(--ring))' : 'hsl(var(--muted-foreground))',
                      strokeWidth: picked ? 3 : on && neighbours ? 2.2 : stated ? 1.7 : 1.2,
                      strokeDasharray: dash,
                      opacity: on || picked ? 0.9 : 0.12,
                      transition: 'opacity 150ms',
                    }} />
                  {onSelectRelation && (
                    // Wide transparent hit area: thin lines are hard to click, especially on touch.
                    <path d={pathOf(pts)} fill="none" data-edge data-relation={key}
                      role="button" tabIndex={-1}
                      aria-label={`${r.relation.toLowerCase()} relation, ${stated ? 'stated in the judgment' : 'computed from dates'}. Show evidence.`}
                      className="cursor-pointer"
                      style={{ stroke: 'transparent', strokeWidth: 14, pointerEvents: 'stroke' }}
                      onClick={() => onSelectRelation(r)}>
                      <title>{stated ? `Stated in the judgment: “${r.cue}” — click for the evidence` : `Computed from the dates: ${r.evidence} — click for details`}</title>
                    </path>
                  )}
                </g>
              )
            })}
            {laid.nodes.map(({ e, x, y }) => {
              const id = e.event_id
              const cat = categoryOf(e.event_type)
              const sel = id === selectedId
              const hov = id === hoverId
              const hl = highlighted?.has(id)
              const conflict = conflictIds.has(id)
              const faded = isDimmed(id) || (neighbours ? !neighbours.has(id) : false)
              // Shortened visible text sits beside the button, not inside it, so it cannot
              // contradict the full accessible name (WCAG 2.5.3); the node box takes the clicks.
              return (
                <g key={id} transform={`translate(${x - NODE_W / 2} ${y - NODE_H / 2})`} style={{ opacity: faded ? 0.25 : 1, transition: 'opacity 150ms' }}>
                <g
                  ref={(el) => { if (el) nodeRefs.current.set(id, el); else nodeRefs.current.delete(id) }}
                  data-node
                  role="button"
                  tabIndex={id === active ? 0 : -1}
                  aria-pressed={sel}
                  aria-label={`${eventTitle(e)}, ${e.event_date ? formatDateLabel(e.event_date) : 'date not stated'}. Open details.`}
                  className="cursor-pointer outline-none [&:focus-visible_.focus-ring]:opacity-100"
                  onClick={() => onSelect(id)}
                  onMouseEnter={() => setHoverId(id)}
                  onMouseLeave={() => setHoverId(null)}
                  onFocus={() => setFocusKey(id)}
                  onKeyDown={(ev) => {
                    const i = order.indexOf(id)
                    if (ev.key === 'ArrowRight' || ev.key === 'ArrowDown') { ev.preventDefault(); moveFocus(order[i + 1]) }
                    else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowUp') { ev.preventDefault(); moveFocus(order[i - 1]) }
                    else if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); onSelect(id) }
                  }}
                >
                  <rect className="focus-ring" x={-4} y={-4} width={NODE_W + 8} height={NODE_H + 8} rx={11} fill="none" opacity={0}
                    style={{ stroke: 'hsl(var(--ring))', strokeWidth: 2 }} />
                  <rect width={NODE_W} height={NODE_H} rx={8}
                    style={{
                      fill: 'hsl(var(--card))',
                      stroke: conflict ? 'hsl(var(--destructive))' : sel || hov ? 'hsl(var(--interactive))' : hl ? 'hsl(var(--primary-ink))' : 'hsl(var(--input))',
                      strokeWidth: conflict || sel || hov || hl ? 2 : 1,
                      transition: 'stroke 150ms',
                      strokeDasharray: e.narrative_scope === 'cited_case' ? '4 3' : undefined,
                    }} />
                  <rect width={4} height={NODE_H - 12} x={6} y={6} rx={2} style={{ fill: categoryColor(cat) }} />
                </g>
                <g aria-hidden="true" pointerEvents="none">
                  <text x={16} y={21} style={{ fontSize: 12, fontWeight: 600, fill: 'hsl(var(--foreground))' }}>{truncate(eventTitle(e), 27)}</text>
                  <text x={16} y={38} style={{ fontSize: 11, fill: 'hsl(var(--muted-foreground))' }}>
                    {e.event_date ? formatDateLabel(e.event_date) : 'Date not stated'}
                    {e.narrative_scope === 'cited_case' ? ' · cited case' : ''}
                  </text>
                </g>
                </g>
              )
            })}
            {laid.entities.map(({ ent, x, y }) => {
              const sel = ent.key === selectedEntity
              const faded = !!selectedEntity && !sel
              return (
                <g key={ent.key} transform={`translate(${x - ENT_W / 2} ${y - ENT_H / 2})`} style={{ opacity: faded ? 0.35 : 1 }}>
                  <g data-node data-entity={ent.type} role="button" tabIndex={0} aria-pressed={sel}
                    aria-label={`${entityTypeLabel(ent.type)}: ${ent.name}, named in ${ent.eventIds.length} event${ent.eventIds.length === 1 ? '' : 's'}. Show details.`}
                    className="cursor-pointer outline-none [&:focus-visible_.focus-ring]:opacity-100"
                    onClick={() => onSelectEntity?.(ent)}
                    onKeyDown={(ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); onSelectEntity?.(ent) } }}>
                    <rect className="focus-ring" x={-3} y={-3} width={ENT_W + 6} height={ENT_H + 6} rx={ENT_H / 2 + 3} fill="none" opacity={0}
                      style={{ stroke: 'hsl(var(--ring))', strokeWidth: 2 }} />
                    <rect width={ENT_W} height={ENT_H} rx={ENT_H / 2}
                      style={{ fill: 'hsl(var(--muted))', stroke: sel ? 'hsl(var(--interactive))' : 'hsl(var(--input))', strokeWidth: sel ? 2 : 1 }} />
                  </g>
                  <g aria-hidden="true" pointerEvents="none">
                    <text x={12} y={14} style={{ fontSize: 9, fontWeight: 600, letterSpacing: 0.4, fill: 'hsl(var(--muted-foreground))' }}>
                      {entityTypeLabel(ent.type).toUpperCase()}
                    </text>
                    <text x={12} y={27} style={{ fontSize: 11, fill: 'hsl(var(--foreground))' }}>{truncate(ent.name, 24)}</text>
                  </g>
                </g>
              )
            })}
          </g>
        </svg>
        <GraphMinimap laid={laid} view={view} width={width} height={height} posOf={posOf}
          onCenter={(gx, gy) => setView((v) => ({ ...v, x: width / 2 - gx * v.k, y: height / 2 - gy * v.k }))} />
      </div>
      <p className="text-[11px] text-muted-foreground">
        Earlier events on the left. Drag to pan, Ctrl + scroll to zoom, hover an event to see only its relations.
        {onSelectRelation && ' Click an arrow to see the sentence or dates behind it.'}
        {laid.entities.length > 0 && ' Dotted lines join an entity to the events whose sentence names it.'}
      </p>
    </div>
  )
}

function GraphMinimap({ laid, view, width, height, onCenter }: {
  laid: Laid; view: { k: number; x: number; y: number }; width: number; height: number
  posOf: Map<string, unknown>; onCenter: (gx: number, gy: number) => void
}) {
  const W = 150
  const s = W / Math.max(laid.w, 1)
  const H = Math.max(24, laid.h * s)
  if (laid.w * view.k <= width && laid.h * view.k <= height) return null
  const rx = (-view.x / view.k) * s
  const ry = (-view.y / view.k) * s
  const rw = (width / view.k) * s
  const rh = (height / view.k) * s
  const center = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    onCenter((e.clientX - r.left) / s, (e.clientY - r.top) / s)
  }
  return (
    <svg width={W} height={Math.min(H, 110)} viewBox={`0 0 ${W} ${H}`} aria-hidden="true"
      className="absolute bottom-2 right-2 cursor-pointer rounded-md border border-border bg-card/95 shadow-sm"
      onPointerDown={(e) => { center(e); e.currentTarget.setPointerCapture?.(e.pointerId) }}
      onPointerMove={(e) => e.buttons === 1 && center(e)}
    >
      {laid.nodes.map(({ e, x, y }) => (
        <rect key={e.event_id} x={(x - NODE_W / 2) * s} y={(y - NODE_H / 2) * s} width={NODE_W * s} height={Math.max(NODE_H * s, 2)}
          style={{ fill: categoryColor(categoryOf(e.event_type), 0.7) }} />
      ))}
      <rect x={rx} y={ry} width={rw} height={rh} style={{ fill: 'hsl(var(--interactive) / 0.1)', stroke: 'hsl(var(--interactive))', strokeWidth: 1.2 }} />
    </svg>
  )
}

function LegendLine({ stroke, dash, label, arrow = true }: { stroke: string; dash?: string; label: string; arrow?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="26" height="8" aria-hidden="true">
        <line x1="1" y1="4" x2={arrow ? 19 : 25} y2="4" style={{ stroke, strokeWidth: 1.8, strokeDasharray: dash }} />
        {arrow && <path d="M19 0.5 L26 4 L19 7.5 z" style={{ fill: stroke }} />}
      </svg>
      {label}
    </span>
  )
}

function GBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick}
      className={cn('flex h-7 w-7 items-center justify-center rounded-md border border-border text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring')}>
      {children}
    </button>
  )
}
