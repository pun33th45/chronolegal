import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Graph, layout } from '@dagrejs/dagre'
import { FileText, Info, Maximize2, X, ZoomIn, ZoomOut } from 'lucide-react'
import type { CaseGraph, CaseGraphEdge, CaseGraphEvidence, CaseGraphNode, CaseNodeType, LegalEvent } from '@/types'
import { useElementWidth } from '@/hooks/useElementSize'
import { cn } from '@/utils/cn'
import { dateCertainty, formatDateLabel } from './eventModel'

/**
 * The case's temporal knowledge graph: the case, its court, bench, parties,
 * orders, events, provisions and related cases, joined by labelled, directed
 * relationships. Every edge carries the passage(s) it was read from and how it
 * was established (stated in the text, computed from dates, read from the
 * document header, or an editorial citator note).
 */

const VIEW_H = 540
const SIZE: Record<CaseNodeType, { w: number; h: number }> = {
  case: { w: 220, h: 48 },
  court: { w: 184, h: 40 },
  judge: { w: 176, h: 36 },
  party: { w: 176, h: 36 },
  order: { w: 176, h: 46 },
  event: { w: 176, h: 46 },
  statute: { w: 184, h: 36 },
}

export const NODE_TYPE_LABEL: Record<CaseNodeType, string> = {
  case: 'Case',
  court: 'Court',
  judge: 'Judge',
  party: 'Party',
  order: 'Order / decision',
  event: 'Event',
  statute: 'Provision',
}

const NODE_STYLE: Record<CaseNodeType, { fill: string; stroke: string; rx: number }> = {
  case: { fill: 'hsl(var(--primary) / 0.12)', stroke: 'hsl(var(--primary))', rx: 10 },
  court: { fill: 'hsl(var(--foreground) / 0.08)', stroke: 'hsl(var(--foreground))', rx: 2 },
  judge: { fill: 'hsl(var(--card))', stroke: 'hsl(var(--muted-foreground))', rx: 18 },
  party: { fill: 'hsl(var(--card))', stroke: 'hsl(var(--ring))', rx: 18 },
  order: { fill: 'hsl(var(--destructive) / 0.08)', stroke: 'hsl(var(--destructive) / 0.7)', rx: 4 },
  event: { fill: 'hsl(var(--card))', stroke: 'hsl(var(--border))', rx: 8 },
  statute: { fill: 'hsl(var(--muted) / 0.6)', stroke: 'hsl(var(--muted-foreground))', rx: 0 },
}

export const BASIS_LABEL: Record<string, string> = {
  stated_in_text: 'Stated in the judgment',
  computed_from_dates: 'Computed from the stated dates',
  document_header: 'From the judgment’s header (parties, bench, court)',
  editorial_citator: 'Editorial citator note in the report — not part of the judgment’s reasoning',
  stated_in_quoted_document: 'Stated in a document the judgment quotes (e.g. an affidavit) — not the Court’s own finding',
}

const BASIS_DASH: Record<string, string | undefined> = {
  stated_in_text: undefined,
  stated_in_quoted_document: '2 2',
  computed_from_dates: '5 3',
  document_header: '1.5 3',
  editorial_citator: '8 3 2 3',
}

export const EDGE_TYPE_LABEL: Record<string, string> = {
  COURT_DECIDED_CASE: 'Court decided case',
  PARTY_INVOLVED_IN_CASE: 'Party involved in case',
  JUDGE_PARTICIPATED_IN: 'Judge participated in',
  JUDGE_AUTHORED_OPINION: 'Judge authored opinion',
  COURT_ISSUED_ORDER: 'Court issued order',
  COURT_HELD_HEARING: 'Court held hearing',
  EVENT_PRECEDES_EVENT: 'Event precedes event',
  EVENT_SAME_TIME_AS: 'Same time as',
  EVENT_DURING: 'During',
  CASE_REFERENCES_CASE: 'Case references case',
  CASE_INVOKES_PROVISION: 'Case invokes provision',
  EVENT_MENTIONS_PROVISION: 'Event mentions provision',
}

