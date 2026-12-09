import { Link } from 'react-router-dom'
import { AlertTriangle, CalendarClock, HelpCircle } from 'lucide-react'
import type { TemporalAnswer } from '@/types'
import { Badge } from '@/components/ui/Badge'
import { formatDateLabel, shortLabel } from './eventModel'

const STATUS: Record<string, { label: string; variant: 'success' | 'warning' | 'danger' | 'secondary' }> = {
  answered: { label: 'Answered from the event graph', variant: 'success' },
  answered_with_conflicts: { label: 'Answered — source has conflicts', variant: 'warning' },
  answered_empty: { label: 'No events found in that range', variant: 'secondary' },
  undetermined: { label: 'Order cannot be determined', variant: 'warning' },
  insufficient_dates: { label: 'Dates not stated', variant: 'warning' },
  anchor_not_found: { label: 'Event not found in this judgment', variant: 'danger' },
  no_events: { label: 'No events extracted', variant: 'danger' },
  not_temporal: { label: 'Not a temporal question', variant: 'secondary' },
}

export const TEMPORAL_EXAMPLES = [
  'What is the chronological sequence of events?',
  'What happened before the filing of the appeal?',
  'What happened after the initial complaint?',
  'Which events occurred between the complaint and the final judgment?',
  'Was the order passed before or after the petition?',
  'How long was it between the arrest and the release?',
]

function passageHref(caseId: string | null, chunkIndex: number | null, caseName?: string | null) {
  if (!caseId || chunkIndex === null || chunkIndex === undefined) return null
  const name = caseName ? `&name=${encodeURIComponent(caseName)}` : ''
  return `/cases/${caseId}/source?passage=${chunkIndex}${name}`
}

/**
 * The structured result of graph-based temporal reasoning: what was asked,
 * which events the question's phrases were matched to, the ordered events
 * (each linked to its source passage), the computed relation or time gap,
 * and any contradictions or undeterminable cases — shown, not hidden.
 */
