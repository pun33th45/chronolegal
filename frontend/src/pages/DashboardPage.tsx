import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { useQuery } from '@tanstack/react-query'
import { BookOpen, CalendarRange, Clock, Landmark, Layers, Scale, Upload } from 'lucide-react'
import { casesApi, chatApi, searchApi } from '@/services/api'
import { useAuthStore } from '@/store/authStore'
import { ErrorState } from '@/components/ui/ErrorState'
import { RecentResearch } from '@/components/dashboard/RecentResearch'
import { SearchHero } from '@/components/dashboard/SearchHero'
import { TimelineSpotlight } from '@/components/dashboard/TimelineSpotlight'
import { courtLabel, displayCaseName, formatCount, relativeTime, titleCase, yearOf } from '@/lib/caseMeta'
import { SECTION_RETRY, SECTION_TIMEOUT_MS, withTimeout } from '@/lib/queryTimeout'
import type { CaseStats } from '@/types'

const list = { animate: { transition: { staggerChildren: 0.05 } } }
const item = { initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0, transition: { duration: 0.2, ease: 'easeOut' } } }

function scopeHint(stats: CaseStats | undefined): string | null {
  if (!stats || stats.total_judgments === 0) return null
  const j = `${stats.total_judgments.toLocaleString('en-IN')} ${stats.total_judgments === 1 ? 'judgment' : 'judgments'}`
  return stats.courts ? `Searching ${j} across ${stats.courts} ${stats.courts === 1 ? 'court' : 'courts'}` : `Searching ${j}`
}

function StatTile({ icon: Icon, label, value, hint }: { icon: typeof BookOpen; label: string; value: string; hint?: string }) {
  return (
    <motion.div variants={item} className="rounded-2xl border border-border bg-card p-4 shadow-sm">
      <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <Icon className="h-3.5 w-3.5" aria-hidden="true" /> {label}
      </div>
      <p className="mt-2 font-serif text-2xl font-semibold tabular-nums text-foreground">{value}</p>
      {hint && <p className="mt-0.5 truncate text-xs text-muted-foreground">{hint}</p>}
    </motion.div>
  )
}

/**
 * Dashboard as a bento grid: greeting with search, library figures, a real
 * judgment's timeline, recent research and recently indexed judgments. Every
 * figure comes from the API. Each section loads, fails and retries on its own.
 */
