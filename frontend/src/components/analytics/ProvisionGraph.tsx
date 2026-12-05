import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { displayCaseName } from '@/lib/caseMeta'
import type { AnalyticsInsights } from '@/types'
import { BAR, describeGraph, layoutGraph, plural, type PlacedNode } from './chartData'

// Light mode: darker than the chart-2 gold and --border so links reach 3:1 (globals.css).
const GOLD = 'var(--provision-shared)'
const MUTED_LINK = 'var(--provision-link)'
const CHAR_PX = 6.4 // ≈ width of one 12px Inter character

/** Split a label into at most `lines` lines of ~`chars` characters. */
function wrap(text: string, chars: number, lines: number): string[] {
  const words = text.split(' ')
  const out: string[] = []
  let cur = ''
  for (const w of words) {
    if ((cur ? `${cur} ${w}` : w).length <= chars) cur = cur ? `${cur} ${w}` : w
    else {
      if (cur) out.push(cur)
      cur = w
    }
  }
  if (cur) out.push(cur)
  if (out.length > lines) {
    out.length = lines
    out[lines - 1] = `${out[lines - 1].slice(0, Math.max(chars - 1, 1))}…`
  }
  return out.map((l) => (l.length > chars ? `${l.slice(0, chars - 1)}…` : l))
}

/**
 * Judgments (left) linked to the provisions they cite (right). Provisions
 * cited by 2+ judgments are gold and listed first. Click a judgment to open
 * it, a provision to search for it; hover/focus highlights connections.
 */
