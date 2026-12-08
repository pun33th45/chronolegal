import type { ElementType } from 'react'
import { Skeleton } from '@/components/ui/Skeleton'
import { STAT_TINT, type StatTint } from '@/components/ui/MetricCard'
import { cn } from '@/lib/utils'

interface KpiCardProps {
  icon: ElementType
  label: string
  value: string
  context: string
  loading?: boolean
  tint?: StatTint
}

export function KpiCard({ icon: Icon, label, value, context, loading, tint = 'slate' }: KpiCardProps) {
  if (loading) return <Skeleton className="h-[124px] rounded-xl" />
  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-sm min-w-0">
      <div className="flex items-start justify-between gap-3">
        <p className="text-[1.75rem] xl:text-[2rem] font-semibold tracking-tight text-foreground tabular-nums leading-none break-words min-w-0">
          {value}
        </p>
        <div className={cn('w-9 h-9 rounded-lg flex items-center justify-center shrink-0', STAT_TINT[tint])} aria-hidden="true">
          <Icon className="w-4 h-4" />
        </div>
      </div>
      <p className="text-sm font-medium text-foreground mt-2">{label}</p>
      <p className="text-xs text-muted-foreground mt-0.5 truncate" title={context}>
        {context}
      </p>
    </div>
  )
}