export default function DashboardPage() {
  const { user } = useAuthStore()
  const stats = useQuery({ queryKey: ['cases', 'stats'], queryFn: () => withTimeout(casesApi.stats(), SECTION_TIMEOUT_MS), retry: SECTION_RETRY, staleTime: 60_000 })
  const recent = useQuery({
    queryKey: ['cases', 'recent'],
    queryFn: () => withTimeout(casesApi.list({ page_size: 5, sort_by: 'recent' }), SECTION_TIMEOUT_MS),
    retry: SECTION_RETRY,
    staleTime: 30_000,
  })
  // Shares the Legal AI Chat page's cache entry.
  const conversations = useQuery({ queryKey: ['conversations'], queryFn: () => withTimeout(chatApi.getConversations(), SECTION_TIMEOUT_MS), retry: SECTION_RETRY, staleTime: 30_000 })
  // Court options for the search filter; same cache entry as the Search page.
  const filters = useQuery({ queryKey: ['search', 'filters'], queryFn: () => withTimeout(searchApi.filters(), SECTION_TIMEOUT_MS), retry: SECTION_RETRY, staleTime: 5 * 60_000 })

  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const firstName = titleCase(user?.full_name?.split(' ')[0] || user?.username || '')
  const s = stats.data
  const span = s ? [yearOf(s.earliest_judgment_date), yearOf(s.latest_judgment_date)].filter(Boolean) : []
  const spotlight = recent.data?.find((c) => c.is_embedded && c.chunk_count > 0)

  return (
    <motion.div variants={list} initial="initial" animate="animate" className="mx-auto w-full max-w-[1320px] space-y-5 px-4 py-6 sm:px-6 md:py-8 lg:px-8">
      {/* Hero: greeting + the page's one big action, search. */}
      <motion.section variants={item} aria-labelledby="hero-heading" className="hero-band rounded-3xl border border-border px-5 py-7 shadow-sm md:px-10 md:py-10">
        <p className="eyebrow mb-2">Legal research workspace</p>
        <h1 id="hero-heading" className="font-serif text-3xl font-bold leading-tight tracking-tight text-foreground md:text-[2.6rem]">
          {greeting}
          {firstName ? `, ${firstName}` : ''}.
        </h1>
        <div className="mt-6 max-w-3xl">
          <SearchHero scopeHint={scopeHint(s)} courts={filters.data?.courts ?? []} />
        </div>
      </motion.section>

      {/* Library figures */}
      <section aria-labelledby="figures-heading">
        <h2 id="figures-heading" className="sr-only">Library at a glance</h2>
        {stats.isError ? (
          <ErrorState variant="banner" description="Couldn’t load library figures." onRetry={() => stats.refetch()} />
        ) : s && s.total_judgments === 0 ? (
          <div className="flex items-center gap-3 rounded-2xl border border-dashed border-border px-5 py-5 text-sm">
            <Upload className="h-5 w-5 flex-shrink-0 text-muted-foreground" aria-hidden="true" />
            <div>
              <p className="font-medium text-foreground">No judgments indexed yet</p>
              <p className="mt-0.5 text-muted-foreground">
                <Link to="/upload" className="link-inline font-medium">Upload a judgment</Link> to start researching it.
              </p>
            </div>
          </div>
        ) : (
          <motion.div variants={list} className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-busy={stats.isLoading}>
            <StatTile icon={BookOpen} label="Judgments" value={s ? formatCount(s.total_judgments) : '—'} hint="in your library" />
            <StatTile icon={Layers} label="Passages indexed" value={s ? formatCount(s.total_passages) : '—'} hint="searchable passages" />
            <StatTile icon={Landmark} label="Courts" value={s ? formatCount(s.courts) : '—'} />
            <StatTile
              icon={CalendarRange}
              label="Judgments span"
              value={span.length === 2 && span[0] !== span[1] ? `${span[0]}–${span[1]}` : span[0] ?? '—'}
              hint={s?.last_indexed_at ? `Last indexed ${relativeTime(s.last_indexed_at)}` : undefined}
            />
          </motion.div>
        )}
      </section>

      {/* Bento: timeline spotlight (wide) + recent research. The spotlight shares the
          recently-indexed request, so it stays hidden while that has failed (one banner). */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {!recent.isError && (
          <motion.div variants={item} className="lg:col-span-7">
            <TimelineSpotlight kase={spotlight} loading={recent.isLoading} />
          </motion.div>
        )}
        <motion.div variants={item} className={recent.isError ? 'lg:col-span-12' : 'lg:col-span-5'}>
          <div className="h-full rounded-2xl border border-border bg-card p-5 shadow-sm">
            <RecentResearch
              conversations={conversations.data}
              loading={conversations.isLoading}
              failed={conversations.isError}
              onRetry={() => conversations.refetch()}
            />
          </div>
        </motion.div>
      </div>

      {/* Recently indexed, as cards */}
      <motion.section variants={item} aria-labelledby="indexed-heading">
        <div className="mb-3 flex items-baseline justify-between">
          <h2 id="indexed-heading" className="text-sm font-semibold text-foreground">Recently indexed</h2>
          {!!recent.data?.length && <Link to="/knowledge-base" className="link text-xs font-medium">View library</Link>}
        </div>
        {recent.isError ? (
          <ErrorState variant="banner" description="Couldn’t load recently indexed judgments." onRetry={() => recent.refetch()} />
        ) : recent.isLoading ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4" role="status" aria-label="Loading recently indexed judgments">
            {[0, 1, 2, 3].map((i) => <div key={i} className="h-[132px] animate-pulse rounded-2xl bg-surface-sunken" />)}
          </div>
        ) : !recent.data?.length ? (
          <div className="flex items-center gap-3 rounded-2xl border border-dashed border-border px-5 py-6 text-sm">
            <Upload className="h-5 w-5 text-muted-foreground" aria-hidden="true" />
            <p className="text-muted-foreground">
              Judgments you upload appear here. <Link to="/upload" className="link-inline font-medium">Upload a judgment</Link>
            </p>
          </div>
        ) : (
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {recent.data.slice(0, 4).map((c) => (
              <li key={c.case_id}>
                <Link
                  to={`/cases/${c.case_id}`}
                  className="card-lift flex h-full flex-col rounded-2xl border border-border bg-card p-4 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    <Scale className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="truncate">{[courtLabel(c.court), yearOf(c.judgment_date)].filter(Boolean).join(' · ') || 'Judgment'}</span>
                  </span>
                  <span className="mt-2 line-clamp-2 font-serif text-[15px] font-semibold leading-snug text-foreground">{displayCaseName(c.case_name)}</span>
                  <span className="mt-auto flex items-center gap-1.5 pt-3 text-xs text-muted-foreground">
                    <Clock className="h-3 w-3" aria-hidden="true" /> Added {relativeTime(c.created_at)} · {formatCount(c.chunk_count)} passages
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </motion.section>
    </motion.div>
  )
}
