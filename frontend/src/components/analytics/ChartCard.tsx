import { Component, type ErrorInfo, type ReactNode, useId } from 'react'
import { BarChart3 } from 'lucide-react'
import { Skeleton } from '@/components/ui/Skeleton'
import { ErrorState } from '@/components/ui/ErrorState'
import { cn } from '@/utils/cn'

type Status = 'loading' | 'error' | 'ready'

interface ChartCardProps {
  title: string
  subtitle?: string
  status: Status
  onRetry: () => void
  /** True when the data has nothing to plot; shows `emptyMessage` instead. */
  empty?: boolean
  emptyMessage?: string
  /** Text alternative read by screen readers in place of the visual chart. */
  summary?: string
  /** Skeleton height while loading (matches the chart's height to avoid layout shift). */
  skeletonHeight?: string
  className?: string
  action?: ReactNode
  children?: ReactNode
}

/** A chart panel with the dashboard's loading / empty / error pattern. */
export function ChartCard({
  title,
  subtitle,
  status,
  onRetry,
  empty,
  emptyMessage = 'Upload more judgments to see trends.',
  summary,
  skeletonHeight = 'h-56',
  className,
  action,
  children,
}: ChartCardProps) {
  const headingId = useId()
  return (
    <section
      aria-labelledby={headingId}
      aria-busy={status === 'loading'}
      className={cn('rounded-xl border border-border bg-card p-4 sm:p-5 shadow-sm min-w-0 flex flex-col', className)}
    >
      <div className="flex items-start justify-between gap-3 mb-4">
        <div className="min-w-0">
          <h2 id={headingId} className="font-serif text-base sm:text-lg font-semibold text-foreground leading-snug">
            {title}
          </h2>
          {subtitle && <p className="text-xs text-muted-foreground mt-0.5">{subtitle}</p>}
        </div>
        {status === 'ready' && action}
      </div>

      {status === 'loading' ? (
        <Skeleton className={cn('w-full rounded-lg', skeletonHeight)} />
      ) : status === 'error' ? (
        <ErrorState variant="banner" description="Couldn’t load this chart." onRetry={onRetry} />
      ) : empty ? (
        <div className="flex flex-1 flex-col items-center justify-center text-center py-8 px-4 rounded-lg bg-muted/40">
          <BarChart3 className="w-5 h-5 text-muted-foreground mb-2" aria-hidden="true" />
          <p className="text-sm text-muted-foreground max-w-xs">{emptyMessage}</p>
        </div>
      ) : (
        <ChartBoundary onRetry={onRetry}>
          {summary && <p className="sr-only">{summary}</p>}
          <div aria-hidden={summary ? true : undefined} className="flex-1 min-w-0">
            {children}
          </div>
        </ChartBoundary>
      )}
    </section>
  )
}

/** A chart that throws while rendering shows Try Again instead of breaking the page. */
class ChartBoundary extends Component<{ onRetry: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Analytics chart failed to render', error, info)
  }

  render() {
    if (this.state.failed) {
      return (
        <ErrorState
          variant="banner"
          description="Couldn’t display this chart."
          onRetry={() => {
            this.setState({ failed: false })
            this.props.onRetry()
          }}
        />
      )
    }
    return this.props.children
  }
}
