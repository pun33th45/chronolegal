import { useEffect, useMemo, useState } from 'react'
import { CalendarClock, ChevronDown, HelpCircle, Scale, ShieldCheck } from 'lucide-react'
import type { Citation, Message, VerificationStatus } from '@/types'
import { cn } from '@/utils/cn'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { TEMPORAL_EXAMPLES } from '@/features/temporal/TemporalAnswerView'
import { ActionBar } from './ActionBar'
import { AnswerBody } from './AnswerBody'
import { AnswerContext, type AnswerCtx, type EvidenceSelection } from './AnswerContext'
import { RemovedClaimsNote, RetrievedPassages, UnanswerableCard } from './AnswerNotes'
import { answerKind, buildDisplayAnswer, isTemporalAnswered, type AnswerKind } from './answerModel'
import { TemporalTimeline } from './TemporalTimeline'
import { VerificationSummary } from './VerificationSummary'
import { setVerificationVisible } from './verificationVisibility'

const KIND: Record<AnswerKind, { label: string; icon: typeof Scale; className: string }> = {
  factual: { label: 'Factual', icon: Scale, className: 'text-foreground bg-foreground/[0.06] ring-foreground/15' },
  temporal: { label: 'Temporal', icon: CalendarClock, className: 'text-foreground bg-foreground/[0.06] ring-foreground/15' },
  unanswerable: { label: 'Unanswerable', icon: HelpCircle, className: 'text-verify-unknown bg-verify-unknown/10 ring-verify-unknown/25' },
}

const INTENT: Record<string, string> = {
  SEQUENCE: 'Sequence', BEFORE: 'Before', AFTER: 'After', BETWEEN: 'Between', GAP: 'Duration', ORDER: 'Order', WHEN: 'When',
}

const REPHRASE = [
  'Name the event or party in the judgment’s own words',
  'Ask about one point at a time',
]

export interface AssistantMessageProps {
  message: Message
  question?: string
  streaming?: boolean
  /** Still the temporary streamed copy: citation chips and claim markers wait for the saved message. */
  evidencePending?: boolean
  scopeName: string | null
  selected: EvidenceSelection | null
  onOpenEvidence: (sel: EvidenceSelection) => void
  onRegenerate?: () => void
  onSuggest?: (q: string) => void
  /** False for an answer not saved yet (no id to give feedback on). */
  showActions?: boolean
}

/**
 * One assistant answer: type badge, verification summary, answer body (or a
 * timeline for temporal answers), removed-claims note, retrieved passages and
 * actions. Everything rendered comes from the stored/streamed message.
 */
