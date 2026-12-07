import { Component, type ErrorInfo, type ReactNode, useId, useState } from 'react'
import { BarChart3, ChartColumn, Table2 } from 'lucide-react'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Skeleton } from '@/components/ui/Skeleton'
import { ErrorState } from '@/components/ui/ErrorState'
import { cn } from '@/utils/cn'

type Status = 'loading' | 'error' | 'ready'

/** The chart's data as a plain table: the visible alternative to the graphic. */
export interface ChartTable {
  columns: string[]
  rows: (string | number)[][]
  /** Columns holding numbers (right-aligned, tabular figures). */
  numeric?: number[]
}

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
  /** Same data as a table; adds a Chart / Table switch to the card. */
  table?: ChartTable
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
  table,
  children,
}: ChartCardProps) {
  const headingId = useId()
  const [view, setView] = useState<'chart' | 'table'>('chart')
  const ready = status === 'ready' && !empty
  const showTable = ready && !!table && view === 'table'
  return (
    <section
      aria-labelledby={headingId}
      aria-busy={status === 'loading'}
      className={cn('rounded-xl border border-border bg-card p-4 sm:p-5 shadow-sm min-w-0 flex flex-col', className)}
    >
      <div className="flex items-start justify-between gap-3 mb-4">
        <div className="min-w-0">
          <h2 id={headingId} className="text-base font-semibold text-foreground leading-snug">
            {title}
          </h2>
          {subtitle && <p className="text-xs text-muted-foreground mt-0.5">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {status === 'ready' && action}
          {ready && table && (
            <SegmentedControl
              size="xs"
              label={`${title}: show as`}
              value={view}
              onChange={setView}
              segments={[
                { value: 'chart', label: '', icon: <ChartColumn className="w-3.5 h-3.5" />, ariaLabel: 'Chart', title: 'Show as chart' },
                { value: 'table', label: '', icon: <Table2 className="w-3.5 h-3.5" />, ariaLabel: 'Table', title: 'Show as table' },
              ]}
            />
          )}
        </div>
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
      ) : showTable ? (
        <DataTable table={table!} caption={title} />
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

function DataTable({ table, caption }: { table: ChartTable; caption: string }) {
  const num = new Set(table.numeric ?? [])
  return (
    <div className="flex-1 min-w-0 max-h-80 overflow-auto rounded-lg border border-border">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="sticky top-0 bg-muted">
          <tr>
            {table.columns.map((c, i) => (
              <th key={c} scope="col" className={cn('px-3 py-2 text-left text-xs font-medium text-muted-foreground', num.has(i) && 'text-right')}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r, ri) => (
            <tr key={ri} className="border-t border-border">
              {r.map((v, i) =>
                i === 0 ? (
                  <th key={i} scope="row" className="px-3 py-2 text-left font-normal text-foreground">{v}</th>
                ) : (
                  <td key={i} className={cn('px-3 py-2 text-foreground', num.has(i) && 'text-right tabular-nums')}>{v}</td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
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
