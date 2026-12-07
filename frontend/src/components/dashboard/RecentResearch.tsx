import { Link } from 'react-router-dom'
import { MessageSquareText } from 'lucide-react'
import { ErrorState } from '@/components/ui/ErrorState'
import { relativeTime } from '@/lib/caseMeta'
import type { Conversation } from '@/types'
import { LINK_FOCUS, SectionHeader, SectionSkeleton } from './SectionHeader'

interface Props {
  conversations?: Conversation[]
  loading: boolean
  failed: boolean
  onRetry: () => void
}

const MAX_ITEMS = 5

/** The user's latest research conversations; each resumes that chat. */
export function RecentResearch({ conversations, loading, failed, onRetry }: Props) {
  const items = (conversations ?? [])
    .filter((c) => c.message_count > 0 && c.title && c.title !== 'New Conversation')
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .slice(0, MAX_ITEMS)

  return (
    <section aria-labelledby="research-heading">
      <SectionHeader
        id="research-heading"
        title="Recent research"
        action={
          items.length > 0 ? (
            <Link to="/chat" className={`text-xs font-medium text-muted-foreground transition-colors hover:text-primary ${LINK_FOCUS}`}>
              View all
            </Link>
          ) : undefined
        }
      />
      {loading ? (
        <SectionSkeleton rows={3} label="Loading recent research" />
      ) : failed ? (
        <ErrorState variant="banner" description="Couldn’t load your research history." onRetry={onRetry} />
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border px-4 py-5 text-sm">
          <p className="font-medium text-foreground">No research yet</p>
          <p className="mt-1 text-muted-foreground">
            Ask a question about your judgments and the conversation is saved here.{' '}
            <Link to="/chat" className={`font-medium text-foreground hover:text-primary ${LINK_FOCUS}`}>
              Start research →
            </Link>
          </p>
        </div>
      ) : (
        <ul className="space-y-1">
          {items.map((c) => (
            <li key={c.id}>
              <Link
                to={`/chat/${c.id}`}
                className="group -mx-2 flex items-start gap-2.5 rounded-lg px-2 py-2 transition-colors duration-150 hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
              >
                <MessageSquareText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block line-clamp-2 text-sm leading-snug text-foreground transition-colors group-hover:text-primary">
                    {c.title}
                  </span>
                  <time dateTime={c.updated_at} className="mt-0.5 block text-[11px] text-muted-foreground">
                    {relativeTime(c.updated_at)}
                  </time>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
