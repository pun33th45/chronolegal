import { Link } from 'react-router-dom'
import { ArrowRight, GitBranch } from 'lucide-react'
import { courtLabel, displayCaseName, yearOf } from '@/lib/caseMeta'
import type { LegalCaseSummary } from '@/types'
import { LINK_FOCUS, SectionHeader, SectionSkeleton } from './SectionHeader'

interface Props {
  /** The dashboard's "recently indexed" list (no extra request). */
  cases?: LegalCaseSummary[]
  loading: boolean
  /** The shared request failed: "Recently indexed" shows the one retry banner. */
  failed: boolean
}

/**
 * Quick links to a judgment's Events & Graph tab. Only judgments with indexed
 * passages are listed: those are the ones events can be extracted from (the
 * case page extracts them on first open). No counts are shown, because none
 * are known without opening the judgment.
 */
export function ExploreTimeline({ cases, loading, failed }: Props) {
  if (failed) return null
  const ready = (cases ?? []).filter((c) => c.is_embedded && c.chunk_count > 0).slice(0, 3)
  return (
    <section aria-labelledby="timeline-heading">
      <SectionHeader id="timeline-heading" title="Explore a timeline" />
      {loading ? (
        <SectionSkeleton rows={3} label="Loading judgments" />
      ) : ready.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border px-5 py-5 text-sm">
          <p className="font-medium text-foreground">No timelines yet</p>
          <p className="mt-1 text-muted-foreground">
            Once a judgment is indexed, its dated events and how they relate appear on its Events &amp; Graph tab.
          </p>
        </div>
      ) : (
        <ul className="space-y-2">
          {ready.map((c) => {
            const meta = [courtLabel(c.court), yearOf(c.judgment_date)].filter(Boolean).join(' · ')
            return (
              <li key={c.case_id}>
                <Link
                  to={`/cases/${c.case_id}?tab=events`}
                  className={`card-lift group flex items-center gap-3 rounded-xl border border-border bg-card px-3.5 py-3 shadow-sm ${LINK_FOCUS}`}
                >
                  <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-interactive/10 text-interactive-ink" aria-hidden="true">
                    <GitBranch className="h-4 w-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-foreground">{displayCaseName(c.case_name)}</span>
                    <span className="block truncate text-xs text-muted-foreground">{meta || 'Events & graph'}</span>
                  </span>
                  <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-interactive-ink" aria-hidden="true" />
                  <span className="sr-only">: open events and graph</span>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
