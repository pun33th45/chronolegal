import { type ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** Icon-tile tints: one per stat, from the palette's neutral and accent roles
 * (never the verification or event colours, which carry meaning). */
export const STAT_TINT = {
  brass: 'bg-primary/15 text-primary',
  teal: 'bg-interactive/10 text-interactive-ink',
  navy: 'bg-structure/[0.07] text-foreground dark:bg-structure-foreground/10',
  slate: 'bg-muted-foreground/10 text-muted-foreground',
} as const
export type StatTint = keyof typeof STAT_TINT

interface MetricCardProps {
  icon: React.ElementType
  label: string
  value: ReactNode
  hint?: string
  tint?: StatTint
  className?: string
}

export function MetricCard({ icon: Icon, label, value, hint, tint = 'slate', className }: MetricCardProps) {
  return (
    <div className={cn('rounded-xl border border-border bg-card p-4 shadow-sm', className)}>
      <div className="flex items-start justify-between gap-3">
        <p className="text-[2rem] font-semibold leading-none tracking-tight text-foreground tabular-nums">{value}</p>
        <div className={cn('flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg', STAT_TINT[tint])} aria-hidden="true">
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <p className="mt-2 text-sm font-medium text-muted-foreground">{label}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}

export function MetricCardSkeleton() {
  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-sm">
      <div className="flex items-start justify-between">
        <div className="skeleton h-8 w-14 rounded" />
        <div className="skeleton h-9 w-9 rounded-lg" />
      </div>
      <div className="skeleton mt-2 h-3.5 w-20 rounded" />
    </div>
  )
}
