import type { ElementType } from 'react'
import { Skeleton } from '@/components/ui/Skeleton'
import { BAR } from './chartData'

interface KpiCardProps {
  icon: ElementType
  label: string
  value: string
  context: string
  /** Optional tiny trend line (e.g. cumulative judgments by year). */
  spark?: number[]
  loading?: boolean
}

export function KpiCard({ icon: Icon, label, value, context, spark, loading }: KpiCardProps) {
  if (loading) return <Skeleton className="h-[124px] rounded-xl" />
  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-sm min-w-0">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="w-8 h-8 rounded-lg bg-accent flex items-center justify-center shrink-0">
          <Icon className="w-4 h-4 text-primary" aria-hidden="true" />
        </div>
        {spark && spark.length >= 2 && <Sparkline values={spark} />}
      </div>
      <p className="font-serif text-2xl sm:text-3xl font-bold text-foreground tabular-nums leading-none break-words">
        {value}
      </p>
      <p className="text-sm font-medium text-foreground mt-1.5">{label}</p>
      <p className="text-xs text-muted-foreground mt-0.5 truncate" title={context}>
        {context}
      </p>
    </div>
  )
}

function Sparkline({ values }: { values: number[] }) {
  const w = 64
  const h = 22
  const max = Math.max(...values, 1)
  const min = Math.min(...values, 0)
  const span = max - min || 1
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 2 - ((v - min) / span) * (h - 4)])
  const d = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const [lx, ly] = pts[pts.length - 1]
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true" className="overflow-visible">
      <path d={d} fill="none" stroke={BAR} strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" opacity={0.85} />
      <circle cx={lx} cy={ly} r={2.5} fill={BAR} />
    </svg>
  )
}
