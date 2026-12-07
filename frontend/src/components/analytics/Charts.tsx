import { useEffect, useState, type ReactNode } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { BAR, fmt, formatLatency, plural, type SearchPoint, type Timeline } from './chartData'

const AXIS_TICK = { fontSize: 12, fill: 'hsl(var(--muted-foreground))' }
const GRID = 'hsl(var(--border))'
const TRACK = 'hsl(var(--muted))'
const SURFACE = 'hsl(var(--card))'

function useNarrow(query = '(max-width: 639px)') {
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && window.matchMedia?.(query).matches)
  useEffect(() => {
    const mq = window.matchMedia?.(query)
    if (!mq) return
    const on = () => setNarrow(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [query])
  return !!narrow
}

export function TooltipBox({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-card px-3 py-2 shadow-md text-xs max-w-[240px]">
      <p className="font-semibold text-foreground break-words">{title}</p>
      <div className="text-muted-foreground mt-0.5">{children}</div>
    </div>
  )
}

// ─── Timeline (judgments by year / decade) ───────────────────────────────────

export function TimelineChart({ timeline, compact }: { timeline: Timeline; compact?: boolean }) {
  const max = Math.max(...timeline.buckets.map((b) => b.count), 1)
  const showLabels = timeline.buckets.length <= 16
  return (
    <div className={compact ? 'h-44' : 'h-52 sm:h-60'}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={timeline.buckets} margin={{ top: 20, right: 8, bottom: 0, left: -8 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={AXIS_TICK} interval="preserveStartEnd" minTickGap={8} />
          <YAxis
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
            width={36}
            tick={AXIS_TICK}
            domain={[0, Math.max(max, 2)]}
            tickCount={Math.min(Math.max(max, 2), 5) + 1}
          />
          <Tooltip
            cursor={{ fill: 'hsl(var(--accent))' }}
            content={({ active, payload }) =>
              active && payload?.length ? (
                <TooltipBox title={payload[0].payload.title}>{plural(payload[0].payload.count, 'judgment')}</TooltipBox>
              ) : null
            }
          />
          <Bar dataKey="count" fill={BAR} radius={[4, 4, 0, 0]} maxBarSize={56} isAnimationActive={false}>
            {showLabels && (
              <LabelList
                dataKey="count"
                position="top"
                formatter={(v: number) => (v > 0 ? fmt(v) : '')}
                style={{ fontSize: 11, fill: 'hsl(var(--foreground))' }}
              />
            )}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

// ─── Donut with legend ───────────────────────────────────────────────────────

export type DonutSlice = { name: string; count: number; percentage: number; color: string }

export function DonutChart({ slices, centerLabel, unit = 'judgment' }: { slices: DonutSlice[]; centerLabel: string; unit?: string }) {
  const total = slices.reduce((s, d) => s + d.count, 0)
  return (
    // The legend sits beside the ring when there is room, and wraps below it
    // in a narrow card instead of squeezing names into broken words.
    <div className="flex flex-wrap items-center justify-center gap-5">
      <div className="relative w-[168px] h-[168px] shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              // The chart is aria-hidden (summary + table view carry it); no focus stop inside.
              rootTabIndex={-1}
              data={slices}
              dataKey="count"
              nameKey="name"
              innerRadius={54}
              outerRadius={80}
              startAngle={90}
              endAngle={-270}
              paddingAngle={slices.length > 1 ? 2 : 0}
              stroke={SURFACE}
              strokeWidth={2}
              isAnimationActive={false}
            >
              {slices.map((s) => (
                <Cell key={s.name} fill={s.color} />
              ))}
            </Pie>
            <Tooltip
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <TooltipBox title={payload[0].payload.name}>
                    {plural(payload[0].payload.count, unit)} · {payload[0].payload.percentage.toFixed(0)}%
                  </TooltipBox>
                ) : null
              }
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-bold text-foreground tabular-nums leading-none">{fmt(total)}</span>
          <span className="text-[11px] text-muted-foreground mt-1">{centerLabel}</span>
        </div>
      </div>
      <ul className="flex-1 basis-48 min-w-[12rem] space-y-2.5">
        {slices.map((s) => (
          <li key={s.name} className="flex items-center gap-2.5 text-sm min-w-0">
            <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ backgroundColor: s.color }} aria-hidden="true" />
            <span className="text-foreground min-w-0 flex-1 leading-snug break-words">{s.name}</span>
            <span className="tabular-nums text-xs text-muted-foreground shrink-0">
              <span className="font-semibold text-foreground">{fmt(s.count)}</span> · {s.percentage.toFixed(0)}%
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

// ─── Horizontal bars (share of all judgments) ────────────────────────────────

export type HBarItem = { name: string; count: number }

/**
 * Bar length is the share of ALL judgments citing the item (the grey track is
 * 100%), so a statute cited in 1 of 2 judgments fills exactly half.
 */
export function HBarChart({
  items,
  total,
  onSelect,
}: {
  items: HBarItem[]
  total: number
  onSelect?: (name: string) => void
}) {
  const narrow = useNarrow()
  const labelWidth = narrow ? 124 : 184
  const maxChars = Math.floor((labelWidth - 12) / 6.8) // ≈ 12px characters that fit without clipping
  const data = items.map((i) => ({ ...i, label: i.name }))
  const height = Math.max(data.length, 2) * 36 + 8
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 0, right: 64, bottom: 0, left: 0 }} barCategoryGap={8}>
          <XAxis type="number" domain={[0, Math.max(total, 1)]} hide />
          <YAxis
            type="category"
            dataKey="label"
            width={labelWidth}
            tickLine={false}
            axisLine={false}
            interval={0}
            tick={({ x, y, payload }) => {
              const full = String(payload.value)
              const short = full.length > maxChars ? `${full.slice(0, maxChars - 1)}…` : full
              return (
                <text x={x - 6} y={y} dy={4} textAnchor="end" fontSize={12} fill="hsl(var(--foreground))">
                  <title>{full}</title>
                  {short}
                </text>
              )
            }}
          />
          <Tooltip
            cursor={{ fill: 'hsl(var(--accent))', opacity: 0.6 }}
            content={({ active, payload }) =>
              active && payload?.length ? (
                <TooltipBox title={payload[0].payload.name}>
                  Cited in {fmt(payload[0].payload.count)} of {plural(total, 'judgment')} (
                  {Math.round((payload[0].payload.count / Math.max(total, 1)) * 100)}%)
                </TooltipBox>
              ) : null
            }
          />
          <Bar
            dataKey="count"
            fill={BAR}
            radius={[0, 4, 4, 0]}
            maxBarSize={18}
            background={{ fill: TRACK, radius: 4 }}
            isAnimationActive={false}
            cursor={onSelect ? 'pointer' : undefined}
            onClick={onSelect ? (d: { name?: string }) => d.name && onSelect(d.name) : undefined}
          >
            <LabelList
              dataKey="count"
              content={({ x, y, width, height: h, value }) => (
                <text
                  x={Number(x) + Number(width) + 8}
                  y={Number(y) + Number(h) / 2}
                  dy={4}
                  fontSize={12}
                  fill="hsl(var(--muted-foreground))"
                >
                  {`${value} of ${total}`}
                </text>
              )}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

// ─── Searches over time ──────────────────────────────────────────────────────

export function SearchActivityChart({ points }: { points: SearchPoint[] }) {
  const max = Math.max(...points.map((p) => p.count), 1)
  return (
    <div className="h-48 sm:h-56">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tick={AXIS_TICK} minTickGap={24} />
          <YAxis
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
            width={36}
            tick={AXIS_TICK}
            domain={[0, Math.max(max, 2)]}
          />
          <Tooltip
            cursor={{ stroke: BAR, strokeDasharray: '3 3' }}
            content={({ active, payload }) =>
              active && payload?.length ? (
                <TooltipBox title={payload[0].payload.title}>
                  {plural(payload[0].payload.count, 'search', 'searches')}
                  {payload[0].payload.avgLatencyMs != null && (
                    <> · avg {formatLatency(payload[0].payload.avgLatencyMs)}</>
                  )}
                </TooltipBox>
              ) : null
            }
          />
          <Area
            type="monotone"
            dataKey="count"
            stroke={BAR}
            strokeWidth={2}
            fill={BAR}
            fillOpacity={0.08}
            dot={false}
            activeDot={{ r: 4, stroke: SURFACE, strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}
