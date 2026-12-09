import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ChevronLeft, ChevronRight, FileText, Info, Loader2, MessageSquareText, Quote, Sparkles } from 'lucide-react'
import { casesApi } from '@/services/api'
import type { LegalEvent, TemporalContradiction, TemporalGraph } from '@/types'
import { Drawer } from '@/components/ui/Drawer'
import { findLoose } from '@/features/chat/answerModel'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { cn } from '@/utils/cn'
import { CATEGORY_BG, categoryLabel, categoryOf, DATE_ROLE_LABEL, dateRole, eventTitle, formatDateLabel, PRECISION_LABEL, shortLabel } from './eventModel'
import { RELATION_WORDS, relationFrom, relationsOf } from './timelineModel'

const ENTITY_LABEL: Record<string, string> = {
  persons: 'People', parties: 'Parties', courts: 'Courts', organizations: 'Organisations', legal_provisions: 'Provisions',
}

/** Question to pre-fill in Research Chat for an event (the user can edit it). */
export function askAboutEvent(e: LegalEvent): string {
  const what = shortLabel(e.event_label).toLowerCase()
  return e.event_date
    ? `What happened before and after the ${what} on ${formatDateLabel(e.event_date)}?`
    : `When did the ${what} happen, and what happened around it?`
}

/**
 * Event details, shared by every view. "Stated in the judgment" holds only
 * what the text says (its sentence, wording of the date, ordering words);
 * "Inferred by ChronoLegal" holds what the rules computed from it.
 */
export function EventDrawer({
  event, graph, caseId, caseName, ordered, onSelect, onClose,
}: {
  event: LegalEvent | null
  graph: TemporalGraph
  caseId: string
  caseName: string
  /** Chronological order of the shown events, for previous / next. */
  ordered: string[]
  onSelect: (id: string) => void
  onClose: () => void
}) {
  const isDesktop = useMediaQuery('(min-width: 1024px)')
  const i = event ? ordered.indexOf(event.event_id) : -1
  const prev = i > 0 ? ordered[i - 1] : null
  const next = i >= 0 && i < ordered.length - 1 ? ordered[i + 1] : null
  const chatHref = event
    ? `/chat?case=${encodeURIComponent(caseId)}&name=${encodeURIComponent(caseName)}&q=${encodeURIComponent(askAboutEvent(event))}`
    : '#'

  return (
    <Drawer
      open={!!event}
      onClose={onClose}
      side={isDesktop ? 'right' : 'bottom'}
      modal={!isDesktop}
      title={event ? eventTitle(event) : ''}
      description={event ? <DateLine event={event} /> : undefined}
      footer={
        event && (
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={chatHref}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
            >
              <MessageSquareText className="h-4 w-4" aria-hidden="true" /> Ask about this event
            </Link>
            <div className="ml-auto flex items-center gap-1">
              <NavBtn label="Previous event" disabled={!prev} onClick={() => prev && onSelect(prev)}><ChevronLeft className="h-4 w-4" /></NavBtn>
              <span className="text-xs tabular-nums text-muted-foreground">{i + 1} / {ordered.length}</span>
              <NavBtn label="Next event" disabled={!next} onClick={() => next && onSelect(next)}><ChevronRight className="h-4 w-4" /></NavBtn>
            </div>
          </div>
        )
      }
    >
      {event && <EventDetails event={event} graph={graph} caseId={caseId} caseName={caseName} onSelect={onSelect} />}
    </Drawer>
  )
}

function DateLine({ event }: { event: LegalEvent }) {
  const cat = categoryOf(event.event_type)
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
      {event.event_date && <span data-testid="date-role">{DATE_ROLE_LABEL[dateRole(event.event_type)]}:</span>}
      <span className="font-medium text-foreground">{event.event_date ? formatDateLabel(event.event_date) : 'Date not stated'}</span>
      {event.event_date && <span>· {PRECISION_LABEL[event.date_precision]}{event.date_qualifier === 'approximate' ? ', approximate' : ''}</span>}
      <span className="inline-flex items-center gap-1">
        · <span className={cn('h-2 w-2 rounded-full', CATEGORY_BG[cat])} aria-hidden="true" /> {categoryLabel(cat)}
      </span>
    </span>
  )
}