export function ProvisionGraph({ graph }: { graph: NonNullable<AnalyticsInsights['provision_graph']> }) {
  const navigate = useNavigate()
  const wrapRef = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  const [active, setActive] = useState<string | null>(null)

  useLayoutEffect(() => {
    const el = wrapRef.current
    if (!el) return
    setWidth(el.clientWidth || 640)
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width) || 640))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const layout = useMemo(() => layoutGraph(graph), [graph])
  const caseName = (n: { label: string }) => displayCaseName(n.label)
  const summary = useMemo(() => describeGraph(graph, caseName), [graph])

  // Provision labels ("Section 167 CrPC · 2") get more room than judgment
  // names, which wrap onto up to three lines on narrow screens.
  const caseW = Math.min(Math.max(width * 0.26, 78), 220)
  const provW = Math.min(Math.max(width * 0.42, 132), 220)
  const leftX = caseW + 4
  const rightX = width - provW - 4
  const caseChars = Math.floor((caseW - 16) / CHAR_PX)
  const caseLines = width < 480 ? 3 : 2
  const provChars = Math.floor((provW - 34) / CHAR_PX)

  const neighbours = useMemo(() => {
    const m = new Map<string, Set<string>>()
    for (const l of layout.links) {
      if (!m.has(l.source.id)) m.set(l.source.id, new Set())
      if (!m.has(l.target.id)) m.set(l.target.id, new Set())
      m.get(l.source.id)!.add(l.target.id)
      m.get(l.target.id)!.add(l.source.id)
    }
    return m
  }, [layout])

  const lit = (id: string) => !active || id === active || neighbours.get(active)?.has(id)
  const open = (n: PlacedNode) =>
    n.type === 'case' && n.case_id ? navigate(`/cases/${n.case_id}`) : navigate(`/search?q=${encodeURIComponent(n.label)}`)
  const onKey = (n: PlacedNode) => (e: KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      open(n)
    }
  }
  const nodeProps = (n: PlacedNode, name: string) => ({
    role: 'link' as const,
    tabIndex: 0,
    'aria-label': name,
    className: 'cursor-pointer outline-none group',
    onClick: () => open(n),
    onKeyDown: onKey(n),
    onMouseEnter: () => setActive(n.id),
    onMouseLeave: () => setActive(null),
    onFocus: () => setActive(n.id),
    onBlur: () => setActive(null),
  })
  // The visible label is wrapped or truncated, so it lives in a sibling of the link (hidden
  // from assistive tech, still clickable) and the link's name is the full text (WCAG 2.5.3).
  const labelProps = (n: PlacedNode) => ({
    'aria-hidden': true as const,
    className: 'cursor-pointer',
    onClick: () => open(n),
    onMouseEnter: () => setActive(n.id),
    onMouseLeave: () => setActive(null),
  })
  const fade = (n: PlacedNode) => ({ opacity: lit(n.id) ? 1 : 0.28, transition: 'opacity 120ms' })

  return (
    <div>
      <p className="sr-only">{summary}</p>
      <div ref={wrapRef} className="w-full">
        <svg width={width} height={layout.height} role="group" aria-label="Judgment and provision network">
          {layout.links.map((l) => {
            const x1 = leftX
            const x2 = rightX
            const mx = (x1 + x2) / 2
            const on = active && (l.source.id === active || l.target.id === active)
            return (
              <path
                key={`${l.source.id}-${l.target.id}`}
                d={`M${x1},${l.source.y} C${mx},${l.source.y} ${mx},${l.target.y} ${x2},${l.target.y}`}
                fill="none"
                stroke={l.shared ? GOLD : on ? BAR : MUTED_LINK}
                strokeWidth={l.shared ? 2 : on ? 1.75 : 1.25}
                opacity={!active || on ? (l.shared ? 0.9 : 1) : 0.15}
                style={{ transition: 'opacity 120ms' }}
              />
            )
          })}

          {layout.cases.map((n) => {
            const name = displayCaseName(n.label)
            const lines = wrap(name, caseChars, caseLines)
            return (
              <g key={n.id} style={fade(n)}>
                <g {...nodeProps(n, `${name}: open judgment, cites ${plural(n.degree, 'provision')}`)}>
                <title>{`${name} — cites ${plural(n.degree, 'provision')}. Click to open.`}</title>
                <circle cx={leftX} cy={n.y} r={14} fill="transparent" />
                <circle
                  cx={leftX}
                  cy={n.y}
                  r={7}
                  fill={BAR}
                  stroke="hsl(var(--card))"
                  strokeWidth={2}
                  className="group-focus-visible:[stroke:var(--chart-2)] group-focus-visible:[stroke-width:3]"
                />
                </g>
                <g {...labelProps(n)}>
                <text
                  x={leftX - 13}
                  y={n.y - (lines.length - 1) * 7}
                  textAnchor="end"
                  fontSize={12}
                  fontWeight={600}
                  fill="hsl(var(--foreground))"
                  textDecoration={active === n.id ? 'underline' : undefined}
                >
                  {lines.map((line, i) => (
                    <tspan key={i} x={leftX - 13} dy={i === 0 ? 4 : 14}>
                      {line}
                    </tspan>
                  ))}
                </text>
                </g>
              </g>
            )
          })}

          {layout.provisions.map((n) => {
            const label = n.label.length > provChars ? `${n.label.slice(0, provChars - 1)}…` : n.label
            const r = n.shared ? 7 : 5
            return (
              <g key={n.id} style={fade(n)}>
              <g
                {...nodeProps(
                  n,
                  `${n.label}: search for it${n.shared ? `; shared by ${plural(n.count ?? 0, 'judgment')}` : ''}`,
                )}
              >
                <title>{`${n.label} — cited in ${plural(n.count ?? 0, 'judgment')}. Click to search.`}</title>
                <circle cx={rightX} cy={n.y} r={13} fill="transparent" />
                <circle
                  cx={rightX}
                  cy={n.y}
                  r={r}
                  fill={n.shared ? GOLD : 'hsl(var(--card))'}
                  stroke={n.shared ? GOLD : BAR}
                  strokeWidth={n.shared ? 2 : 1.5}
                  className="group-focus-visible:[stroke-width:3]"
                />
                </g>
                <g {...labelProps(n)}>
                <text
                  x={rightX + 12}
                  y={n.y}
                  dy={4}
                  fontSize={12}
                  fontWeight={n.shared ? 600 : 400}
                  fill={n.shared ? 'hsl(var(--foreground))' : 'hsl(var(--muted-foreground))'}
                  textDecoration={active === n.id ? 'underline' : undefined}
                >
                  {label}
                  {n.shared && (
                    <tspan fill="hsl(var(--muted-foreground))" fontWeight={400}>{` · ${n.count}`}</tspan>
                  )}
                </text>
                </g>
              </g>
            )
          })}
        </svg>
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 mt-4 pt-3 border-t border-border text-xs text-muted-foreground">
        <LegendDot fill={BAR} stroke={BAR} label="Judgment (click to open)" />
        <LegendDot fill={GOLD} stroke={GOLD} label="Shared provision" />
        <LegendDot fill="hsl(var(--card))" stroke={BAR} label="Provision (click to search)" />
      </div>
    </div>
  )
}

function LegendDot({ fill, stroke, label }: { fill: string; stroke: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="12" height="12" aria-hidden="true">
        <circle cx="6" cy="6" r="4.5" fill={fill} stroke={stroke} strokeWidth="1.5" />
      </svg>
      {label}
    </span>
  )
}
