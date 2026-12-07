import { useEffect, useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { formatDistanceToNow } from 'date-fns'
import { ArrowRight, BotMessageSquare, FileUp, Search, Settings as SettingsIcon } from 'lucide-react'
import { authApi, casesApi, chatApi } from '@/services/api'
import { useAuthStore } from '@/store/authStore'
import { Skeleton } from '@/components/ui/Skeleton'
import { courtLabel, displayCaseName, formatCount, yearOf } from '@/lib/caseMeta'

// Lists are fetched up to this size; "100+" is shown beyond it.
const LIST_LIMIT = 100

const QUIET_LINK =
  'inline-flex items-center gap-1.5 rounded-sm text-sm font-medium text-legal-navy underline decoration-[#C8A951] decoration-1 underline-offset-4 hover:decoration-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C8A951]/60'

function Section({
  title,
  description,
  action,
  children,
}: {
  title: string
  description: string
  action?: ReactNode
  children: ReactNode
}) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="border-t border-border pt-6">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <h2 id={id} className="text-xs font-semibold uppercase tracking-[0.14em] text-foreground">
            {title}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}

function Avatar({ name, url }: { name: string; url: string | null }) {
  const [failed, setFailed] = useState(false)
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('')
  if (url && !failed) {
    return (
      <img
        src={url}
        alt=""
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="h-16 w-16 shrink-0 rounded-full border border-border object-cover sm:h-20 sm:w-20"
      />
    )
  }
  return (
    <div
      aria-hidden="true"
      className="flex h-16 w-16 shrink-0 items-center justify-center rounded-full border border-legal-gold/40 bg-accent font-serif text-2xl font-semibold text-primary sm:h-20 sm:w-20 sm:text-3xl"
    >
      {initials || '?'}
    </div>
  )
}

function Metric({ label, value, loading }: { label: string; value: string; loading: boolean }) {
  return (
    // Label first for screen readers; shown under the number, numbers top-aligned.
    <div className="flex flex-col">
      <dt className="order-2 mt-0.5 text-xs leading-snug text-muted-foreground">{label}</dt>
      <dd className="order-1 font-serif text-3xl font-semibold text-foreground tabular-nums lining-nums">
        {loading ? <Skeleton className="h-9 w-16" /> : value}
      </dd>
    </div>
  )
}

const capped = (n: number) => (n >= LIST_LIMIT ? `${LIST_LIMIT}+` : formatCount(n))

const QUICK_ACTIONS = [
  { to: '/upload', icon: FileUp, title: 'Upload Judgment', text: 'Add another case to your knowledge base.' },
  { to: '/search', icon: Search, title: 'Research Cases', text: 'Search your indexed judgments.' },
  { to: '/chat', icon: BotMessageSquare, title: 'Ask Legal AI', text: 'Get answers cited to the judgments.' },
  { to: '/settings', icon: SettingsIcon, title: 'Account Settings', text: 'Manage security and preferences.' },
]

