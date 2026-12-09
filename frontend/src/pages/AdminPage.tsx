import { useState, type ReactNode } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { Database, Gauge, Layers, RefreshCw, Search, Timer, Users, Zap } from 'lucide-react'
import toast from 'react-hot-toast'
import { adminApi } from '@/services/api'
import { Skeleton } from '@/components/ui/Skeleton'
import { ErrorState } from '@/components/ui/ErrorState'
import { PageHeader } from '@/components/ui/PageHeader'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { formatCount } from '@/lib/caseMeta'
import { cn } from '@/utils/cn'

type Tile = { label: string; value: string; hint?: string; icon: typeof Database }

/**
 * Neutral stat tiles in groups. Only figures the API really computes are
 * shown: active users today, cache hit rate and storage are returned as fixed
 * zeros, so they are left out (TODO_BACKEND B17).
 */
function StatGroup({ title, tiles, offset, cols }: { title: string; tiles: Tile[]; offset: number; cols: string }) {
  return (
    <section aria-labelledby={`admin-${title}`} className="space-y-3">
      <h2 id={`admin-${title}`} className="eyebrow">{title}</h2>
      <dl className={cn('grid gap-3', cols)}>
        {tiles.map((t, i) => (
          <motion.div
            key={t.label}
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: (offset + i) * 0.03, duration: 0.18 }}
            className="rounded-lg border border-border/70 bg-card px-4 py-3.5"
          >
            <dt className="flex items-center justify-between gap-2 text-[13px] font-medium text-muted-foreground">
              {t.label}
              <t.icon className="h-4 w-4 flex-shrink-0 text-muted-foreground/70" aria-hidden="true" />
            </dt>
            <dd className="mt-2 text-[26px] font-semibold leading-none tracking-tight tabular-nums text-foreground">{t.value}</dd>
            <dd className="mt-1.5 min-h-[16px] text-xs text-muted-foreground">{t.hint ?? ''}</dd>
          </motion.div>
        ))}
      </dl>
    </section>
  )
}

