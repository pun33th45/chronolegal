import { useCallback, useEffect, useId, useMemo, useRef, useState, type RefObject } from 'react'
import { Link } from 'react-router-dom'
import { FileText, Maximize2, ZoomIn, ZoomOut, X } from 'lucide-react'
import type { LegalEvent, TemporalRelation } from '@/types'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { useElementWidth } from '@/hooks/useElementSize'
import { cn } from '@/utils/cn'
import { categoryColor, categoryLabel, dateCertainty, dateKind, eventTitle, formatDateLabel, formatInstant, pointPrecision, type EventCategory, type PointPrecision } from './eventModel'
import { clusterLane, longGaps, makeScale, timeTicks, type Cluster, type PlacedEvent, type ScaleMode, type TimelineModel } from './timelineModel'

const PAD_R = 20
const INNER = 22
const AXIS_H = 28
const GAP_H = 26
const LANE_H = 64
const CLUSTER_PX = 22
const DAY = 86_400_000
const CHAR_PX = 6.3

const SHORT_LANE: Record<EventCategory, string> = {
  filing: 'Filings', court: 'Court', judgment: 'Judgment', record: 'Evidence', custody: 'Custody', other: 'Other',
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
const truncate = (s: string, n: number) => (s.length <= n ? s : `${s.slice(0, Math.max(1, n - 1)).trimEnd()}…`)

export interface TimelineViewProps {
  model: TimelineModel
  relations: TemporalRelation[]
  selectedId: string | null
  onSelect: (id: string) => void
  /** Events to fade (outside the chat highlight / search). */
  isDimmed: (id: string) => boolean
  highlighted: Set<string> | null
  conflictIds: Set<string>
  showAllRelations: boolean
  svgRef: RefObject<SVGSVGElement | null>
  /** Zoom to this time window when it changes (e.g. the chat's highlighted events). */
  focusSpan?: [number, number] | null
  /** Link to an event's supporting passage in the judgment (shown in the grouped-events list). */
  passageHref?: (e: LegalEvent) => string | null
}

/**
 * Case timeline: one lane per event category actually present, time on a
 * proportional (or compact, equal-step) axis with zoom, pan and a minimap.
 * Close events merge into "+n" clusters; long silences are annotated with
 * their length; relations appear for the hovered or selected event.
 */
export function TimelineView({
  model, relations, selectedId, onSelect, isDimmed, highlighted, conflictIds, showAllRelations, svgRef, focusSpan, passageHref,
}: TimelineViewProps) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const plotRef = useRef<HTMLDivElement>(null)
  // Per-instance SVG ids (clip path, arrowheads): chat renders one timeline per
  // temporal answer, and fixed ids would make them resolve each other's defs.
  const uid = 'tl' + useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const width = useElementWidth(wrapRef)
  const narrow = width < 640
  const gutter = narrow ? 84 : 184
  const plotW = Math.max(120, width - gutter - PAD_R)
  const innerW = plotW - 2 * INNER

  const [mode, setMode] = useState<ScaleMode>('proportional')
  const scale = useMemo(() => makeScale(model, mode, innerW), [model, mode, innerW])
  const span = Math.max(model.max - model.min, DAY)
  const kMax = Math.min(5000, Math.max(1, mode === 'compact' ? (model.anchors.length * 150) / innerW : ((span / DAY) * 28) / innerW))

  const [view, setView] = useState({ k: 1, tx: 0 })
  const clampView = useCallback(
    (k: number, tx: number) => {
      const kk = clamp(k, 1, kMax)
      return { k: kk, tx: clamp(tx, innerW - innerW * kk, 0) }
    },
    [innerW, kMax],
  )
  useEffect(() => setView({ k: 1, tx: 0 }), [mode, model])

  const zoomAt = useCallback(
    (px: number, factor: number) =>
      setView((v) => {
        const base = (px - v.tx) / v.k
        const k = clamp(v.k * factor, 1, kMax)
        return clampView(k, px - base * k)
      }),
    [clampView, kMax],
  )
  const panBy = useCallback((dx: number) => setView((v) => clampView(v.k, v.tx + dx)), [clampView])
  const frame = useCallback(
    (t0: number, t1: number) => {
      const x0 = scale.x(t0)
      const x1 = scale.x(t1)
      const k = clamp((innerW * 0.7) / Math.max(x1 - x0, 1), 1, kMax)
      setView(clampView(k, innerW / 2 - (k * (x0 + x1)) / 2))
    },
    [scale, innerW, kMax, clampView],
  )
  useEffect(() => {
    if (focusSpan) frame(focusSpan[0], focusSpan[1])
  }, [focusSpan, frame])

  // Ctrl/⌘ + wheel (and trackpad pinch) zooms; horizontal / shift + wheel pans.
  // A plain vertical wheel keeps scrolling the page.
  useEffect(() => {
    const el = plotRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault()
        zoomAt(e.clientX - el.getBoundingClientRect().left - gutter - INNER, Math.exp(-e.deltaY * 0.0025))
      } else if (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
        e.preventDefault()
        panBy(-(e.shiftKey ? e.deltaY : e.deltaX))
      }
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [zoomAt, panBy, gutter])

  const sx = useCallback((t: number) => gutter + INNER + scale.x(t) * view.k + view.tx, [gutter, scale, view])
  const laneY = (i: number) => AXIS_H + GAP_H + i * LANE_H + LANE_H / 2
  const height = AXIS_H + GAP_H + model.lanes.length * LANE_H + 8
  const plotLeft = gutter
  const plotRight = gutter + plotW

  // ── Marks (events and clusters) currently in view ──
  const marks = useMemo(() => {
    const out: (Cluster & { y: number; key: string })[] = []
    model.lanes.forEach((lane, li) => {
      const items = model.placed
        .filter((p) => p.category === lane)
        .map((p) => ({ p, x: sx(p.t) }))
        .filter((it) => it.x >= plotLeft - 4 && it.x <= plotRight + 4)
      for (const c of clusterLane(items, CLUSTER_PX)) {
        out.push({ ...c, y: laneY(li), key: c.items.map((i) => i.event.event_id).join(',') })
      }
    })
    return out.sort((a, b) => a.x - b.x || a.y - b.y)
  }, [model, sx, plotLeft, plotRight])

  const posOf = useMemo(() => {
    const m = new Map<string, { x: number; y: number }>()
    for (const mk of marks) for (const it of mk.items) m.set(it.event.event_id, { x: mk.x, y: mk.y })
    return m
  }, [marks])

  // Room for a label: up to the next mark in the same lane.
  const labelRoom = useMemo(() => {
    const room = new Map<string, number>()
    const byLane = new Map<number, typeof marks>()
    for (const mk of marks) byLane.set(mk.y, [...(byLane.get(mk.y) ?? []), mk])
    for (const list of byLane.values()) {
      list.forEach((mk, i) => {
        const next = list[i + 1]
        room.set(mk.key, Math.min(210, (next ? next.x - 16 : plotRight - 6) - (mk.x + 12)))
      })
    }
    return room
  }, [marks, plotRight])

  // ── Interaction state ──
  const [hover, setHover] = useState<{ p: PlacedEvent; x: number; y: number } | null>(null)
  const [popover, setPopover] = useState<{ x: number; y: number; items: PlacedEvent[] } | null>(null)
  const [focusKey, setFocusKey] = useState<string | null>(null)
  const markRefs = useRef(new Map<string, SVGGElement>())
  const activeKey = marks.find((m) => m.key === focusKey)?.key
    ?? marks.find((m) => selectedId && m.key.split(',').includes(selectedId))?.key
    ?? marks[0]?.key

  const focusMark = (key: string | undefined) => {
    if (!key) return
    setFocusKey(key)
    requestAnimationFrame(() => markRefs.current.get(key)?.focus())
  }
  const openMark = (mk: Cluster) => {
    if (mk.items.length === 1) {
      onSelect(mk.items[0].event.event_id)
      return
    }
    // A group always opens as a list of its events (each with date, certainty, category,
    // confidence and source); zooming in is offered there when they are on different dates.
    setPopover({ x: mk.x, y: laneY(model.lanes.indexOf(mk.lane)), items: mk.items })
  }

  // Drag to pan.
  const drag = useRef<{ x: number; tx: number } | null>(null)

  const focusId = hover?.p.event.event_id ?? selectedId
  const shownRelations = useMemo(
    () => (showAllRelations ? relations : focusId ? relations.filter((r) => r.source === focusId || r.target === focusId) : []),
    [relations, showAllRelations, focusId],
  )

  // ── Axis ──
  // Compact-axis labels say no more than the judgment: the finest precision stated by an event at that time.
  const anchorPrecision = useMemo(() => {
    const rank: Record<PointPrecision, number> = { year: 0, month: 1, day: 2 }
    const m = new Map<number, PointPrecision>()
    for (const p of model.placed) {
      const pr = p.date ? pointPrecision(p.event.event_date) : null
      const cur = m.get(p.t)
      if (pr && (!cur || rank[pr] > rank[cur])) m.set(p.t, pr)
    }
    return m
  }, [model])
  const ticks = useMemo(() => {
    if (mode === 'compact') {
      let lastX = -Infinity
      return model.anchors
        .map((t) => ({ t, x: sx(t), label: formatInstant(t, anchorPrecision.get(t) ?? 'year'), major: false }))
        .filter((tk) => {
          if (tk.x < plotLeft + INNER - 2 || tk.x > plotRight - INNER + 2 || tk.x - lastX < 84) return false
          lastX = tk.x
          return true
        })
    }
    const t0 = scale.t((plotLeft - gutter - INNER - view.tx) / view.k)
    const t1 = scale.t((plotRight - gutter - INNER - view.tx) / view.k)
    const pxPerMs = (innerW * view.k) / span
    return timeTicks(t0, t1, pxPerMs, narrow ? 56 : 76, new Date(model.min).getUTCFullYear())
      .map((tk) => ({ ...tk, x: sx(tk.t) }))
      .filter((tk) => tk.x > plotLeft + 16 && tk.x < plotRight - 16)
  }, [mode, model.anchors, model.min, anchorPrecision, sx, plotLeft, plotRight, scale, gutter, view, innerW, span, narrow])

  const gaps = useMemo(() => longGaps(model.placed), [model.placed])

  if (!model.placed.length) {
    return (
      <p className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground">
        None of the shown events has a stated date, so there is nothing to place on a time axis. They are listed below.
      </p>
    )
  }

  const pct = Math.round(view.k * 100)

  return (
    <div ref={wrapRef} className="space-y-2" data-testid="timeline-view">
      <div className="flex flex-wrap items-center gap-2">
        <SegmentedControl
          label="Time scale"
          size="sm"
          value={mode}
          onChange={setMode}
          segments={[
            { value: 'proportional', label: 'Proportional', title: 'Distance on the axis = time elapsed' },
            { value: 'compact', label: 'Compact', title: 'Equal spacing per date; long gaps are labelled' },
          ]}
        />
        <div className="ml-auto flex items-center gap-1" role="group" aria-label="Zoom">
          <span className="mr-2 hidden text-[11px] text-muted-foreground md:inline">Ctrl + scroll to zoom · drag to pan</span>
          <IconButton label="Zoom out" onClick={() => zoomAt(innerW / 2, 1 / 1.6)} disabled={view.k <= 1}>
            <ZoomOut className="h-3.5 w-3.5" />
          </IconButton>
          <span className="w-12 text-center text-[11px] tabular-nums text-muted-foreground" aria-live="polite">{pct}%</span>
          <IconButton label="Zoom in" onClick={() => zoomAt(innerW / 2, 1.6)} disabled={view.k >= kMax}>
            <ZoomIn className="h-3.5 w-3.5" />
          </IconButton>
          <IconButton label="Fit whole timeline" onClick={() => setView({ k: 1, tx: 0 })} disabled={view.k === 1}>
            <Maximize2 className="h-3.5 w-3.5" />
          </IconButton>
        </div>
      </div>

      {/* The plot clips its marks; the hover card and same-date list sit outside the clip so a
          one- or two-lane plot (≈ 126 / 190 px tall) does not cut them off. */}
      <div className="relative">
      <div
        ref={plotRef}
        className="relative overflow-hidden rounded-lg border border-border bg-card"
        data-export-bg
        tabIndex={-1}
        onKeyDown={(e) => {
          if (e.key === '+' || e.key === '=') zoomAt(innerW / 2, 1.4)
          else if (e.key === '-') zoomAt(innerW / 2, 1 / 1.4)
          else if (e.key === '0') setView({ k: 1, tx: 0 })
          else if (e.key === 'Escape') setPopover(null)
        }}
      >
        <svg
          ref={svgRef}
          width={width}
          height={height}
          role="group"
          aria-label={`Timeline of ${model.placed.length} dated events across ${model.lanes.length} categories. Use the arrow keys to move between events.`}
          className={cn('block select-none', view.k > 1 && 'cursor-grab active:cursor-grabbing')}
          onPointerDown={(e) => {
            if ((e.target as Element).closest('[data-mark]')) return
            drag.current = { x: e.clientX, tx: view.tx }
            ;(e.currentTarget as Element).setPointerCapture?.(e.pointerId)
            setPopover(null)
          }}
          onPointerMove={(e) => {
            if (drag.current) setView(clampView(view.k, drag.current.tx + e.clientX - drag.current.x))
          }}
          onPointerUp={() => { drag.current = null }}
          onPointerCancel={() => { drag.current = null }}
        >
          <defs>
            <clipPath id={`${uid}-plot`}><rect x={plotLeft} y={0} width={plotW} height={height} /></clipPath>
            <marker id={`${uid}-arrow-cue`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0 0 L10 5 L0 10 z" style={{ fill: 'hsl(var(--ring))' }} />
            </marker>
            <marker id={`${uid}-arrow-date`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0 0 L10 5 L0 10 z" style={{ fill: 'hsl(var(--muted-foreground))' }} />
            </marker>
          </defs>

          {/* Lane bands: a faint alternate fill plus a neutral hairline between lanes. */}
          {model.lanes.map((lane, i) => (
            <g key={lane}>
              <rect x={0} y={AXIS_H + GAP_H + i * LANE_H} width={width} height={LANE_H}
                style={{ fill: i % 2 ? 'hsl(var(--surface-sunken) / 0.7)' : 'transparent' }} />
              {i > 0 && (
                <line x1={0} x2={width} y1={AXIS_H + GAP_H + i * LANE_H} y2={AXIS_H + GAP_H + i * LANE_H}
                  style={{ stroke: 'hsl(var(--border))' }} />
              )}
            </g>
          ))}

          <g clipPath={`url(#${uid}-plot)`}>
            {/* Grid + tick labels */}
            {ticks.map((tk) => (
              <g key={`${tk.t}`}>
                <line x1={tk.x} x2={tk.x} y1={AXIS_H - 4} y2={height - 6}
                  style={{ stroke: 'hsl(var(--border))', strokeDasharray: tk.major ? undefined : '2 4' }} />
                <text x={tk.x} y={AXIS_H - 10} textAnchor="middle" style={{ fontSize: 11, fill: 'hsl(var(--muted-foreground))', fontWeight: tk.major ? 600 : 400 }}>
                  {tk.label}
                </text>
              </g>
            ))}

            {/* Gap annotations */}
            {gaps.map((g) => {
              const x0 = sx(g.from.t)
              const x1 = sx(g.to.t)
              const labelW = g.label.length * CHAR_PX + 14
              if (x1 - x0 < labelW + 16) return null
              const y = AXIS_H + GAP_H / 2
              const mid = (Math.max(x0, plotLeft) + Math.min(x1, plotRight)) / 2
              return (
                <g key={`${g.from.event.event_id}-${g.to.event.event_id}`} aria-hidden="true">
                  <path d={`M${x0 + 4} ${y - 4} V${y} H${x1 - 4} V${y - 4}`} fill="none" style={{ stroke: 'hsl(var(--muted-foreground) / 0.6)' }} />
                  <rect x={mid - labelW / 2} y={y - 9} width={labelW} height={18} rx={9}
                    style={{ fill: 'hsl(var(--card))', stroke: 'hsl(var(--border))' }} />
                  <text x={mid} y={y + 4} textAnchor="middle" style={{ fontSize: 11, fill: 'hsl(var(--muted-foreground))' }}>{g.label}</text>
                  <title>{`${g.label} between ${eventTitle(g.from.event)} and ${eventTitle(g.to.event)} with no dated event in between`}</title>
                </g>
              )
            })}

            {/* Imprecise dates as a bar over the stated interval */}
            {marks.flatMap((mk) =>
              mk.items.length === 1 && mk.items[0].tEnd > mk.items[0].t
                ? [(() => {
                    const p = mk.items[0]
                    const x0 = sx(p.t)
                    const x1 = sx(p.tEnd)
                    if (x1 - x0 < 3) return null
                    return <rect key={`r-${mk.key}`} x={x0} y={mk.y - 4} width={x1 - x0} height={8} rx={4}
                      style={{ fill: categoryColor(p.category, 0.22) }} />
                  })()]
                : [],
            )}

            {/* Relations */}
            {shownRelations.map((r, i) => {
              const a0 = posOf.get(r.source)
              const b0 = posOf.get(r.target)
              if (!a0 || !b0 || (a0.x === b0.x && a0.y === b0.y)) return null
              const [a, b] = r.relation === 'AFTER' || r.relation === 'DURING' ? [b0, a0] : [a0, b0]
              const dx = b.x - a.x
              const h = Math.min(40, Math.abs(dx) / 3) + 10
              const d = Math.abs(dx) < 4
                ? `M${a.x} ${a.y} L${b.x} ${b.y}`
                : `M${a.x} ${a.y} C${a.x + dx * 0.3} ${a.y - h} ${b.x - dx * 0.3} ${b.y - h} ${b.x} ${b.y}`
              const stated = r.basis === 'textual_cue'
              const directed = r.relation !== 'SIMULTANEOUS' && r.relation !== 'OVERLAP'
              return (
                <path key={i} d={d} fill="none"
                  markerEnd={directed ? `url(#${uid}-arrow-${stated ? 'cue' : 'date'})` : undefined}
                  style={{
                    stroke: stated ? 'hsl(var(--ring))' : 'hsl(var(--muted-foreground))',
                    strokeWidth: stated ? 1.8 : 1.2,
                    strokeDasharray: stated ? undefined : '4 3',
                    opacity: showAllRelations && focusId && r.source !== focusId && r.target !== focusId ? 0.25 : 0.9,
                  }}>
                  <title>{stated ? `Order stated in the judgment (“${r.cue}”)` : `Order computed from the dates: ${r.evidence}`}</title>
                </path>
              )
            })}

            {/* Events and clusters */}
            {marks.map((mk) => {
              const single = mk.items.length === 1 ? mk.items[0] : null
              const ids = mk.items.map((i) => i.event.event_id)
              const color = categoryColor(mk.lane)
              const isSel = !!selectedId && ids.includes(selectedId)
              const isHl = !!highlighted && ids.some((id) => highlighted.has(id))
              const dim = ids.every((id) => isDimmed(id))
              const conflict = ids.some((id) => conflictIds.has(id))
              const room = labelRoom.get(mk.key) ?? 0
              const chars = Math.floor(room / CHAR_PX)
              const title = single ? eventTitle(single.event) : `${mk.items.length} events`
              const dateText = single ? (single.date ? formatDateLabel(single.event.event_date) : 'placed by the text') : ''
              const label = single
                ? `${title}, ${single.date ? formatDateLabel(single.event.event_date) : 'no stated date, placed by the judgment’s wording'}. Open details.`
                : `${mk.items.length} events close together: ${mk.items.map((i) => eventTitle(i.event)).join('; ')}. List them.`
              // The visible, shortened label is drawn beside the button, not inside it: inside,
              // its truncated text would not match the button's full accessible name (WCAG 2.5.3).
              // A transparent hit area keeps the label clickable.
              return (
                <g key={mk.key} transform={`translate(${mk.x}, ${mk.y})`} style={{ opacity: dim ? 0.22 : 1, transition: 'opacity 150ms' }}>
                <g
                  ref={(el) => { if (el) markRefs.current.set(mk.key, el); else markRefs.current.delete(mk.key) }}
                  data-mark
                  data-event-ids={ids.join(',')}
                  role="button"
                  tabIndex={mk.key === activeKey ? 0 : -1}
                  aria-label={label}
                  aria-pressed={single ? isSel : undefined}
                  className="cursor-pointer outline-none [&:focus-visible_.focus-ring]:opacity-100"
                  onClick={() => openMark(mk)}
                  onFocus={() => {
                    setFocusKey(mk.key)
                    if (single) setHover({ p: single, x: mk.x, y: mk.y })
                  }}
                  onBlur={() => setHover(null)}
                  onMouseEnter={() => single && setHover({ p: single, x: mk.x, y: mk.y })}
                  onMouseLeave={() => setHover(null)}
                  onKeyDown={(e) => {
                    const i = marks.findIndex((m) => m.key === mk.key)
                    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); e.stopPropagation(); focusMark(marks[i + 1]?.key) }
                    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); focusMark(marks[i - 1]?.key) }
                    else if (e.key === 'Home') { e.preventDefault(); focusMark(marks[0]?.key) }
                    else if (e.key === 'End') { e.preventDefault(); focusMark(marks[marks.length - 1]?.key) }
                    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openMark(mk) }
                  }}
                >
                  {chars >= 7 && <rect x={-8} y={-14} width={room + 16} height={30} fill="transparent" />}
                  <circle className="focus-ring" r={16} fill="none" opacity={0} style={{ stroke: 'hsl(var(--ring))', strokeWidth: 2 }} />
                  {conflict && <circle r={single ? 11 : 16} fill="none" style={{ stroke: 'hsl(var(--destructive))', strokeWidth: 2.2 }} />}
                  {isHl && !conflict && <circle r={single ? 10.5 : 15.5} fill="none" style={{ stroke: 'hsl(var(--interactive))', strokeWidth: 2 }} />}
                  {isSel && <circle r={single ? 13.5 : 18} fill="none" style={{ stroke: 'hsl(var(--foreground))', strokeWidth: 1.6 }} />}
                  {single && single.date && single.event.date_qualifier === 'approximate' && (
                    <circle r={10} fill="none" data-approximate style={{ stroke: color, strokeWidth: 1.4, strokeDasharray: '1.5 2.5' }} />
                  )}
                  {single ? (
                    <circle
                      r={6.5}
                      style={{
                        fill: single.placedBy ? 'hsl(var(--card))' : color,
                        stroke: color,
                        strokeWidth: single.placedBy || single.event.narrative_scope === 'cited_case' ? 2 : 0,
                        strokeDasharray: single.placedBy ? '2.5 2' : undefined,
                        opacity: single.event.narrative_scope === 'cited_case' ? 0.6 : 1,
                      }}
                    />
                  ) : (
                    <>
                      <circle r={12} style={{ fill: categoryColor(mk.lane, 0.16), stroke: color, strokeWidth: 1.5 }} />
                      <text aria-hidden="true" y={4} textAnchor="middle" style={{ fontSize: 11, fontWeight: 700, fill: 'hsl(var(--foreground))' }}>
                        {mk.items.length}
                      </text>
                    </>
                  )}
                </g>
                  {chars >= 7 && (
                    <g aria-hidden="true" pointerEvents="none">
                      <text x={single ? 12 : 18} y={single ? -2 : 4} style={{ fontSize: 12, fontWeight: isSel ? 600 : 500, fill: 'hsl(var(--foreground))' }}>
                        {truncate(single ? title : `+${mk.items.length} events`, chars)}
                      </text>
                      {single && (
                        <text x={12} y={12} style={{ fontSize: 10.5, fill: 'hsl(var(--muted-foreground))' }}>
                          {truncate(dateText, Math.floor(chars * 1.1))}
                        </text>
                      )}
                    </g>
                  )}
                </g>
              )
            })}
          </g>

          {/* Fixed lane gutter (drawn last so the plot scrolls under it) */}
          <rect x={0} y={0} width={gutter} height={height} style={{ fill: 'hsl(var(--card))' }} />
          <line x1={gutter} x2={gutter} y1={0} y2={height} style={{ stroke: 'hsl(var(--border))' }} />
          {model.lanes.map((lane, i) => {
            const n = model.placed.filter((p) => p.category === lane).length
            return (
              <g key={lane} transform={`translate(12, ${laneY(i)})`}>
                <circle r={5} cx={5} style={{ fill: categoryColor(lane) }} />
                <text x={16} y={4} style={{ fontSize: 12, fontWeight: 600, fill: 'hsl(var(--foreground))' }}>
                  {narrow ? SHORT_LANE[lane] : categoryLabel(lane)}
                </text>
                {!narrow && (
                  <text x={16} y={19} style={{ fontSize: 10.5, fill: 'hsl(var(--muted-foreground))' }}>
                    {n} on the timeline
                  </text>
                )}
              </g>
            )
          })}
        </svg>
      </div>

        {hover && !popover && <HoverCard p={hover.p} x={hover.x} y={hover.y} width={width} />}
        {popover && (
          <div
            role="dialog"
            aria-label="Events on the same date"
            onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); setPopover(null) } }}
            data-testid="cluster-list"
            className="absolute z-dropdown w-[min(22rem,calc(100%-16px))] rounded-lg border border-border bg-popover p-2 text-popover-foreground shadow-lg"
            style={{ left: clamp(popover.x - 176, 8, Math.max(8, width - 360)), top: popover.y + 18 }}
          >
            <div className="mb-1 flex items-center justify-between gap-2 px-1">
              <p className="text-xs font-semibold">
                {popover.items.length} events
                {popover.items.every((i) => i.t === popover.items[0].t)
                  ? ` · ${formatDateLabel(popover.items[0].event.event_date) || 'same position'}`
                  : ` · ${formatDateLabel(popover.items[0].event.event_date)} – ${formatDateLabel(popover.items[popover.items.length - 1].event.event_date)}`}
              </p>
              <div className="flex items-center gap-1">
                {popover.items.some((i) => i.t !== popover.items[0].t) && view.k < kMax && (
                  <button type="button" onClick={() => {
                    frame(Math.min(...popover.items.map((i) => i.t)), Math.max(...popover.items.map((i) => i.t)))
                    setPopover(null)
                  }} className="rounded px-1.5 py-0.5 text-[11px] font-medium text-interactive-ink hover:bg-accent">
                    Zoom to these
                  </button>
                )}
                <button type="button" aria-label="Close list" onClick={() => setPopover(null)} className="rounded p-0.5 text-muted-foreground hover:text-foreground">
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <ul className="max-h-72 space-y-1 overflow-auto">
              {popover.items.map((p) => {
                const href = passageHref?.(p.event)
                return (
                  <li key={p.event.event_id} className="rounded-md border border-border/60 px-2 py-1.5 text-xs" data-testid="cluster-item" data-date-kind={dateKind(p.event, !!p.placedBy)}>
                    <button
                      type="button"
                      autoFocus={p === popover.items[0]}
                      onClick={() => { onSelect(p.event.event_id); setPopover(null) }}
                      className="w-full text-left hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <span className="font-medium">{eventTitle(p.event)}</span>
                    </button>
                    <span className="block text-muted-foreground">
                      <span className="font-medium text-foreground">{p.date ? formatDateLabel(p.event.event_date) : 'no stated date'}</span>
                      {' · '}{dateCertainty(p.event, !!p.placedBy)}
                    </span>
                    <span className="block text-muted-foreground">
                      {categoryLabel(p.category)} · confidence {Math.round(p.event.confidence * 100)}%
                    </span>
                    <span className="mt-0.5 block line-clamp-2 text-foreground/90">{p.event.event_description}</span>
                    <span className="mt-1 flex gap-3">
                      <button type="button" onClick={() => { onSelect(p.event.event_id); setPopover(null) }} className="font-medium text-interactive-ink hover:underline">
                        Details
                      </button>
                      {href && (
                        <Link to={href} className="inline-flex items-center gap-1 font-medium text-interactive-ink hover:underline">
                          <FileText className="h-3 w-3" aria-hidden="true" /> Source passage
                        </Link>
                      )}
                    </span>
                  </li>
                )
              })}
            </ul>
          </div>
        )}
      </div>

      <Minimap
        model={model}
        scale={scale}
        view={view}
        offset={gutter}
        innerW={innerW}
        width={width}
        onCenter={(baseX) => setView((v) => clampView(v.k, innerW / 2 - baseX * v.k))}
      />
    </div>
  )
}

