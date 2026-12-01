import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, GitBranch, Loader2, RefreshCw, Search, X } from 'lucide-react'
import { casesApi, temporalApi } from '@/services/api'
import type { LegalEvent, TemporalGraph as TemporalGraphDoc } from '@/types'
import { Badge } from '@/components/ui/Badge'
import { ErrorState } from '@/components/ui/ErrorState'
import { cn } from '@/utils/cn'
import { TemporalGraph } from './TemporalGraph'
import { TemporalAnswerView, TEMPORAL_EXAMPLES } from './TemporalAnswerView'
import { formatEventDate, sortKey } from './layout'

function errorMessage(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  return typeof detail === 'string' && detail.trim() ? detail : fallback
}

/** Case Viewer "Events" tab: Module A (event extraction + temporal knowledge
 * graph) and Module B (temporal question answering) for one judgment. */
export function EventsPanel({ caseId, caseName }: { caseId: string; caseName: string }) {
  const qc = useQueryClient()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [includeCited, setIncludeCited] = useState(false)
  const [typeFilter, setTypeFilter] = useState<string>('all')

  const { data: graph, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['temporal-graph', caseId],
    queryFn: () => temporalApi.graph(caseId),
    retry: false,
  })
  const rebuild = useMutation({
    mutationFn: () => temporalApi.extract(caseId),
    onSuccess: (doc) => qc.setQueryData(['temporal-graph', caseId], doc),
  })

  const visible = useMemo(() => {
    if (!graph) return []
    return graph.events.filter(
      (e) => (includeCited || e.narrative_scope === 'this_case') && (typeFilter === 'all' || e.event_type === typeFilter),
    )
  }, [graph, includeCited, typeFilter])
  const visibleIds = useMemo(() => new Set(visible.map((e) => e.event_id)), [visible])
  const relations = useMemo(
    () => (graph?.relations ?? []).filter((r) => visibleIds.has(r.source) && visibleIds.has(r.target)),
    [graph, visibleIds],
  )
  const conflictIds = useMemo(() => new Set((graph?.contradictions ?? []).flatMap((c) => c.events)), [graph])
  const selected = graph?.events.find((e) => e.event_id === selectedId) ?? null

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 text-muted-foreground text-sm rounded-xl border border-border bg-card p-6">
        <Loader2 className="w-4 h-4 animate-spin" /> Extracting legal events…
      </div>
    )
  }
  if (isError || !graph) {
    return <ErrorState variant="banner" description={errorMessage(error, 'Events could not be extracted.')} onRetry={() => refetch()} />
  }

  const types = Array.from(new Set(graph.events.map((e) => e.event_type))).sort()

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-border bg-card p-5 space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <GitBranch className="w-4 h-4 text-primary" />
          <h3 className="font-serif font-semibold">Temporal knowledge graph</h3>
          <span className="text-xs text-muted-foreground">
            {graph.stats.events} events · {graph.stats.dated_events} dated ({graph.stats.day_precision_events} to the day) ·{' '}
            {Object.entries(graph.stats.relations).map(([k, v]) => `${v} ${k}`).join(', ') || 'no relations'}
            {graph.stats.cited_case_events > 0 && ` · ${graph.stats.cited_case_events} from cited precedents`}
          </span>
          <button
            onClick={() => rebuild.mutate()}
            disabled={rebuild.isPending}
            className="ml-auto inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground disabled:opacity-50"
            title="Re-run event extraction on this judgment's indexed passages"
          >
            <RefreshCw className={cn('w-3.5 h-3.5', rebuild.isPending && 'animate-spin')} /> Re-extract
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="rounded-md border border-border bg-background px-2 py-1"
            aria-label="Filter by event type"
          >
            <option value="all">All event types</option>
            {types.map((t) => (
              <option key={t} value={t}>
                {graph.events.find((e) => e.event_type === t)?.event_label ?? t}
              </option>
            ))}
          </select>
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={includeCited} onChange={(e) => setIncludeCited(e.target.checked)} />
            Show events narrated from cited precedents
          </label>
          <span className="text-muted-foreground">
            Extraction: rule-based ({graph.extractor_version}); every event is linked to the sentence it was read from.
          </span>
        </div>

        <TemporalGraph
          events={visible}
          relations={relations}
          selectedId={selectedId}
          conflictIds={conflictIds}
          onSelect={setSelectedId}
        />

        {selected && <EventInspector event={selected} graph={graph} caseId={caseId} caseName={caseName} onClose={() => setSelectedId(null)} onSelect={setSelectedId} />}
      </section>

      {graph.contradictions.length > 0 && <Contradictions graph={graph} onSelect={setSelectedId} />}

      <TemporalQA caseId={caseId} />

      <EventTable events={visible} selectedId={selectedId} onSelect={setSelectedId} />
    </div>
  )
}