export function AssistantMessage({ message, question, streaming, evidencePending = false, scopeName, selected, onOpenEvidence, onRegenerate, onSuggest, showActions = true }: AssistantMessageProps) {
  const record = message.analysis?.verification ?? null
  const temporal = message.analysis?.temporal ?? null
  const citations: Citation[] = useMemo(() => message.citations ?? [], [message.citations])
  const display = useMemo(() => buildDisplayAnswer(message.content, streaming ? null : record), [message.content, record, streaming])
  const kind = streaming ? (isTemporalAnswered(temporal) ? 'temporal' : 'factual') : answerKind(message)
  const hasTimeline = kind === 'temporal' && !!temporal && temporal.events.length >= 2
  const hasTable = /^\s*\|.*\|\s*$/m.test(display.markdown)

  // Verification is collapsed by default: the answer reads clean, and
  // "Show verification" reveals the report and the inline claim marks.
  // State is per answer (ChatPage keys each answer by message id).
  const [show, setShow] = useState(false)
  const [filter, setFilter] = useState<VerificationStatus | null>(null)
  const toggleVerification = () => { setShow((v) => !v); setFilter(null) }
  const hasVerification = !!record && !streaming && record.summary.total_claims > 0
  const panelId = `verification-${message.id}`
  // Mirror this answer's toggle for the page-level evidence panel, so a
  // citation opened from this answer shows claim labels only while it is on.
  const visible = show && hasVerification
  useEffect(() => {
    setVerificationVisible(message.id, record, visible)
    return () => setVerificationVisible(message.id, record, false)
  }, [message.id, record, visible])
  const [hovered, setHovered] = useState<number | null>(null)
  // Timeline first for chronology questions (or when the model answered with a
  // table); the prose first for duration / order questions.
  const chronology = hasTable || ['SEQUENCE', 'BETWEEN'].includes(temporal?.intent.kind ?? '')
  const [view, setView] = useState<'timeline' | 'text'>(chronology ? 'timeline' : 'text')

  const ctx: AnswerCtx = useMemo(
    () => ({
      messageId: message.id,
      record: streaming ? null : record,
      citations,
      showVerification: show,
      filter,
      hovered,
      setHovered,
      openEvidence: (rank, claimIndex) => onOpenEvidence({ messageId: message.id, rank, claimIndex }),
      selected,
      pending: evidencePending,
    }),
    [message.id, record, streaming, citations, show, filter, hovered, onOpenEvidence, selected, evidencePending],
  )

  const K = KIND[kind]
  const graphHref = temporal?.case_id && temporal.events.length
    ? `/cases/${encodeURIComponent(temporal.case_id)}?tab=events&highlight=${temporal.events.map((e) => e.event_id).join(',')}`
    : null

  return (
    <AnswerContext.Provider value={ctx}>
      <article className="min-w-0 space-y-3" aria-label="Answer" data-testid="assistant-message">
        <header className="flex flex-wrap items-center gap-2 pt-1">
          <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset', K.className)}>
            <K.icon className="h-3 w-3" aria-hidden="true" /> {K.label}
          </span>
          {kind === 'temporal' && temporal?.intent.kind && (
            <span className="text-[11px] font-medium text-muted-foreground">{INTENT[temporal.intent.kind] ?? temporal.intent.kind} question</span>
          )}
          {streaming && <span className="text-[11px] text-muted-foreground" aria-live="polite">Writing answer…</span>}
        </header>

        {kind === 'unanswerable' ? (
          <UnanswerableCard
            scopeName={scopeName}
            passages={citations.length}
            removedCount={display.removed.length || record?.summary.unsupported || 0}
            suggestions={[...(scopeName ? TEMPORAL_EXAMPLES.slice(0, 2) : []), ...REPHRASE].slice(0, 4)}
            onSuggest={onSuggest}
          />
        ) : (
          <>
            {hasTimeline && !streaming && (
              <SegmentedControl
                label="Answer view"
                value={view}
                onChange={setView}
                segments={[
                  { value: 'timeline', label: 'Timeline' },
                  { value: 'text', label: hasTable ? 'Table' : 'Answer text' },
                ]}
              />
            )}

            {hasTimeline && view === 'timeline' && !streaming ? (
              <TemporalTimeline answer={temporal!} />
            ) : (
              <div className={cn(streaming && 'typing-cursor-host')}>
                <AnswerBody markdown={display.markdown} />
                {streaming && <span className="typing-cursor" aria-hidden="true" />}
              </div>
            )}

            {hasVerification ? (
              <div className="space-y-2">
                <button
                  type="button"
                  onClick={toggleVerification}
                  aria-expanded={show}
                  aria-controls={panelId}
                  data-testid="verification-toggle"
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  {show ? 'Hide verification' : 'Show verification'}
                  <ChevronDown className={cn('h-3.5 w-3.5 transition-transform duration-150', show && 'rotate-180')} aria-hidden="true" />
                </button>
                {show && (
                  <div id={panelId} className="space-y-2">
                    <VerificationSummary
                      record={record!}
                      filter={filter}
                      onFilter={setFilter}
                      hasMarkers={display.hasClaimMarkers}
                    />
                    <RemovedClaimsNote removed={display.removed} />
                  </div>
                )}
              </div>
            ) : (
              !streaming && <RemovedClaimsNote removed={display.removed} />
            )}
          </>
        )}

        {citations.length > 0 && <RetrievedPassages citations={citations} />}

        {!streaming && showActions && (
          <ActionBar
            messageId={message.id}
            question={question}
            plain={display.plain}
            citations={citations}
            latencyMs={message.latency_ms}
            graphHref={kind === 'temporal' ? graphHref : null}
            onRegenerate={onRegenerate}
          />
        )}
      </article>
    </AnswerContext.Provider>
  )
}