function HoverCard({ p, x, y, width }: { p: PlacedEvent; x: number; y: number; width: number }) {
  const left = clamp(x - 140, 8, width - 288)
  const above = y > 150
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-dropdown w-[280px] rounded-lg border border-border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-lg"
      style={{ left, top: above ? undefined : y + 20, bottom: above ? `calc(100% - ${y - 20}px)` : undefined }}
    >
      <p className="font-semibold">{eventTitle(p.event)}</p>
      <p className="text-muted-foreground">
        {p.date ? `${formatDateLabel(p.event.event_date)} · ${dateCertainty(p.event)}` : `No stated date: ${p.placedBy?.relation === 'SIMULTANEOUS' ? 'same time as' : 'ordered relative to'} ${eventTitle(p.placedBy!.antecedent)} (“${p.placedBy!.cue}”)`}
      </p>
      <p className="text-muted-foreground">{categoryLabel(p.category)} · confidence {Math.round(p.event.confidence * 100)}%</p>
      <p className="mt-1 line-clamp-3 text-foreground/90">“{p.event.source_passage.sentence || p.event.event_description}”</p>
    </div>
  )
}

function Minimap({
  model, scale, view, offset, innerW, width, onCenter,
}: {
  model: TimelineModel
  scale: { x: (t: number) => number }
  view: { k: number; tx: number }
  offset: number
  innerW: number
  width: number
  onCenter: (baseX: number) => void
}) {
  const H = 22
  const x0 = offset + INNER
  const vx = x0 + -view.tx / view.k
  const vw = innerW / view.k
  const dragging = useRef(false)
  const toBase = (e: React.PointerEvent<SVGSVGElement>) => e.clientX - e.currentTarget.getBoundingClientRect().left - x0
  return (
    <svg
      width={width}
      height={H}
      className={cn('block', view.k > 1 ? 'cursor-pointer' : 'opacity-70')}
      aria-hidden="true"
      onPointerDown={(e) => { if (view.k <= 1) return; dragging.current = true; e.currentTarget.setPointerCapture?.(e.pointerId); onCenter(toBase(e)) }}
      onPointerMove={(e) => dragging.current && onCenter(toBase(e))}
      onPointerUp={() => { dragging.current = false }}
    >
      <rect x={x0 - 4} y={2} width={innerW + 8} height={H - 4} rx={4} style={{ fill: 'hsl(var(--muted) / 0.6)' }} />
      {model.placed.map((p) => (
        <rect key={p.event.event_id} x={x0 + scale.x(p.t) - 1} y={6} width={2} height={H - 12} style={{ fill: categoryColor(p.category, 0.85) }} />
      ))}
      {view.k > 1 && (
        <rect x={vx} y={1} width={Math.max(vw, 6)} height={H - 2} rx={4}
          style={{ fill: 'hsl(var(--interactive) / 0.12)', stroke: 'hsl(var(--interactive))', strokeWidth: 1.5 }} />
      )}
    </svg>
  )
}

function IconButton({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled?: boolean; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      className="flex h-7 w-7 items-center justify-center rounded-md border border-border text-muted-foreground transition-colors hover:bg-accent hover:text-foreground disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {children}
    </button>
  )
}
