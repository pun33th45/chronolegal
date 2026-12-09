import { Link } from 'react-router-dom'
import { FileText, X } from 'lucide-react'
import type { LegalEvent, TemporalRelation } from '@/types'
import { DATE_ROLE_LABEL, dateRole, entityTypeLabel, eventTitle, formatDateLabel, type GraphEntity } from './eventModel'

const RELATION_WORDS: Record<string, string> = {
  BEFORE: 'happened before',
  AFTER: 'happened after',
  SIMULTANEOUS: 'happened at the same time as',
  INCLUDES: 'includes',
  DURING: 'happened during',
  OVERLAP: 'overlaps with',
}

function chunkIndexOf(chunkId: string | null | undefined): number | null {
  const m = /__chunk_(\d+)$/.exec(chunkId ?? '')
  return m ? Number(m[1]) : null
}

function PassageLink({ caseId, caseName, index, children }: { caseId: string; caseName: string; index: number | null; children: React.ReactNode }) {
  if (index == null) return <span className="text-muted-foreground">Passage not recorded</span>
  return (
    <Link to={`/cases/${encodeURIComponent(caseId)}/source?passage=${index}&name=${encodeURIComponent(caseName)}`}
      className="inline-flex items-center gap-1 font-medium text-interactive-ink hover:underline">
      <FileText className="h-3.5 w-3.5" aria-hidden="true" /> {children}
    </Link>
  )
}

function EventLine({ e, onSelectEvent }: { e: LegalEvent; onSelectEvent: (id: string) => void }) {
  return (
    <button type="button" onClick={() => onSelectEvent(e.event_id)}
      className="block w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-left text-xs hover:border-foreground/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
      <span className="font-medium text-foreground">{eventTitle(e)}</span>
      <span className="ml-1.5 text-muted-foreground">
        {e.event_date ? `${DATE_ROLE_LABEL[dateRole(e.event_type)]}: ${formatDateLabel(e.event_date)}` : 'no stated date'}
        {e.narrative_scope === 'cited_case' && ' · cited precedent'}
      </span>
    </button>
  )
}

/**
 * Details for what was clicked in the graph: a relation (with the sentence or
 * dates it rests on) or an entity (with the events whose sentence names it).
 */
export function GraphDetails({
  relation, entity, events, caseId, caseName, onSelectEvent, onClose,
}: {
  relation: TemporalRelation | null
  entity: GraphEntity | null
  events: LegalEvent[]
  caseId: string
  caseName: string
  onSelectEvent: (id: string) => void
  onClose: () => void
}) {
  if (!relation && !entity) return null
  const byId = new Map(events.map((e) => [e.event_id, e]))
  return (
    <section aria-label={relation ? 'Relation evidence' : 'Entity details'} data-testid="graph-details"
      className="space-y-2.5 rounded-lg border border-border bg-muted/20 p-3 text-sm">
      <div className="flex items-start gap-2">
        <h3 className="flex-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          {relation ? 'Relation and its evidence' : entityTypeLabel(entity!.type)}
        </h3>
        <button type="button" onClick={onClose} aria-label="Close details" className="rounded p-0.5 text-muted-foreground hover:text-foreground">
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {relation && (() => {
        const a = byId.get(relation.source)
        const b = byId.get(relation.target)
        const stated = relation.basis === 'textual_cue'
        return (
          <>
            <div className="space-y-1">
              {a && <EventLine e={a} onSelectEvent={onSelectEvent} />}
              <p className="pl-2.5 text-xs font-medium">{RELATION_WORDS[relation.relation] ?? relation.relation.toLowerCase()}</p>
              {b && <EventLine e={b} onSelectEvent={onSelectEvent} />}
            </div>
            <p className="text-xs">
              <span className={stated ? 'font-semibold text-foreground' : 'font-semibold text-muted-foreground'}>
                {stated ? 'Stated in the judgment' : 'Computed from the two dates — inferred, not stated in the text'}
              </span>
              <span className="text-muted-foreground"> · confidence {Math.round(relation.confidence * 100)}%</span>
            </p>
            {stated ? (
              <>
                <blockquote className="border-l-2 border-interactive/50 pl-2.5 text-xs italic text-foreground" data-testid="relation-evidence">
                  {relation.evidence}
                </blockquote>
                {relation.cue && <p className="text-[11px] text-muted-foreground">Ordering words: “{relation.cue}”</p>}
                <p className="text-xs"><PassageLink caseId={caseId} caseName={caseName} index={chunkIndexOf(relation.evidence_chunk_id)}>Open the source passage</PassageLink></p>
              </>
            ) : (
              <>
                <p className="text-xs text-muted-foreground" data-testid="relation-evidence">{relation.evidence}</p>
                <p className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
                  {a && <PassageLink caseId={caseId} caseName={caseName} index={a.source_passage.chunk_index}>Passage of the first event</PassageLink>}
                  {b && <PassageLink caseId={caseId} caseName={caseName} index={b.source_passage.chunk_index}>Passage of the second event</PassageLink>}
                </p>
              </>
            )}
          </>
        )
      })()}
      {entity && (
        <>
          <p className="font-medium">{entity.name}</p>
          <p className="text-xs text-muted-foreground">
            Named in the source sentence of {entity.eventIds.length} event{entity.eventIds.length === 1 ? '' : 's'}. Being named in a sentence
            does not mean it decided or took part in the event — read each sentence.
          </p>
          <div className="space-y-1">
            {entity.eventIds.map((id) => byId.get(id)).filter(Boolean).map((e) => <EventLine key={e!.event_id} e={e!} onSelectEvent={onSelectEvent} />)}
          </div>
        </>
      )}
    </section>
  )
}
