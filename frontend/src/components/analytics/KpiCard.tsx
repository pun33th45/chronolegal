import type { ElementType } from 'react'
import { Skeleton } from '@/components/ui/Skeleton'

interface KpiCardProps {
  icon: ElementType
  label: string
  value: string
  context: string
  loading?: boolean
}

export function KpiCard({ icon: Icon, label, value, context, loading }: KpiCardProps) {
  if (loading) return <Skeleton className="h-[124px] rounded-xl" />
  return (
    <div className="rounded-xl border border-border bg-card p-4 shadow-sm min-w-0">
      <div className="flex items-center justify-between gap-2 mb-3">
        <div className="w-8 h-8 rounded-lg bg-accent flex items-center justify-center shrink-0">
          <Icon className="w-4 h-4 text-primary" aria-hidden="true" />
        </div>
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
