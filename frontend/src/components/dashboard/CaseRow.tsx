import { Link } from 'react-router-dom'
import { ArrowRight, Layers } from 'lucide-react'
import { Tooltip } from '@/components/ui/Tooltip'
import { courtLabel, displayCaseName, formatCount, formatJudgmentDate } from '@/lib/caseMeta'
import type { LegalCaseSummary } from '@/types'

/**
 * One judgment in "Recently indexed": legal metadata first (name, court,
 * judgment date, bench as recorded). Only fields the data actually has are
 * shown — there is no citation or subject-tag data to display yet.
 */
export function CaseRow({ caseData }: { caseData: LegalCaseSummary }) {
  const court = courtLabel(caseData.court)
  const date = formatJudgmentDate(caseData.judgment_date)
  const judges = caseData.judges?.filter(Boolean) ?? []
  const passages = `${formatCount(caseData.chunk_count)} indexed ${caseData.chunk_count === 1 ? 'passage' : 'passages'}`

  return (
    <li>
      <Link
        to={`/cases/${caseData.case_id}`}
        className="group -mx-3 flex items-start gap-4 rounded-lg px-3 py-4 transition-colors duration-150 hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
      >
        <div className="min-w-0 flex-1">
          <p className="break-words font-serif text-[15px] font-semibold leading-snug text-foreground transition-colors group-hover:text-[#8A6A1F]">
            {displayCaseName(caseData.case_name)}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {court ?? 'Court not recorded'}
            <span aria-hidden="true"> · </span>
            {date ?? 'Date not recorded'}
          </p>
          {judges.length > 0 && (
            <p className="mt-0.5 truncate text-xs text-muted-foreground">
              <span className="sr-only">Bench: </span>
              {judges.slice(0, 2).join(', ')}
              {judges.length > 2 ? ` +${judges.length - 2}` : ''}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-3 pt-0.5 text-muted-foreground">
          <Tooltip content={passages}>
            <span aria-label={passages} className="inline-flex">
              <Layers className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </Tooltip>
          <ArrowRight className="h-4 w-4 transition-transform duration-150 group-hover:translate-x-0.5" aria-hidden="true" />
        </div>
      </Link>
    </li>
  )
}