export default function ProfilePage() {
  const { user: storedUser, setUser } = useAuthStore()
  // Shared with Settings: fresh account details.
  const me = useQuery({ queryKey: ['auth', 'me'], queryFn: authApi.me, staleTime: 60_000 })
  useEffect(() => {
    if (me.data) setUser(me.data)
  }, [me.data, setUser])
  const user = me.data ?? storedUser

  // Only judgments this account uploaded (lightweight metadata, no full text).
  const uploads = useQuery({
    queryKey: ['cases', 'mine'],
    queryFn: () => casesApi.list({ mine: true, page_size: LIST_LIMIT, sort_by: 'recent' }),
  })
  // This account's conversations (newest first); invalidated with ['conversations'].
  const conversations = useQuery({
    queryKey: ['conversations', 'profile', LIST_LIMIT],
    queryFn: () => chatApi.getConversations(1, LIST_LIMIT),
    staleTime: 30_000,
  })

  if (!user) return null

  const name = user.full_name || user.username
  const myCases = uploads.data ?? []
  const passages = myCases.reduce((sum, c) => sum + (c.chunk_count || 0), 0)
  const recent = (conversations.data ?? []).slice(0, 5)
  const memberSince = new Date(user.created_at).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })

  return (
    <div className="mx-auto max-w-[1080px] space-y-8 px-4 py-6 sm:px-6 md:px-8 md:py-8">
      {/* Profile header */}
      <header className="space-y-5">
        <p className="text-xs font-semibold uppercase tracking-wider text-primary">Profile · Your research identity</p>
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
          <Avatar name={name} url={user.avatar_url} />
          <div className="min-w-0 flex-1">
            <h1 className="font-serif text-2xl font-bold text-foreground text-balance sm:text-3xl">{name}</h1>
            <p className="mt-0.5 text-sm text-muted-foreground">
              @{user.username}
              <span className="mx-1.5 hidden text-border sm:inline">·</span>
              <span className="block break-all sm:inline">{user.email}</span>
            </p>
            <p className="mt-2 text-sm text-muted-foreground">
              {user.is_active ? 'Active account' : 'Inactive account'}
              <span className="mx-1.5 text-border">·</span>
              Member since {memberSince}
              <span className="mx-1.5 text-border">·</span>
              {user.google_connected ? 'Google account connected' : 'Email and password sign-in'}
              {user.is_admin && (
                <>
                  <span className="mx-1.5 text-border">·</span>
                  <span className="font-medium text-foreground">Administrator</span>
                </>
              )}
            </p>
          </div>
          <Link to="/settings" className={`${QUIET_LINK} sm:self-start sm:pt-2`}>
            Account settings <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
      </header>

      {/* Activity + quick actions */}
      <div className="grid gap-8 border-t border-border pt-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-labelledby="activity-heading">
          <h2 id="activity-heading" className="text-xs font-semibold uppercase tracking-[0.14em] text-foreground">
            Research activity
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">Your activity across the ChronoLegal research workspace.</p>
          {uploads.isError || conversations.isError ? (
            <p className="mt-5 text-sm text-muted-foreground">
              Your activity couldn’t be loaded right now.{' '}
              <button
                type="button"
                onClick={() => {
                  uploads.refetch()
                  conversations.refetch()
                }}
                className="font-medium text-primary hover:underline"
              >
                Try again
              </button>
            </p>
          ) : (
            <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-3">
              <Metric label="Judgments added" value={capped(myCases.length)} loading={uploads.isLoading} />
              <Metric label="Indexed passages from your uploads" value={formatCount(passages)} loading={uploads.isLoading} />
              <Metric
                label="Research conversations"
                value={capped(conversations.data?.length ?? 0)}
                loading={conversations.isLoading}
              />
            </dl>
          )}
        </section>

        <section aria-labelledby="actions-heading" className="lg:border-l lg:border-border lg:pl-8">
          <h2 id="actions-heading" className="text-xs font-semibold uppercase tracking-[0.14em] text-foreground">
            Quick actions
          </h2>
          <ul className="mt-3 divide-y divide-border/70">
            {QUICK_ACTIONS.map(({ to, icon: Icon, title, text }) => (
              <li key={to}>
                <Link
                  to={to}
                  className="group flex items-start gap-3 rounded-md py-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C8A951]/60"
                >
                  <Icon className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-medium text-foreground group-hover:text-interactive-ink">{title}</span>
                    <span className="block text-xs text-muted-foreground">{text}</span>
                  </span>
                  <ArrowRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground group-hover:text-interactive-ink" aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </div>

      {/* Your contribution */}
      <Section
        title="Your contribution"
        description="Judgments you’ve added to the ChronoLegal knowledge base."
        action={
          myCases.length > 0 ? (
            <Link to="/knowledge-base" className={QUIET_LINK}>
              Knowledge Base <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          ) : undefined
        }
      >
        {uploads.isLoading ? (
          <div className="space-y-3">
            {[0, 1].map((i) => (
              <Skeleton key={i} className="h-14 rounded-md" />
            ))}
          </div>
        ) : uploads.isError ? (
          <p className="text-sm text-muted-foreground">Your judgments couldn’t be loaded right now.</p>
        ) : myCases.length === 0 ? (
          <div className="rounded-md border border-dashed border-border px-4 py-6 text-sm">
            <p className="font-medium text-foreground">You haven’t added a judgment yet.</p>
            <p className="mt-1 text-muted-foreground">Build your own legal research corpus by uploading a judgment.</p>
            <Link to="/upload" className={`${QUIET_LINK} mt-3`}>
              Upload Judgment <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        ) : (
          <ul className="divide-y divide-border/70 border-y border-border/70">
            {myCases.map((c) => {
              const meta = [courtLabel(c.court), yearOf(c.judgment_date)].filter(Boolean).join(' · ')
              return (
                <li key={c.case_id} className="flex flex-col gap-2 py-3.5 sm:flex-row sm:items-center sm:gap-6">
                  <div className="min-w-0 flex-1">
                    <p className="font-serif text-[15px] font-semibold leading-snug text-foreground break-words">
                      {displayCaseName(c.case_name)}
                    </p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {meta || 'Court and year not recorded'}
                      <span className="mx-1.5 text-border">·</span>
                      Added {new Date(c.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' })}
                    </p>
                  </div>
                  <p className="text-xs text-muted-foreground tabular-nums sm:w-36 sm:text-right">
                    {c.is_embedded ? `${formatCount(c.chunk_count)} indexed passages` : 'Still processing'}
                  </p>
                  <Link to={`/cases/${c.case_id}`} className={`${QUIET_LINK} shrink-0`} aria-label={`View judgment: ${displayCaseName(c.case_name)}`}>
                    View judgment <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </li>
              )
            })}
          </ul>
        )}
      </Section>

      {/* Recent research */}
      <Section title="Recent research" description="Your latest research questions.">
        {conversations.isLoading ? (
          <div className="space-y-3">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-10 rounded-md" />
            ))}
          </div>
        ) : conversations.isError ? (
          <p className="text-sm text-muted-foreground">Your research history couldn’t be loaded right now.</p>
        ) : recent.length === 0 ? (
          <div className="rounded-md border border-dashed border-border px-4 py-6 text-sm">
            <p className="font-medium text-foreground">No research activity yet.</p>
            <p className="mt-1 text-muted-foreground">Start by asking ChronoLegal a question about your knowledge base.</p>
            <Link to="/chat" className={`${QUIET_LINK} mt-3`}>
              Start research <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        ) : (
          <ul className="divide-y divide-border/70 border-y border-border/70">
            {recent.map((conv) => (
              <li key={conv.id}>
                <Link
                  to={`/chat/${conv.id}`}
                  className="group flex flex-col gap-1 py-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C8A951]/60 sm:flex-row sm:items-center sm:gap-6"
                >
                  <span className="min-w-0 flex-1 text-sm text-foreground group-hover:text-interactive-ink line-clamp-2">
                    {conv.title || 'Untitled research'}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {formatDistanceToNow(new Date(conv.updated_at), { addSuffix: true })}
                  </span>
                  <span className="hidden shrink-0 items-center gap-1 text-xs font-medium text-legal-navy sm:inline-flex">
                    Open research <ArrowRight className="h-3 w-3" aria-hidden="true" />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  )
}