function EventDetails({ event, graph, caseId, caseName, onSelect }: {
  event: LegalEvent; graph: TemporalGraph; caseId: string; caseName: string; onSelect: (id: string) => void
}) {
  const idx = event.source_passage.chunk_index
  const passage = useQuery({
    queryKey: ['case-passage', caseId, idx],
    queryFn: () => casesApi.getPassage(caseId, idx!),
    enabled: idx !== null && idx !== undefined,
    staleTime: Infinity,
  })
  const byId = new Map(graph.events.map((e) => [e.event_id, e]))
  const rels = relationsOf(event.event_id, graph.relations)
  const stated = rels.filter((r) => r.basis === 'textual_cue')
  const computed = rels.filter((r) => r.basis !== 'textual_cue')
  const conflicts: TemporalContradiction[] = graph.contradictions.filter((c) => c.events.includes(event.event_id))
  const entities = Object.entries(event.entities ?? {}).filter(([, v]) => v?.length)
  const sentence = event.source_passage.sentence
  const text = passage.data?.content ?? ''
  const range = text ? findLoose(text, sentence) : null
  const markRef = useRef<HTMLElement>(null)
  const markAt = range?.[0]
  useEffect(() => { markRef.current?.scrollIntoView?.({ block: 'nearest' }) }, [markAt, event.event_id])

  const name = (id: string) => {
    const e = byId.get(id)
    return e ? eventTitle(e) : 'another event'
  }

  return (
    <div className="space-y-5 text-sm" data-testid="event-inspector">
      {conflicts.length > 0 && (
        <div role="note" className="flex gap-2 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-xs">
          <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-destructive" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold text-destructive">The judgment is inconsistent about this event</p>
            {conflicts.map((c, k) => <p key={k}>{c.detail}</p>)}
            <p className="text-muted-foreground">Shown as found; ChronoLegal does not pick one side.</p>
          </div>
        </div>
      )}

      <section aria-labelledby="stated-h" className="space-y-2.5">
        <h3 id="stated-h" className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          <Quote className="h-3.5 w-3.5" aria-hidden="true" /> Stated in the judgment
        </h3>
        <blockquote className="max-h-72 overflow-auto whitespace-pre-line rounded-lg border-l-2 border-interactive/60 bg-muted/30 py-2.5 pl-3 pr-2 text-[13.5px] leading-relaxed text-foreground/90">
          {passage.isLoading && <Loader2 className="mr-1 inline h-3 w-3 animate-spin" aria-label="Loading passage" />}
          {range ? (
            <>
              <span className="text-muted-foreground">{text.slice(0, range[0])}</span>
              <mark ref={markRef} className="rounded bg-interactive/15 px-0.5 text-foreground">{text.slice(range[0], range[1])}</mark>
              <span className="text-muted-foreground">{text.slice(range[1])}</span>
            </>
          ) : (
            sentence
          )}
        </blockquote>
        <dl className="grid grid-cols-[8.5rem_1fr] gap-x-3 gap-y-1.5 text-xs">
          <dt className="text-muted-foreground">Date as written</dt>
          <dd>{event.temporal_expression ? `“${event.temporal_expression}”` : <span className="text-muted-foreground">No date in the sentence</span>}</dd>
          <dt className="text-muted-foreground">Action word</dt>
          <dd>{event.trigger ? `“${event.trigger}”` : <span className="text-muted-foreground">None (a dated sentence)</span>}</dd>
          {event.cue && (
            <>
              <dt className="text-muted-foreground">Ordering words</dt>
              <dd>
                “{event.cue.text}”
                {event.cue.antecedent && (
                  <> — {RELATION_WORDS[event.cue.relation] ?? event.cue.relation}{' '}
                    <EventLink onClick={() => onSelect(event.cue!.antecedent!)}>{name(event.cue.antecedent)}</EventLink>
                  </>
                )}
              </dd>
            </>
          )}
          {stated.map((r, k) => {
            const { relation, other } = relationFrom(event.event_id, r)
            return (
              <FragmentRow key={`s${k}`} label="Order stated">
                {RELATION_WORDS[relation] ?? relation} <EventLink onClick={() => onSelect(other)}>{name(other)}</EventLink>
                {r.cue && <span className="text-muted-foreground"> (“{r.cue}”)</span>}
              </FragmentRow>
            )
          })}
        </dl>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
          {idx !== null && (
            <Link to={`/cases/${encodeURIComponent(caseId)}/source?passage=${idx}&name=${encodeURIComponent(caseName)}`} className="inline-flex items-center gap-1 font-medium text-interactive-ink hover:underline">
              <FileText className="h-3.5 w-3.5" aria-hidden="true" /> Open in the judgment
            </Link>
          )}
          <span className="text-muted-foreground">
            {idx !== null ? `Passage ${idx}` : 'Passage unknown'}
            {event.source_passage.page_number ? `, page ${event.source_passage.page_number}` : ''}
          </span>
          {event.also_stated_in && event.also_stated_in.length > 0 && (
            <span className="text-muted-foreground">Also stated in {event.also_stated_in.length} other passage{event.also_stated_in.length === 1 ? '' : 's'}</span>
          )}
        </div>
      </section>

      <section aria-labelledby="inferred-h" className="space-y-2.5 rounded-lg border border-dashed border-border p-3">
        <h3 id="inferred-h" className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" /> Inferred by ChronoLegal
        </h3>
        <dl className="grid grid-cols-[8.5rem_1fr] gap-x-3 gap-y-1.5 text-xs">
          <dt className="text-muted-foreground">Event type</dt>
          <dd>{event.event_label}</dd>
          <dt className="text-muted-foreground">Normalised date</dt>
          <dd>
            {event.event_date ? <><span className="font-mono">{event.event_date}</span> ({PRECISION_LABEL[event.date_precision]})</> : 'None — no date is stated for this event'}
          </dd>
          {computed.map((r, k) => {
            const { relation, other } = relationFrom(event.event_id, r)
            return (
              <FragmentRow key={`c${k}`} label="Order from dates">
                {RELATION_WORDS[relation] ?? relation} <EventLink onClick={() => onSelect(other)}>{name(other)}</EventLink>
              </FragmentRow>
            )
          })}
          <dt className="text-muted-foreground">Rule score</dt>
          <dd>{event.confidence.toFixed(2)} <span className="text-muted-foreground">— how many extraction rules agreed; not a probability</span></dd>
          <dt className="text-muted-foreground">Narrated as</dt>
          <dd>{event.narrative_scope === 'cited_case' ? 'Facts of a cited precedent' : 'Facts of this case'}</dd>
          {entities.length > 0 && (
            <>
              <dt className="text-muted-foreground">Mentioned</dt>
              <dd className="space-y-1">
                {entities.map(([k, names]) => (
                  <p key={k}><span className="text-muted-foreground">{ENTITY_LABEL[k] ?? k}:</span> {names.join(', ')}</p>
                ))}
              </dd>
            </>
          )}
        </dl>
        <p className="text-[11px] text-muted-foreground">
          Found by rules{event.extraction_method && event.extraction_method !== 'rule' ? ` (${event.extraction_method})` : ''}, not a language model. <span className="font-mono">{event.event_id}</span>
        </p>
      </section>
      <p className="flex items-center gap-1 text-[11px] text-muted-foreground">
        <Info className="h-3 w-3" aria-hidden="true" /> Research aid only — always verify with official sources.
      </p>
    </div>
  )
}

function FragmentRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </>
  )
}

function EventLink({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} className="font-medium text-interactive-ink hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded">
      {children}
    </button>
  )
}

function NavBtn({ label, disabled, onClick, children }: { label: string; disabled: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} disabled={disabled} onClick={onClick}
      className="flex h-8 w-8 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
      {children}
    </button>
  )
}