function EventInspector({
  event,
  graph,
  caseId,
  caseName,
  onClose,
  onSelect,
}: {
  event: LegalEvent
  graph: TemporalGraphDoc
  caseId: string
  caseName: string
  onClose: () => void
  onSelect: (id: string) => void
}) {
  const idx = event.source_passage.chunk_index
  const { data: passage, isFetching } = useQuery({
    queryKey: ['passage', caseId, idx],
    queryFn: () => casesApi.getPassage(caseId, idx!),
    enabled: idx !== null && idx !== undefined,
  })
  const related = graph.relations.filter((r) => r.source === event.event_id || r.target === event.event_id)
  const entities = Object.entries(event.entities ?? {}).filter(([, v]) => v.length)
  const sentence = event.source_passage.sentence
  const text = (passage?.content ?? '').split(/\s+/).join(' ').trim()
  const at = sentence ? text.indexOf(sentence.slice(0, 60)) : -1

  return (
    <div className="rounded-lg border border-primary/30 bg-primary/5 p-4 space-y-3 text-sm" data-testid="event-inspector">
      <div className="flex items-start gap-2">
        <div className="flex-1">
          <p className="text-xs text-muted-foreground">
            {event.event_id} · {event.event_type}
            {event.narrative_scope === 'cited_case' && ' · narrated from a cited precedent'}
          </p>
          <p className="font-serif font-semibold">{event.event_label}</p>
          <p className="text-primary font-medium">{formatEventDate(event)}</p>
        </div>
        <button onClick={onClose} aria-label="Close event details" className="text-muted-foreground hover:text-foreground">
          <X className="w-4 h-4" />
        </button>
      </div>
      <dl className="grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-1 text-xs">
        <dt className="text-muted-foreground">Temporal expression</dt>
        <dd>{event.temporal_expression ? `“${event.temporal_expression}”` : '—'}</dd>
        <dt className="text-muted-foreground">Trigger</dt>
        <dd>{event.trigger ?? '— (dated sentence without an action word)'}</dd>
        <dt className="text-muted-foreground">Extraction confidence</dt>
        <dd title={JSON.stringify(event.confidence_basis)}>
          {event.confidence.toFixed(2)} <span className="text-muted-foreground">(rule feature score, not a probability)</span>
        </dd>
        {event.cue && (
          <>
            <dt className="text-muted-foreground">Ordering cue</dt>
            <dd>
              “{event.cue.text}” → {event.cue.relation} {event.cue.antecedent && (
                <button className="text-primary hover:underline" onClick={() => onSelect(event.cue!.antecedent!)}>
                  {event.cue.antecedent}
                </button>
              )}
            </dd>
          </>
        )}
      </dl>
      {entities.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {entities.flatMap(([kind, names]) =>
            names.map((n) => (
              <Badge key={kind + n} variant="secondary" title={kind}>
                {n}
              </Badge>
            )),
          )}
        </div>
      )}
      <div>
        <p className="text-xs font-semibold text-muted-foreground mb-1">
          Supporting passage {idx !== null && `(passage #${idx}${event.source_passage.page_number ? `, page ${event.source_passage.page_number}` : ''})`}
        </p>
        <blockquote className="border-l-2 border-primary pl-3 text-xs leading-relaxed whitespace-pre-wrap">
          {isFetching && <Loader2 className="w-3 h-3 animate-spin inline mr-1" />}
          {text && at >= 0 ? (
            <>
              {text.slice(0, at)}
              <mark className="bg-yellow-200/60 dark:bg-yellow-500/30">{text.slice(at, at + sentence.length)}</mark>
              {text.slice(at + sentence.length)}
            </>
          ) : (
            sentence
          )}
        </blockquote>
        {idx !== null && (
          <Link
            to={`/cases/${caseId}/source?passage=${idx}&name=${encodeURIComponent(caseName)}`}
            className="text-xs text-primary hover:underline"
          >
            Open in the judgment
          </Link>
        )}
        {event.also_stated_in && event.also_stated_in.length > 0 && (
          <p className="text-[11px] text-muted-foreground">Also stated in: {event.also_stated_in.join(', ')}</p>
        )}
      </div>
      {related.length > 0 && (
        <div>
          <p className="text-xs font-semibold text-muted-foreground mb-1">Temporal relations</p>
          <ul className="space-y-1 text-xs">
            {related.map((r, i) => (
              <li key={i}>
                <button className="text-primary hover:underline" onClick={() => onSelect(r.source)}>{r.source}</button>{' '}
                <strong>{r.relation}</strong>{' '}
                <button className="text-primary hover:underline" onClick={() => onSelect(r.target)}>{r.target}</button>{' '}
                <span className="text-muted-foreground">
                  — {r.basis === 'textual_cue' ? `stated in the judgment (“${r.cue}”)` : `from the dates (${r.evidence})`}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function Contradictions({ graph, onSelect }: { graph: TemporalGraphDoc; onSelect: (id: string) => void }) {
  return (
    <section className="rounded-xl border border-red-500/30 bg-red-500/5 p-5 space-y-2">
      <h3 className="font-semibold text-sm flex items-center gap-2">
        <AlertTriangle className="w-4 h-4 text-red-500" /> Temporal inconsistencies in the source ({graph.contradictions.length})
      </h3>
      <p className="text-xs text-muted-foreground">Reported as found; ChronoLegal does not pick one side.</p>
      <ul className="space-y-2 text-xs">
        {graph.contradictions.map((c, i) => (
          <li key={i}>
            <Badge variant={c.severity === 'conflict' ? 'danger' : 'warning'}>{c.type.replace('_', ' ')}</Badge>{' '}
            {c.detail}{' '}
            {c.events.map((id) => (
              <button key={id} className="text-primary hover:underline mr-1" onClick={() => onSelect(id)}>
                {id}
              </button>
            ))}
          </li>
        ))}
      </ul>
    </section>
  )
}

function TemporalQA({ caseId }: { caseId: string }) {
  const [question, setQuestion] = useState('')
  const ask = useMutation({ mutationFn: (q: string) => temporalApi.query(caseId, q) })
  function submit(q: string) {
    if (q.trim().length < 3) return
    setQuestion(q)
    ask.mutate(q.trim())
  }
  return (
    <section className="rounded-xl border border-border bg-card p-5 space-y-3">
      <h3 className="font-serif font-semibold">Ask a temporal question</h3>
      <p className="text-xs text-muted-foreground">
        Answered directly from the event graph (no language model): order, intervals and durations come from the stated dates
        and the judgment’s own ordering words. Ask in Research Chat for a written answer that uses the same reasoning.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit(question)
        }}
        className="flex gap-2"
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. What happened after the acquittal?"
          className="flex-1 rounded-md border border-border bg-background px-3 py-2 text-sm"
          aria-label="Temporal question"
        />
        <button type="submit" disabled={ask.isPending} className="inline-flex items-center gap-1.5 rounded-md bg-primary px-3 py-2 text-sm text-primary-foreground disabled:opacity-50">
          {ask.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />} Ask
        </button>
      </form>
      <div className="flex flex-wrap gap-1.5">
        {TEMPORAL_EXAMPLES.map((q) => (
          <button key={q} onClick={() => submit(q)} className="rounded-full border border-border px-2.5 py-1 text-[11px] text-muted-foreground hover:text-foreground">
            {q}
          </button>
        ))}
      </div>
      {ask.isError && <ErrorState variant="banner" description={errorMessage(ask.error, 'The question could not be answered.')} />}
      {ask.data && <TemporalAnswerView answer={ask.data} />}
    </section>
  )
}

function EventTable({ events, selectedId, onSelect }: { events: LegalEvent[]; selectedId: string | null; onSelect: (id: string) => void }) {
  const ordered = [...events].sort((a, b) => {
    const ka = sortKey(a)
    const kb = sortKey(b)
    if (ka && kb) return ka < kb ? -1 : ka > kb ? 1 : a.doc_position - b.doc_position
    if (ka) return -1
    if (kb) return 1
    return a.doc_position - b.doc_position
  })
  return (
    <section className="rounded-xl border border-border bg-card p-5">
      <h3 className="font-serif font-semibold mb-3">Extracted events ({events.length})</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="text-left text-muted-foreground">
            <tr>
              <th className="py-1.5 pr-3">ID</th>
              <th className="py-1.5 pr-3">Date</th>
              <th className="py-1.5 pr-3">Event</th>
              <th className="py-1.5 pr-3">Description (verbatim)</th>
              <th className="py-1.5 pr-3">Passage</th>
              <th className="py-1.5">Conf.</th>
            </tr>
          </thead>
          <tbody>
            {ordered.map((e) => (
              <tr
                key={e.event_id}
                onClick={() => onSelect(e.event_id)}
                className={cn('border-t border-border cursor-pointer hover:bg-muted/40', selectedId === e.event_id && 'bg-primary/10')}
              >
                <td className="py-1.5 pr-3 font-mono">{e.event_id}</td>
                <td className="py-1.5 pr-3 whitespace-nowrap">{formatEventDate(e)}</td>
                <td className="py-1.5 pr-3 whitespace-nowrap">{e.event_label}</td>
                <td className="py-1.5 pr-3 min-w-[260px]">{e.event_description}</td>
                <td className="py-1.5 pr-3">#{e.source_passage.chunk_index}</td>
                <td className="py-1.5">{e.confidence.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