export default function AdminPage() {
  const { data: stats, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ['admin', 'stats'],
    queryFn: adminApi.stats,
    refetchInterval: (query) => (query.state.status === 'error' ? false : 30_000),
    // A 403 (not an administrator) will not change by retrying.
    retry: (failures, err) => (err as { response?: { status?: number } })?.response?.status !== 403 && failures < 2,
  })
  const forbidden = (error as { response?: { status?: number } } | null)?.response?.status === 403
  const [confirming, setConfirming] = useState(false)

  const reindexMutation = useMutation({
    mutationFn: adminApi.reindex,
    onSuccess: () => {
      setConfirming(false)
      toast.success('Indexing started on the server. Refresh the figures to follow it.')
    },
    onError: () => toast.error('Indexing could not be started.'),
  })

  const header = (actions?: ReactNode) => (
    <PageHeader
      eyebrow="Administration"
      title="Admin Panel"
      description="The state of the judgment index, usage and search performance, from the server’s own records."
      actions={actions}
    />
  )

  if (isLoading) {
    return (
      <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6 md:p-8">
        {header()}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5" aria-busy="true" aria-label="Loading admin statistics">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-[108px] rounded-xl" />
          ))}
        </div>
      </div>
    )
  }

  if (isError && !stats) {
    // Without this the page rendered only its header and live controls.
    return (
      <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6 md:p-8">
        {header()}
        <ErrorState
          className="legal-card"
          title={forbidden ? 'Administrator access required' : 'Could not load admin statistics'}
          description={
            forbidden
              ? 'This page is only available to ChronoLegal administrators.'
              : 'The admin statistics could not be loaded. Please try again.'
          }
          onRetry={forbidden ? undefined : () => refetch()}
        />
      </div>
    )
  }

  const pending = stats?.pending_embedding ?? 0
  const embeddedPct = stats ? Math.round((stats.embedded_cases / Math.max(stats.total_cases, 1)) * 100) : 0

  return (
    <div className="mx-auto max-w-6xl space-y-8 p-4 sm:p-6 md:p-8">
      {header(
        <>
          <Button variant="secondary" size="sm" onClick={() => refetch()} loading={isFetching} className="h-9 gap-2">
            {!isFetching && <RefreshCw className="h-4 w-4" aria-hidden="true" />}
            Refresh
          </Button>
          <Button variant="secondary" size="sm" onClick={() => setConfirming(true)} className="h-9 gap-2">
            <Zap className="h-4 w-4" aria-hidden="true" />
            Re-index All
          </Button>
        </>,
      )}

      {stats && (
        <>
          <StatGroup
            title="Corpus"
            offset={0}
            cols="grid-cols-2 md:grid-cols-3 xl:grid-cols-5"
            tiles={[
              { label: 'Judgments', value: formatCount(stats.total_cases), icon: Database },
              { label: 'Indexed', value: formatCount(stats.embedded_cases), hint: `${embeddedPct}% of judgments`, icon: Layers },
              { label: 'Pending indexing', value: formatCount(stats.pending_embedding), icon: Timer },
              { label: 'Passages', value: formatCount(stats.total_chunks), icon: Layers },
              { label: 'Vectors', value: formatCount(stats.chroma_collection_count), hint: 'In the vector index', icon: Database },
            ]}
          />

          <div className="grid gap-8 md:grid-cols-[3fr_2fr]">
            <StatGroup
              title="Usage"
              offset={5}
              cols="grid-cols-2"
              tiles={[
                { label: 'Users', value: formatCount(stats.total_users), icon: Users },
                { label: 'Searches', value: formatCount(stats.total_searches_today), hint: 'All time (no daily count yet)', icon: Search },
              ]}
            />
            <StatGroup
              title="Performance"
              offset={7}
              cols="grid-cols-1"
              tiles={[
                {
                  label: 'Avg search latency',
                  value: stats.total_searches_today > 0 ? `${formatCount(Math.round(stats.avg_latency_ms))} ms` : '—',
                  hint: 'Across all logged searches',
                  icon: Gauge,
                },
              ]}
            />
          </div>

          <section aria-labelledby="admin-index-progress" className="space-y-3 rounded-lg border border-border/70 bg-card px-5 py-4">
            <div className="flex items-baseline justify-between gap-3">
              <h2 id="admin-index-progress" className="text-sm font-semibold text-foreground">Index coverage</h2>
              <span className="text-sm font-semibold tabular-nums text-foreground">{embeddedPct}%</span>
            </div>
            <div
              className="h-1.5 overflow-hidden rounded-full bg-foreground/10"
              role="progressbar"
              aria-label="Judgments indexed"
              aria-valuemin={0}
              aria-valuemax={stats.total_cases}
              aria-valuenow={stats.embedded_cases}
            >
              <div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${embeddedPct}%` }} />
            </div>
            <p className="text-xs text-muted-foreground">
              {formatCount(stats.embedded_cases)} of {formatCount(stats.total_cases)} judgments indexed
              {pending > 0 ? ` · ${formatCount(pending)} pending` : ' · nothing pending'}
            </p>
          </section>
        </>
      )}

      <Modal
        open={confirming}
        onClose={() => !reindexMutation.isPending && setConfirming(false)}
        title="Index pending judgments?"
        description="Re-index All embeds every judgment that is not yet indexed, in the background on the server. Judgments that are already indexed are not changed."
        size="sm"
      >
        <div className="space-y-4">
          <ul className="list-disc space-y-1 rounded-lg border border-border bg-muted/30 py-3 pl-8 pr-3 text-sm text-foreground">
            <li>
              {pending > 0
                ? `${formatCount(pending)} judgment${pending === 1 ? '' : 's'} will be embedded with LegalBERT and added to the search index.`
                : 'No judgments are pending, so there is nothing to index right now.'}
            </li>
            <li>It uses server CPU and can take several minutes for large judgments.</li>
            <li>Progress is not shown here; refresh the figures to follow it.</li>
          </ul>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" size="sm" onClick={() => setConfirming(false)} disabled={reindexMutation.isPending}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => reindexMutation.mutate()} loading={reindexMutation.isPending} disabled={pending === 0}>
              Start indexing
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
