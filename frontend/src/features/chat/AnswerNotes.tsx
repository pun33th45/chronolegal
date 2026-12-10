import { useState } from 'react'
import { ChevronDown, Info, SearchX } from 'lucide-react'
import type { Citation, ClaimVerification } from '@/types'
import { displayCaseName } from '@/lib/caseMeta'
import { cn } from '@/utils/cn'
import { useAnswer } from './AnswerContext'
import { VERIFY } from './verificationStyle'

/** "1 unsupported claim was removed" — expands to what and why. */
export function RemovedClaimsNote({ removed }: { removed: ClaimVerification[] }) {
  const [open, setOpen] = useState(false)
  if (!removed.length) return null
  const V = VERIFY.UNSUPPORTED
  return (
    <div className="rounded-lg border border-dashed border-border bg-muted/30 text-xs" data-testid="removed-claims">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-muted-foreground hover:text-foreground"
      >
        <V.icon className={cn('h-3.5 w-3.5', V.text)} aria-hidden="true" />
        {removed.length} unsupported claim{removed.length === 1 ? ' was' : 's were'} removed from this answer
        <ChevronDown className={cn('ml-auto h-3.5 w-3.5 transition-transform duration-150', open && 'rotate-180')} aria-hidden="true" />
      </button>
      {open && (
        <ul className="space-y-2 border-t border-dashed border-border px-3 py-2">
          {removed.map((c) => (
            <li key={c.claim_id}>
              <p className="text-foreground/80 line-through decoration-verify-unsupported/50">{c.claim}</p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">Why: {removalReason(c)}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function removalReason(c: ClaimVerification): string {
  if (c.derivation && c.derivation.status !== 'SUPPORTED') {
    return `the stated duration does not match the evidence dates (computed ${c.derivation.computed.days} days).`
  }
  if (c.contradicted) return 'a retrieved passage contradicts it.'
  if (c.speaker?.issue) return `${c.speaker.issue}.`
  if (c.missing_facts.length) return `not found in the retrieved passages: ${c.missing_facts.join(', ')}.`
  if (c.cited_documents.length && c.citation_correct === false) return 'the cited passage does not establish it, and no other retrieved passage does.'
  return 'no retrieved passage establishes it.'
}

/** Calm, non-error card for an answer the evidence cannot support. */
export function UnanswerableCard({
  scopeName,
  passages,
  removedCount,
  suggestions,
  onSuggest,
}: {
  scopeName: string | null
  passages: number
  removedCount: number
  suggestions: string[]
  onSuggest?: (q: string) => void
}) {
  return (
    <div className="rounded-xl border border-border bg-muted/30 p-4" data-testid="unanswerable-card">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full bg-verify-unknown/10 text-verify-unknown">
          <SearchX className="h-4 w-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 space-y-2">
          <p className="text-[15px] font-semibold text-foreground">
            Not enough evidence {scopeName ? 'in this judgment' : 'in the indexed judgments'} to answer reliably
          </p>
          <ul className="space-y-0.5 text-sm text-muted-foreground">
            <li>Searched: {scopeName ? displayCaseName(scopeName) : 'all indexed judgments'}</li>
            <li>{passages} passage{passages === 1 ? '' : 's'} retrieved{passages ? ' — none established the answer' : ''}</li>
            {removedCount > 0 && <li>{removedCount} draft statement{removedCount === 1 ? '' : 's'} could not be verified and {removedCount === 1 ? 'was' : 'were'} withheld</li>}
          </ul>
          {suggestions.length > 0 && (
            <div className="pt-1">
              <p className="mb-1.5 flex items-center gap-1 text-xs font-medium text-muted-foreground">
                <Info className="h-3 w-3" aria-hidden="true" /> Try asking it another way
              </p>
              <div className="flex flex-wrap gap-1.5">
                {suggestions.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => onSuggest?.(s)}
                    className="rounded-full border border-border bg-card px-3 py-1 text-xs text-foreground transition-colors hover:border-interactive/50 hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

/** Ranked passages the answer was generated from, with a simple relevance
 * bar and — only while the answer's verification is shown — which claims
 * rest on each. */
export function RetrievedPassages({ citations }: { citations: Citation[] }) {
  const [open, setOpen] = useState(false)
  const { record, showVerification, openEvidence, selected, messageId } = useAnswer()
  if (!citations.length) return null
  const sorted = [...citations].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0))
  // Claim ids (C1, C2…) come from the verification record: hidden with it.
  const verification = showVerification ? record : null
  const usedBy = (rank: number) =>
    verification?.claims
      .map((c, i) => ({ c, i }))
      .filter(({ c }) => c.verification_status !== 'UNSUPPORTED' && (c.supporting_documents.includes(rank) || c.document_reference?.doc_number === rank))
      .map(({ i }) => `C${i + 1}`) ?? []
  return (
    <section className="rounded-xl border border-border bg-card" aria-label="Retrieved passages">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left text-sm font-medium text-foreground"
      >
        Retrieved passages <span className="rounded-full bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">{citations.length}</span>
        <ChevronDown className={cn('ml-auto h-4 w-4 text-muted-foreground transition-transform duration-150', open && 'rotate-180')} aria-hidden="true" />
      </button>
      {open && (
        <ol className="divide-y divide-border border-t border-border">
          {sorted.map((c) => {
            const role = c.selected_for && c.selected_for !== 'your question' ? c.selected_for : null
            const score = c.relevance_score ?? c.similarity_score
            const showScore = !role && typeof score === 'number' && score > 0
            const pct = showScore ? Math.max(4, Math.min(100, Math.round(score * 100))) : 0
            const claims = usedBy(c.rank)
            const active = selected?.messageId === messageId && selected.rank === c.rank
            return (
              <li key={c.chunk_id}>
                <button
                  type="button"
                  onClick={() => openEvidence(c.rank)}
                  className={cn(
                    'flex w-full items-start gap-3 px-3.5 py-2.5 text-left transition-colors hover:bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
                    active && 'bg-accent/60',
                  )}
                >
                  <span className="mt-0.5 flex h-5 min-w-5 items-center justify-center rounded-md border border-interactive/30 bg-interactive/10 px-1 font-mono text-[11px] font-semibold text-interactive-ink">
                    {c.rank}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-foreground">{displayCaseName(c.case_name)}</span>
                    <span className="mt-0.5 block text-[11px] text-muted-foreground">
                      {passageRef(c)}
                      {claims.length > 0 ? ` · supports ${claims.join(', ')}` : verification ? ' · not used by a verified claim' : ''}
                    </span>
                  </span>
                  {role ? (
                    <span className="mt-0.5 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium capitalize text-muted-foreground">{role}</span>
                  ) : showScore ? (
                    <span className="mt-1.5 h-1.5 w-16 flex-shrink-0 overflow-hidden rounded-full bg-muted" role="img" aria-label={`Relevance ${pct}% (reranker)`} title={`Relevance ${pct}% (reranker)`}>
                      <span className="block h-full rounded-full bg-interactive/70" style={{ width: `${pct}%` }} />
                    </span>
                  ) : null}
                </button>
              </li>
            )
          })}
        </ol>
      )}
    </section>
  )
}

export function passageRef(c: Pick<Citation, 'chunk_id' | 'page_number'>): string {
  const m = c.chunk_id?.match(/__chunk_(\d+)$/)
  const parts = [m ? `Passage ${Number(m[1]) + 1}` : null, c.page_number ? `page ${c.page_number}` : null].filter(Boolean)
  return parts.join(' · ') || 'Passage'
}