const ALL_TYPES = Object.keys(NODE_TYPE_LABEL) as CaseNodeType[]

const yearOf = (d: string | null | undefined) => (d ? Number(d.slice(0, 4)) : null)
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

function nodeDate(n: CaseGraphNode): string {
  if (n.type !== 'order' && n.type !== 'event') return ''
  return n.date ? formatDateLabel(n.date) : 'no stated date'
}

function nodeCertainty(n: CaseGraphNode): string {
  return dateCertainty({
    event_date: n.date ?? null,
    event_date_end: n.date_end ?? null,
    date_precision: (n.date_precision ?? 'unknown') as LegalEvent['date_precision'],
    date_qualifier: (n.date_qualifier ?? null) as LegalEvent['date_qualifier'],
    temporal_expression: null,
  } as Parameters<typeof dateCertainty>[0])
}

export function layoutCaseGraph(nodes: CaseGraphNode[], edges: CaseGraphEdge[]) {
  const g = new Graph({ multigraph: true })
  g.setGraph({ rankdir: 'LR', nodesep: 16, ranksep: 70, marginx: 16, marginy: 16 })
  g.setDefaultEdgeLabel(() => ({}))
  const ids = new Set(nodes.map((n) => n.id))
  for (const n of nodes) g.setNode(n.id, { ...SIZE[n.type] })
  for (const e of edges) if (ids.has(e.source) && ids.has(e.target) && e.source !== e.target) g.setEdge(e.source, e.target, {}, e.id)
  layout(g)
  const pos = new Map<string, { x: number; y: number }>()
  for (const n of nodes) {
    const p = g.node(n.id) as { x: number; y: number }
    pos.set(n.id, { x: p.x, y: p.y })
  }
  const paths = new Map<string, { x: number; y: number }[]>()
  for (const e of edges) {
    const ge = g.edge({ v: e.source, w: e.target, name: e.id }) as { points?: { x: number; y: number }[] } | undefined
    if (ge?.points) paths.set(e.id, ge.points)
  }
  const gg = g.graph() as { width?: number; height?: number }
  return { pos, paths, w: gg.width ?? 0, h: gg.height ?? 0 }
}

