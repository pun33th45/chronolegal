import { Link } from 'react-router-dom'
import { ArrowRight, CalendarRange, Clock3, FileUp, Landmark, Scale, type LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { ErrorState } from '@/components/ui/ErrorState'
import { formatCount, relativeTime, yearRange } from '@/lib/caseMeta'
import { STAT_TINT } from '@/components/ui/MetricCard'
import type { CaseStats } from '@/types'
import { LINK_FOCUS, SectionHeader, SectionSkeleton } from './SectionHeader'

interface Props {
  stats?: CaseStats
  loading: boolean
  failed: boolean
  onRetry: () => void
}

/** Corpus overview: judgments, courts, years covered, last indexed. */
export function KnowledgeBaseCard({ stats, loading, failed, onRetry }: Props) {
  return (
    <section aria-labelledby="kb-heading" className="rounded-2xl border border-border bg-card px-5 py-5 shadow-sm">
      <SectionHeader id="kb-heading" title="Knowledge base" />
      {loading ? (
        <SectionSkeleton rows={2} label="Loading knowledge base summary" />
      ) : failed || !stats ? (
        <ErrorState variant="banner" description="Couldn’t load your knowledge base summary." onRetry={onRetry} />
      ) : stats.total_judgments === 0 ? (
        <div className="text-sm">
          <p className="font-medium text-foreground">No judgments indexed yet</p>
          <p className="mt-1 text-muted-foreground">Upload a judgment to start building your library.</p>
          <Link to="/upload" className="mt-4 inline-block">
            <Button size="sm" className="gap-1.5">
              <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
              Upload Judgment
            </Button>
          </Link>
        </div>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3">
            <Stat icon={Scale} tint="brass" label={stats.total_judgments === 1 ? 'Judgment' : 'Judgments'} value={formatCount(stats.total_judgments)} />
            <Stat icon={Landmark} tint="teal" label={stats.courts === 1 ? 'Court' : 'Courts'} value={formatCount(stats.courts)} />
            <Stat icon={CalendarRange} tint="navy" label="Years covered" value={yearRange(stats.earliest_judgment_date, stats.latest_judgment_date) ?? '—'} small />
            <Stat icon={Clock3} tint="slate" label="Last indexed" value={relativeTime(stats.last_indexed_at) || '—'} small />
          </dl>
          <Link
            to="/knowledge-base"
            className={`link group mt-5 inline-flex items-center gap-1.5 text-sm ${LINK_FOCUS}`}
          >
            Browse library
            <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
          </Link>
        </>
      )}
    </section>
  )
}

function Stat({ icon: Icon, tint, label, value, small }: { icon: LucideIcon; tint: keyof typeof STAT_TINT; label: string; value: string; small?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col rounded-xl border border-border/70 bg-surface-sunken/60 p-3">
      <dt className="order-2 mt-1 text-xs text-muted-foreground">{label}</dt>
      <dd className="order-1">
        <span className={`mb-2.5 inline-flex h-8 w-8 items-center justify-center rounded-lg ${STAT_TINT[tint]}`} aria-hidden="true">
          <Icon className="h-4 w-4" />
        </span>
        <span className={`block font-semibold leading-none tracking-tight text-foreground tabular-nums ${small ? 'text-lg' : 'text-[2rem]'}`}>
          {value}
        </span>
      </dd>
    </div>
  )
}
