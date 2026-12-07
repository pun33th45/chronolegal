import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { useQuery } from '@tanstack/react-query'
import { casesApi, chatApi, searchApi } from '@/services/api'
import { useAuthStore } from '@/store/authStore'
import { ErrorState } from '@/components/ui/ErrorState'
import { CaseRow } from '@/components/dashboard/CaseRow'
import { ExploreTimeline } from '@/components/dashboard/ExploreTimeline'
import { KnowledgeBaseCard } from '@/components/dashboard/KnowledgeBaseCard'
import { RecentResearch } from '@/components/dashboard/RecentResearch'
import { SearchHero } from '@/components/dashboard/SearchHero'
import { LINK_FOCUS, SectionHeader, SectionSkeleton } from '@/components/dashboard/SectionHeader'
import { titleCase } from '@/lib/caseMeta'
import { SECTION_RETRY, SECTION_TIMEOUT_MS, withTimeout } from '@/lib/queryTimeout'
import type { CaseStats } from '@/types'

const fade = { initial: { opacity: 0, y: 4 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.18 } }

function scopeHint(stats: CaseStats | undefined): string | null {
  if (!stats || stats.total_judgments === 0) return null
  const j = `${stats.total_judgments.toLocaleString('en-IN')} ${stats.total_judgments === 1 ? 'judgment' : 'judgments'}`
  if (!stats.courts) return `Searching ${j}`
  return `Searching ${j} across ${stats.courts} ${stats.courts === 1 ? 'court' : 'courts'}`
}

export default function DashboardPage() {
  const { user } = useAuthStore()

  // Each section has its own request, cap and retry, so a slow one never
  // holds up the others and no skeleton outlives ~13 s.
  const stats = useQuery({
    queryKey: ['cases', 'stats'],
    queryFn: () => withTimeout(casesApi.stats(), SECTION_TIMEOUT_MS),
    retry: SECTION_RETRY,
    staleTime: 60_000,
  })
  const recent = useQuery({
    queryKey: ['cases', 'recent'],
    queryFn: () => withTimeout(casesApi.list({ page_size: 5, sort_by: 'recent' }), SECTION_TIMEOUT_MS),
    retry: SECTION_RETRY,
    staleTime: 30_000,
  })
  // Shares the Legal AI Chat page's cache entry.
  const conversations = useQuery({
    queryKey: ['conversations'],
    queryFn: () => withTimeout(chatApi.getConversations(), SECTION_TIMEOUT_MS),
    retry: SECTION_RETRY,
    staleTime: 30_000,
  })
  // Court options for the search filter; same cache entry as the Search page.
  const filterOptions = useQuery({
    queryKey: ['search', 'filters'],
    queryFn: () => withTimeout(searchApi.filters(), SECTION_TIMEOUT_MS),
    retry: SECTION_RETRY,
    staleTime: 5 * 60_000,
  })

  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const firstName = titleCase(user?.full_name?.split(' ')[0] || user?.username || '')

  return (
    <div className="mx-auto w-full max-w-[1320px] px-4 py-6 sm:px-6 md:py-8 lg:px-8">
      <motion.header {...fade} className="hero-band mb-6 rounded-2xl border border-border px-6 py-7 shadow-sm md:mb-8 md:px-8 md:py-9">
        <p className="eyebrow mb-2">Legal Research Workspace</p>
        <h1 className="font-serif text-3xl font-bold leading-tight tracking-tight text-foreground md:text-[2.5rem]">
          {greeting}
          {firstName ? `, ${firstName}` : ''}.
        </h1>
        <p className="mt-2 max-w-2xl text-muted-foreground">
          Search your indexed case law, explore judgments, or start a new research question.
        </p>
      </motion.header>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="space-y-8 lg:col-span-8">
          <motion.div {...fade}>
            <SearchHero scopeHint={scopeHint(stats.data)} courts={filterOptions.data?.courts ?? []} />
          </motion.div>

          <motion.section {...fade} aria-labelledby="recent-heading">
            <SectionHeader
              id="recent-heading"
              title="Recently indexed"
              action={
                recent.data && recent.data.length > 0 ? (
                  <Link to="/knowledge-base" className={`text-xs font-medium text-muted-foreground transition-colors hover:text-interactive-ink ${LINK_FOCUS}`}>
                    View all
                  </Link>
                ) : undefined
              }
            />
            {recent.isLoading ? (
              <SectionSkeleton rows={4} label="Loading recently indexed judgments" />
            ) : recent.isError ? (
              <ErrorState variant="banner" description="Couldn’t load recently indexed judgments." onRetry={() => recent.refetch()} />
            ) : !recent.data || recent.data.length === 0 ? (
              <div className="rounded-xl border border-dashed border-border px-5 py-6 text-sm">
                <p className="font-medium text-foreground">No judgments indexed yet</p>
                <p className="mt-1 text-muted-foreground">
                  Judgments you upload appear here.{' '}
                  <Link to="/upload" className={`font-medium text-foreground hover:text-interactive-ink ${LINK_FOCUS}`}>
                    Upload Judgment →
                  </Link>
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-border border-y border-border">
                {recent.data.map((c) => (
                  <CaseRow key={c.case_id} caseData={c} />
                ))}
              </ul>
            )}
          </motion.section>
        </div>

        <motion.aside {...fade} className="space-y-8 lg:col-span-4" aria-label="Overview">
          <KnowledgeBaseCard
            stats={stats.data}
            loading={stats.isLoading}
            failed={stats.isError}
            onRetry={() => stats.refetch()}
          />
          <RecentResearch
            conversations={conversations.data}
            loading={conversations.isLoading}
            failed={conversations.isError}
            onRetry={() => conversations.refetch()}
          />
          <ExploreTimeline cases={recent.data} loading={recent.isLoading} failed={recent.isError} />
        </motion.aside>
      </div>
    </div>
  )
}