export default function KnowledgeGraphView({ graph, caseId, caseName, onOpenEvent }: {
  graph: CaseGraph | null | undefined
  caseId: string
  caseName: string
  /** Open an event/order node in the event drawer. */
  onOpenEvent?: (eventId: string) => void
}) {
  const [types, setTypes] = useState<Set<CaseNodeType>>(() => new Set(ALL_TYPES))
  const [yearFrom, setYearFrom] = useState('')
  const [yearTo, setYearTo] = useState('')
  const [picked, setPicked] = useState<{ kind: 'node' | 'edge'; id: string } | null>(null)
  const [hover, setHover] = useState<string | null>(null)

  const years = useMemo(() => {
    const ys = (graph?.nodes ?? []).map((n) => yearOf(n.date)).filter((y): y is number => y != null)
    return ys.length ? { min: Math.min(...ys), max: Math.max(...ys) } : null
  }, [graph])

  const { nodes, edges } = useMemo(() => {
    if (!graph) return { nodes: [] as CaseGraphNode[], edges: [] as CaseGraphEdge[] }
    const from = yearFrom ? Number(yearFrom) : null
    const to = yearTo ? Number(yearTo) : null
    const keep = graph.nodes.filter((n) => {
      if (!types.has(n.type)) return false
      const y = yearOf(n.date)
      if (y == null) return true
      return (from == null || y >= from) && (to == null || y <= to)
    })
    const ids = new Set(keep.map((n) => n.id))
    return { nodes: keep, edges: graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) }
  }, [graph, types, yearFrom, yearTo])

  const laid = useMemo(() => layoutCaseGraph(nodes, edges), [nodes, edges])
  const byId = useMemo(() => new Map((graph?.nodes ?? []).map((n) => [n.id, n])), [graph])

  const wrapRef = useRef<HTMLDivElement>(null)
  const width = useElementWidth(wrapRef)
  const height = Math.min(VIEW_H, Math.max(260, laid.h + 32))
  const fitView = useCallback(() => {
    const k = clamp(Math.min((width - 24) / (laid.w || 1), (height - 24) / (laid.h || 1)), 0.2, 1)
    return { k, x: (width - laid.w * k) / 2, y: (height - laid.h * k) / 2 }
  }, [width, height, laid])
  const [view, setView] = useState(fitView)
  useEffect(() => setView(fitView()), [fitView])
  const zoomAt = useCallback((px: number, py: number, f: number) => setView((v) => {
    const k = clamp(v.k * f, 0.2, 2.5)
    return { k, x: px - ((px - v.x) / v.k) * k, y: py - ((py - v.y) / v.k) * k }
  }), [])
  useEffect(() => {
    const el = wrapRef.current?.querySelector('[data-kg-plot]') as HTMLElement | null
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
  const markerId = 'kg-arrow-' + useId().replace(/[^a-zA-Z0-9_-]/g, '')

  const focusNode = hover ?? (picked?.kind === 'node' ? picked.id : null)
  const near = useMemo(() => {
    if (!focusNode) return null
    const s = new Set([focusNode])
    for (const e of edges) {
      if (e.source === focusNode) s.add(e.target)
      if (e.target === focusNode) s.add(e.source)
    }
    return s
  }, [focusNode, edges])

  if (!graph) {
    return (
      <p role="status" className="rounded-lg border border-dashed border-border p-6 text-center text-sm text-muted-foreground" data-testid="kg-empty">
        The case graph has not been built for this judgment yet. Use <strong>Re-extract events</strong> in the menu to build it from the indexed passages.
      </p>
    )
  }

  const toggleType = (t: CaseNodeType) => setTypes((s) => {
    const n = new Set(s)
    if (n.has(t)) n.delete(t)
    else n.add(t)
    return n
  })
  const counts = graph.nodes.reduce<Record<string, number>>((m, n) => ({ ...m, [n.type]: (m[n.type] ?? 0) + 1 }), {})
  const pathOf = (pts: { x: number; y: number }[]) => pts.map((p, i) => `${i ? 'L' : 'M'}${p.x} ${p.y}`).join(' ')
  const selectedNode = picked?.kind === 'node' ? byId.get(picked.id) ?? null : null
  const selectedEdge = picked?.kind === 'edge' ? graph.edges.find((e) => e.id === picked.id) ?? null : null

  return (
    <div ref={wrapRef} className="space-y-2" data-testid="knowledge-graph">
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Node types">
        {ALL_TYPES.filter((t) => counts[t]).map((t) => (
          <button key={t} type="button" aria-pressed={types.has(t)} onClick={() => toggleType(t)}
            className={cn('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
              types.has(t) ? 'border-foreground/40 bg-accent text-foreground' : 'border-border text-muted-foreground line-through')}>
            <span className="h-2.5 w-2.5 border" aria-hidden="true"
              style={{ background: NODE_STYLE[t].fill, borderColor: NODE_STYLE[t].stroke, borderRadius: NODE_STYLE[t].rx > 8 ? 999 : 2 }} />
            {NODE_TYPE_LABEL[t]} ({counts[t]})
          </button>
        ))}
        {years && (
          <span className="ml-auto inline-flex items-center gap-1 text-xs text-muted-foreground">
            <label htmlFor="kg-from">Years</label>
            <input id="kg-from" inputMode="numeric" placeholder={String(years.min)} value={yearFrom} onChange={(e) => setYearFrom(e.target.value.replace(/\D/g, '').slice(0, 4))}
              className="w-14 rounded border border-border bg-background px-1.5 py-0.5 text-xs" aria-label="From year" />
            –
            <input inputMode="numeric" placeholder={String(years.max)} value={yearTo} onChange={(e) => setYearTo(e.target.value.replace(/\D/g, '').slice(0, 4))}
              className="w-14 rounded border border-border bg-background px-1.5 py-0.5 text-xs" aria-label="To year" />
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
        {Object.entries(BASIS_LABEL).map(([b, l]) => (
          <span key={b} className="inline-flex items-center gap-1.5">
            <svg width="26" height="8" aria-hidden="true"><line x1="1" y1="4" x2="25" y2="4" style={{ stroke: 'hsl(var(--muted-foreground))', strokeWidth: 1.5, strokeDasharray: BASIS_DASH[b] }} /></svg>
            {l.split(' — ')[0].replace(' (parties, bench, court)', '')}
          </span>
        ))}
        <div className="ml-auto flex items-center gap-1" role="group" aria-label="Zoom">
          <KBtn label="Zoom out" onClick={() => zoomAt(width / 2, height / 2, 1 / 1.3)}><ZoomOut className="h-3.5 w-3.5" /></KBtn>
          <span className="w-10 text-center tabular-nums">{Math.round(view.k * 100)}%</span>
          <KBtn label="Zoom in" onClick={() => zoomAt(width / 2, height / 2, 1.3)}><ZoomIn className="h-3.5 w-3.5" /></KBtn>
          <KBtn label="Fit graph" onClick={() => setView(fitView())}><Maximize2 className="h-3.5 w-3.5" /></KBtn>
        </div>
      </div>

      <div className="relative overflow-hidden rounded-lg border border-border bg-card" data-kg-plot style={{ height }}>
        {nodes.length === 0 ? (
          <p role="status" className="p-6 text-center text-sm text-muted-foreground">No nodes match these filters.</p>
        ) : (
          <svg width={width} height={height} role="group"
            aria-label={`Case knowledge graph: ${nodes.length} nodes and ${edges.length} relationships. Drag to pan, Ctrl + scroll to zoom.`}
            className="block cursor-grab select-none touch-none active:cursor-grabbing"
            onPointerDown={(e) => {
              if ((e.target as Element).closest('[data-kg-node],[data-kg-edge]')) return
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
              <marker id={markerId} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
                <path d="M0 0 L10 5 L0 10 z" style={{ fill: 'hsl(var(--muted-foreground))' }} />
              </marker>
            </defs>
            <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
              {edges.map((e) => {
                const pts = laid.paths.get(e.id)
                if (!pts) return null
                const on = picked?.kind === 'edge' && picked.id === e.id
                const faded = near && !(near.has(e.source) && near.has(e.target))
                const mid = pts[Math.floor(pts.length / 2)]
                const showLabel = on || (near && !faded) || e.type !== 'EVENT_PRECEDES_EVENT'
                return (
                  <g key={e.id} data-kg-edge={e.id} role="button" tabIndex={0}
                    aria-label={`${byId.get(e.source)?.label} ${e.label} ${byId.get(e.target)?.label}. ${BASIS_LABEL[e.basis] ?? e.basis}.`}
                    onClick={() => setPicked({ kind: 'edge', id: e.id })}
                    onKeyDown={(k) => { if (k.key === 'Enter' || k.key === ' ') { k.preventDefault(); setPicked({ kind: 'edge', id: e.id }) } }}
                    className="cursor-pointer focus:outline-none" style={{ opacity: faded ? 0.18 : 1 }}>
                    <path d={pathOf(pts)} fill="none" style={{ stroke: 'transparent', strokeWidth: 12 }} />
                    <path d={pathOf(pts)} fill="none" markerEnd={`url(#${markerId})`}
                      style={{ stroke: on ? 'hsl(var(--ring))' : 'hsl(var(--muted-foreground))', strokeWidth: on ? 2.4 : 1.2, strokeDasharray: BASIS_DASH[e.basis] }} />
                    {showLabel && mid && (
                      <text x={mid.x} y={mid.y - 4} textAnchor="middle" className="fill-muted-foreground" style={{ fontSize: 10, paintOrder: 'stroke', stroke: 'hsl(var(--card))', strokeWidth: 3 }}>
                        {e.label.length > 34 ? e.label.slice(0, 33) + '…' : e.label}
                      </text>
                    )}
                  </g>
                )
              })}
              {nodes.map((n) => {
                const p = laid.pos.get(n.id)!
                const { w, h } = SIZE[n.type]
                const st = NODE_STYLE[n.type]
                const on = picked?.kind === 'node' && picked.id === n.id
                const faded = near && !near.has(n.id)
                const sub = n.type === 'order' || n.type === 'event' ? nodeDate(n) : n.role ? n.role.replace(/_/g, ' ') : NODE_TYPE_LABEL[n.type]
                return (
                  <g key={n.id} data-kg-node={n.id} data-node-type={n.type} role="button" tabIndex={0}
                    aria-label={`${NODE_TYPE_LABEL[n.type]}: ${n.label}${sub ? `, ${sub}` : ''}`}
                    aria-pressed={on}
                    transform={`translate(${p.x - w / 2} ${p.y - h / 2})`}
                    onClick={() => setPicked({ kind: 'node', id: n.id })}
                    onKeyDown={(k) => { if (k.key === 'Enter' || k.key === ' ') { k.preventDefault(); setPicked({ kind: 'node', id: n.id }) } }}
                    onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(null)}
                    className="cursor-pointer focus:outline-none" style={{ opacity: faded ? 0.3 : 1, transition: 'opacity 150ms' }}>
                    <rect width={w} height={h} rx={Math.min(st.rx, h / 2)}
                      style={{ fill: st.fill, stroke: on ? 'hsl(var(--ring))' : st.stroke, strokeWidth: on ? 2.5 : 1.2,
                        strokeDasharray: (n.type === 'order' || n.type === 'event') && !n.date ? '4 3' : n.date_qualifier === 'approximate' ? '1.5 2.5' : undefined }} />
                    <text x={10} y={h / 2 - (sub ? 4 : -4)} className="fill-foreground" style={{ fontSize: 12, fontWeight: n.type === 'case' || n.type === 'court' ? 600 : 500 }}>
                      {n.label.length > 28 ? n.label.slice(0, 27) + '…' : n.label}
                    </text>
                    {sub && <text x={10} y={h / 2 + 12} className="fill-muted-foreground" style={{ fontSize: 10 }}>{sub}</text>}
                  </g>
                )
              })}
            </g>
          </svg>
        )}
      </div>

      {graph.notes.length > 0 && (
        <ul className="space-y-0.5 text-[11px] text-muted-foreground" aria-label="Notes on this graph">
          {graph.notes.map((t) => <li key={t} className="flex gap-1.5"><Info className="mt-0.5 h-3 w-3 flex-shrink-0" aria-hidden="true" />{t}</li>)}
        </ul>
      )}
      <p className="text-[11px] text-muted-foreground">
        Built by rules from this judgment’s text, not reviewed by a lawyer. Relationships are only drawn where the text (or its dates) supports them; open any node or arrow to see the passage it comes from.
      </p>

      {(selectedNode || selectedEdge) && (
        <section className="rounded-lg border border-border bg-card p-3 text-sm" data-testid="kg-details" aria-live="polite">
          <div className="mb-1 flex items-start justify-between gap-2">
            <h4 className="font-semibold">
              {selectedNode ? `${NODE_TYPE_LABEL[selectedNode.type]}: ${selectedNode.label}` : selectedEdge && (
                <>{byId.get(selectedEdge.source)?.label} <span className="font-normal text-muted-foreground">→ {selectedEdge.label} →</span> {byId.get(selectedEdge.target)?.label}</>
              )}
            </h4>
            <button type="button" aria-label="Close details" onClick={() => setPicked(null)} className="rounded p-0.5 text-muted-foreground hover:text-foreground"><X className="h-4 w-4" /></button>
          </div>
          {selectedNode && (
            <NodeDetails node={selectedNode} graph={graph} byId={byId} caseId={caseId} caseName={caseName}
              onPickEdge={(id) => setPicked({ kind: 'edge', id })} onOpenEvent={onOpenEvent} />
          )}
          {selectedEdge && (
            <div className="space-y-1.5">
              <p className="text-xs text-muted-foreground">
                {EDGE_TYPE_LABEL[selectedEdge.type] ?? selectedEdge.type} · <span data-testid="kg-basis">{BASIS_LABEL[selectedEdge.basis] ?? selectedEdge.basis}</span>
                {selectedEdge.cue && <> · cue “{selectedEdge.cue}”</>}
              </p>
              {selectedEdge.note && <p className="text-xs">{selectedEdge.note}</p>}
              {selectedEdge.reasoning && <p className="text-xs">{selectedEdge.reasoning}</p>}
              <Evidence items={selectedEdge.evidence} caseId={caseId} caseName={caseName} />
              <p className="flex flex-wrap gap-2 text-xs">
                {[selectedEdge.source, selectedEdge.target].map((id) => byId.get(id) && (
                  <button key={id} type="button" onClick={() => setPicked({ kind: 'node', id })} className="font-medium text-interactive-ink hover:underline">
                    {byId.get(id)!.label}
                  </button>
                ))}
              </p>
            </div>
          )}
        </section>
      )}
    </div>
  )
}

function NodeDetails({ node, graph, byId, caseId, caseName, onPickEdge, onOpenEvent }: {
  node: CaseGraphNode; graph: CaseGraph; byId: Map<string, CaseGraphNode>; caseId: string; caseName: string
  onPickEdge: (id: string) => void; onOpenEvent?: (id: string) => void
}) {
  const links = graph.edges.filter((e) => e.source === node.id || e.target === node.id)
  const isEvent = node.type === 'order' || node.type === 'event'
  return (
    <div className="space-y-1.5">
      {isEvent && (
        <p className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{nodeDate(node)}</span> · {nodeCertainty(node)}
          {node.confidence != null && <> · confidence {Math.round(node.confidence * 100)}%</>}
          {node.narrative_scope === 'cited_case' && <> · from a cited case’s facts</>}
        </p>
      )}
      {node.role && <p className="text-xs text-muted-foreground">Role: {node.role.replace(/_/g, ' ')}</p>}
      {node.citation && <p className="text-xs text-muted-foreground">Citation: {node.citation}</p>}
      {node.opinion && <p className="text-xs text-muted-foreground">Within the {node.opinion.kind} opinion of {node.opinion.author}</p>}
      {node.description && <p className="text-xs">{node.description}</p>}
      {node.evidence && <Evidence items={[node.evidence]} caseId={caseId} caseName={caseName} />}
      {isEvent && onOpenEvent && (
        <button type="button" onClick={() => onOpenEvent(node.id)} className="text-xs font-medium text-interactive-ink hover:underline">Open event details</button>
      )}
      {links.length > 0 && (
        <div>
          <p className="text-xs font-medium">Relationships ({links.length})</p>
          <ul className="mt-0.5 space-y-0.5 text-xs">
            {links.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => onPickEdge(e.id)} className="text-left hover:underline">
                  {byId.get(e.source)?.label} <span className="text-muted-foreground">{e.label}</span> {byId.get(e.target)?.label}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function Evidence({ items, caseId, caseName }: { items: CaseGraphEvidence[]; caseId: string; caseName: string }) {
  if (!items.length) return <p className="text-xs text-muted-foreground">No passage recorded for this relationship.</p>
  return (
    <ul className="space-y-1" aria-label="Evidence">
      {items.map((ev, i) => (
        <li key={i} className="rounded border-l-2 border-border bg-muted/30 px-2 py-1 text-xs" data-testid="kg-evidence">
          <q className="italic">{ev.text.length > 360 ? ev.text.slice(0, 359) + '…' : ev.text}</q>
          {ev.chunk_index != null && (
            <Link to={`/cases/${encodeURIComponent(caseId)}/source?passage=${ev.chunk_index}&name=${encodeURIComponent(caseName)}`}
              className="ml-2 inline-flex items-center gap-1 font-medium not-italic text-interactive-ink hover:underline">
              <FileText className="h-3 w-3" aria-hidden="true" /> Passage {ev.chunk_index}{ev.page_number ? `, p. ${ev.page_number}` : ''}
            </Link>
          )}
        </li>
      ))}
    </ul>
  )
}

function KBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick}
      className="rounded p-1 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
      {children}
    </button>
  )
}