export function TemporalAnswerView({ answer, compact }: { answer: TemporalAnswer; compact?: boolean }) {
  const status = STATUS[answer.status] ?? { label: answer.status, variant: 'secondary' as const }
  const kind = answer.intent.kind
  // Readable names for event ids (anchors and listed events carry labels + dates).
  const names = new Map<string, string>()
  for (const a of answer.anchors) if (a.event_id && a.event_label) names.set(a.event_id, `${shortLabel(a.event_label)}${a.event_date ? ` (${formatDateLabel(a.event_date)})` : ''}`)
  for (const e of answer.events) if (!names.has(e.event_id)) names.set(e.event_id, `${shortLabel(e.event_label)}${e.event_date ? ` (${formatDateLabel(e.event_date)})` : ''}`)
  const nameOf = (id: string) => names.get(id) ?? 'another event'
  return (
    <div className="space-y-3 text-sm" data-testid="temporal-answer">
      <div className="flex flex-wrap items-center gap-2">
        <CalendarClock className="w-4 h-4 text-interactive-ink" />
        <span className="font-medium">Temporal reasoning</span>
        {kind && <Badge variant="navy">{kind}</Badge>}
        <Badge variant={status.variant}>{status.label}</Badge>
        {answer.case_name && !compact && <span className="text-xs text-muted-foreground">{answer.case_name}</span>}
      </div>

      {answer.anchors.length > 0 && (
        <div className="flex flex-wrap gap-2 text-xs">
          {answer.anchors.map((a) => (
            <span key={a.phrase} className="rounded-md border border-border px-2 py-1">
              “{a.phrase}” →{' '}
              {a.event_id ? (
                <strong>
                  {shortLabel(a.event_label ?? '')} ({a.event_date ? formatDateLabel(a.event_date) : 'undated'})
                </strong>
              ) : (
                <span className="text-destructive">no matching event</span>
              )}
            </span>
          ))}
        </div>
      )}

      {answer.relation && (
        <p>
          {answer.relation.relation ? (
            <>
              <strong>{nameOf(answer.relation.source)}</strong> is <strong>{answer.relation.relation.toLowerCase()}</strong>{' '}
              <strong>{nameOf(answer.relation.target)}</strong>
              {answer.relation.answer && <> — answer: <strong>{answer.relation.answer}</strong></>}
              <span className="text-muted-foreground"> ({answer.relation.reason})</span>
            </>
          ) : (
            <span className="inline-flex items-center gap-1 text-verify-partial">
              <HelpCircle className="w-3.5 h-3.5" /> Cannot be determined: {answer.relation.reason}
            </span>
          )}
        </p>
      )}

      {answer.gap && (
        <p>
          {answer.gap.computable ? (
            answer.gap.exact ? (
              <>
                Time between the events: <strong>{Math.abs(answer.gap.days!)} days</strong> ({answer.gap.breakdown?.years} y,{' '}
                {answer.gap.breakdown?.months} m, {answer.gap.breakdown?.days} d)
              </>
            ) : (
              <>
                Between <strong>{answer.gap.min_days}</strong> and <strong>{answer.gap.max_days}</strong> days —{' '}
                <span className="text-muted-foreground">{answer.gap.reason}</span>
              </>
            )
          ) : (
            <span className="text-verify-partial">Not computable: {answer.gap.reason}</span>
          )}
          {answer.gap.notes?.map((n) => (
            <span key={n} className="block text-xs text-muted-foreground">Note: {n}</span>
          ))}
        </p>
      )}

      {answer.events.length > 0 && (
        <ol className="space-y-1.5 border-l-2 border-interactive/30 pl-3">
          {answer.events.map((e) => {
            const href = passageHref(answer.case_id, e.chunk_index, answer.case_name)
            const n = e.chunk_id ? answer.citation_map?.[e.chunk_id] : undefined
            return (
              <li key={e.event_id} className="text-xs leading-relaxed">
                <span className="font-semibold text-foreground">
                  {e.event_date ? formatDateLabel(e.event_date) : e.inferred_date ? `${formatDateLabel(e.inferred_date)} (inferred)` : 'date not stated'}
                  {e.event_date && e.date_precision !== 'day' && ` (${e.date_precision})`}
                </span>{' '}
                <span className="font-medium">{e.event_label}</span>
                {n && <span className="ml-1 text-interactive-ink">[{n}]</span>}
                <span className="block text-muted-foreground">“{e.event_description}”</span>
                {e.inference_note && <span className="block italic text-verify-partial">{e.inference_note}</span>}
                {href && !compact && (
                  <Link to={href} className="text-interactive-ink hover:underline">
                    View source passage
                  </Link>
                )}
              </li>
            )
          })}
        </ol>
      )}

      {answer.undetermined.length > 0 && (
        <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">
            {answer.undetermined.length} event(s) could not be placed relative to the question
          </summary>
          <ul className="mt-1 space-y-1">
            {answer.undetermined.map((e) => (
              <li key={e.event_id}>
                {shortLabel(e.event_label)} ({e.event_date ? formatDateLabel(e.event_date) : 'undated'}) — <span className="text-muted-foreground">{e.reason}</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {answer.contradictions.map((c, i) => (
        <div key={i} className="flex gap-2 rounded-md border border-destructive/30 bg-destructive/5 p-2 text-xs">
          <AlertTriangle className="w-3.5 h-3.5 text-destructive shrink-0 mt-0.5" />
          <div>
            <strong>{c.type.replace('_', ' ')}</strong>: {c.detail}
          </div>
        </div>
      ))}

      {(answer.status === 'anchor_not_found' || answer.status === 'no_events') && (
        <p className="text-xs text-muted-foreground">{answer.explanation}</p>
      )}
      {answer.excluded_cited_events > 0 && (
        <p className="text-[11px] text-muted-foreground">
          {answer.excluded_cited_events} event(s) narrated from cited precedents were excluded.
        </p>
      )}
    </div>
  )
}
