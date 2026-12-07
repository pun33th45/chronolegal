import { AlertTriangle, HelpCircle } from 'lucide-react'
import type { TemporalAnswer, TemporalEventSummary } from '@/types'
import { cn } from '@/utils/cn'
import { CATEGORY_BG, CATEGORY_TEXT, categoryOf, formatDateLabel, formatGap, parseEventDate, PRECISION_LABEL, shortLabel } from '@/features/temporal/eventModel'
import { CitationChip } from './AnswerBody'

/**
 * Vertical timeline of the events the temporal reasoning returned (date on
 * the left, event card on the right, real gaps between dated events). Only
 * fields from the backend's TemporalAnswer are shown.
 */
export function TemporalTimeline({ answer }: { answer: TemporalAnswer }) {
  const events = answer.events
  return (
    <div className="space-y-3" data-testid="temporal-timeline">
      {(answer.gap || answer.relation) && <ReasoningHeadline answer={answer} />}
      <ol className="relative">
        {events.map((e, i) => {
          const prev = i > 0 ? parseEventDate(events[i - 1].event_date) : null
          const cur = parseEventDate(e.event_date)
          const gap = prev && cur ? formatGap(prev, cur) : null
          return (
            <li key={e.event_id}>
              {gap && gap !== 'same day' && (
                <div className="flex items-center gap-3 py-1 pl-[7.5rem] text-[11px] italic text-muted-foreground" aria-label={`${gap} later`}>
                  <span className="h-px w-4 bg-border" aria-hidden="true" />
                  {gap} later
                </div>
              )}
              <TimelineRow e={e} n={e.chunk_id ? answer.citation_map?.[e.chunk_id] : undefined} last={i === events.length - 1} />
            </li>
          )
        })}
      </ol>
      {answer.undetermined.length > 0 && (
        <details className="rounded-lg border border-dashed border-border px-3 py-2 text-xs">
          <summary className="cursor-pointer text-muted-foreground">
            {answer.undetermined.length} event{answer.undetermined.length === 1 ? '' : 's'} could not be placed relative to the question
          </summary>
          <ul className="mt-2 space-y-1">
            {answer.undetermined.map((e) => (
              <li key={e.event_id}>
                <span className="font-medium text-foreground">{shortLabel(e.event_label)}</span> ({formatDateLabel(e.event_date)}) —{' '}
                <span className="text-muted-foreground">{e.reason}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {answer.contradictions.map((c, i) => (
        <div key={i} className="flex gap-2 rounded-lg border border-verify-unsupported/30 bg-verify-unsupported/5 p-2.5 text-xs">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 flex-shrink-0 text-verify-unsupported" aria-hidden="true" />
          <p><strong className="text-verify-unsupported">Conflict in the source:</strong> {c.detail}</p>
        </div>
      ))}
      {answer.excluded_cited_events > 0 && (
        <p className="text-[11px] text-muted-foreground">
          {answer.excluded_cited_events} event{answer.excluded_cited_events === 1 ? '' : 's'} narrated from cited precedents were left out.
        </p>
      )}
    </div>
  )
}

function TimelineRow({ e, n, last }: { e: TemporalEventSummary; n?: number; last: boolean }) {
  const cat = categoryOf(e.event_type)
  const dated = !!e.event_date
  return (
    <div className="grid grid-cols-[6.5rem_1rem_1fr] gap-x-2">
      <div className="pt-2.5 text-right">
        <p className={cn('text-[13px] font-semibold tabular-nums leading-tight', dated ? 'text-foreground' : 'text-muted-foreground')}>
          {dated ? formatDateLabel(e.event_date) : e.inferred_date ? formatDateLabel(e.inferred_date) : 'Undated'}
        </p>
        <p className="mt-0.5 text-[10px] text-muted-foreground">
          {dated ? (e.date_precision !== 'day' ? PRECISION_LABEL[e.date_precision] : '') : e.inferred_date ? 'inferred' : 'not stated'}
        </p>
      </div>
      <div className="relative flex justify-center" aria-hidden="true">
        <span className={cn('absolute top-0 w-px bg-border', last ? 'h-4' : 'bottom-0')} />
        <span
          className={cn('relative mt-3.5 h-2.5 w-2.5 rounded-full ring-2 ring-background', dated ? CATEGORY_BG[cat] : 'border-2 border-dashed border-muted-foreground bg-background')}
        />
      </div>
      <div className={cn('mb-2 rounded-lg border bg-card px-3 py-2', dated ? 'border-border' : 'border-dashed border-border')}>
        <p className="flex flex-wrap items-center gap-x-2 text-sm font-medium text-foreground">
          <span className={cn('text-[10px] font-semibold uppercase tracking-wide', CATEGORY_TEXT[cat])}>{shortLabel(e.event_label)}</span>
          {n !== undefined && <CitationChip n={n} />}
        </p>
        <p className="mt-1 text-[13px] leading-relaxed text-foreground/85">{e.sentence ?? e.event_description}</p>
        {e.inference_note && <p className="mt-1 text-[11px] italic text-verify-partial">{e.inference_note}</p>}
      </div>
    </div>
  )
}

function ReasoningHeadline({ answer }: { answer: TemporalAnswer }) {
  const { gap, relation } = answer
  return (
    <div className="rounded-lg bg-accent/50 px-3 py-2 text-sm text-foreground">
      {gap && (gap.computable ? (
        gap.exact ? (
          <p>
            Time between the events: <strong>{Math.abs(gap.days!).toLocaleString()} days</strong>
            {gap.breakdown && <span className="text-muted-foreground"> ({gap.breakdown.years} yr, {gap.breakdown.months} mo, {gap.breakdown.days} d)</span>}
          </p>
        ) : (
          <p>Between <strong>{gap.min_days}</strong> and <strong>{gap.max_days}</strong> days <span className="text-muted-foreground">— {gap.reason}</span></p>
        )
      ) : (
        <p className="flex items-center gap-1.5 text-verify-partial"><HelpCircle className="h-3.5 w-3.5" aria-hidden="true" /> Duration not computable: {gap.reason}</p>
      ))}
      {relation && (relation.relation ? (
        <p className="text-muted-foreground">Order: {relation.reason}{relation.answer && <> — <strong className="text-foreground">{relation.answer}</strong></>}</p>
      ) : (
        <p className="flex items-center gap-1.5 text-verify-partial"><HelpCircle className="h-3.5 w-3.5" aria-hidden="true" /> Order cannot be determined: {relation.reason}</p>
      ))}
    </div>
  )
}
