import { useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowUpRight, FileText, MousePointerClick, X } from 'lucide-react'
import type { Citation, ClaimVerification, VerificationRecord } from '@/types'
import { displayCaseName } from '@/lib/caseMeta'
import { chunkIndexFromId, sourceHref } from '@/lib/citations'
import { casesApi } from '@/services/api'
import { cn } from '@/utils/cn'
import { citationByRank } from './AnswerContext'
import { findLoose } from './answerModel'
import { passageRef } from './AnswerNotes'
import { VERIFY } from './verificationStyle'
import { useVerificationVisible } from './verificationVisibility'

export interface EvidenceTarget {
  /** The answer that opened the panel (optional: its record identifies it otherwise). */
  messageId?: string
  rank: number
  claimIndex?: number
  citations: Citation[]
  record: VerificationRecord | null
}

/** Claims that rest on, or cite, source [rank]. */
function linkedClaims(record: VerificationRecord | null, rank: number) {
  return (record?.claims ?? [])
    .map((claim, index) => ({ claim, index }))
    .filter(({ claim }) =>
      claim.document_reference?.doc_number === rank || claim.cited_documents.includes(rank) || claim.supporting_documents.includes(rank),
    )
}

/** The sentence(s) to highlight: the selected claim's evidence window if it is
 * in this source, else the first linked claim's. */
function highlightFor(record: VerificationRecord | null, rank: number, claimIndex?: number): { text: string; claim: ClaimVerification; index: number } | null {
  const pick = (c: ClaimVerification, i: number) => {
    const t = c.document_reference?.doc_number === rank ? c.supporting_passage ?? c.closest_passage : null
    return t ? { text: t, claim: c, index: i } : null
  }
  if (record && claimIndex !== undefined && record.claims[claimIndex]) {
    const hit = pick(record.claims[claimIndex], claimIndex)
    if (hit) return hit
  }
  for (const { claim, index } of linkedClaims(record, rank)) {
    const hit = pick(claim, index)
    if (hit) return hit
  }
  return null
}

export function EvidencePanel({ target, onClose, className }: { target: EvidenceTarget | null; onClose: () => void; className?: string }) {
  const markRef = useRef<HTMLElement>(null)
  const citation = target ? citationByRank(target.citations, target.rank) : undefined
  // Citations carry a 500-character preview; read the full stored passage
  // (read-only) so the supporting sentence can be highlighted wherever it is.
  const chunkIndex = citation ? chunkIndexFromId(citation.chunk_id) : null
  const full = useQuery({
    queryKey: ['case-passage', citation?.case_id, chunkIndex],
    queryFn: () => casesApi.getPassage(citation!.case_id, chunkIndex!),
    enabled: !!citation?.case_id && chunkIndex !== null,
    staleTime: 10 * 60_000,
    retry: false,
  })
  const passage = (full.data?.content ?? (citation ? citation.chunk_text ?? citation.content ?? '' : '')).trim()
  // Verification details (linked claims, their status labels, the verifier's
  // supporting sentence) follow the opening answer's Show/Hide verification
  // toggle; the source itself — case, passage, links — is always shown.
  const showVerification = useVerificationVisible(target)
  const record = showVerification ? target?.record ?? null : null
  const hl = target ? highlightFor(record, target.rank, target.claimIndex) : null
  const range = hl ? findLoose(passage, hl.text) : null
  const claims = target ? linkedClaims(record, target.rank) : []

  const markAt = range?.[0]
  useEffect(() => {
    markRef.current?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
  }, [target?.rank, target?.claimIndex, markAt])

  return (
    <div className={cn('flex h-full min-h-0 flex-col', className)} data-testid="evidence-panel">
      <div className="flex items-center gap-2 border-b border-border px-4 py-3">
        <FileText className="h-4 w-4 text-interactive-ink" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-foreground">Evidence</h2>
        {citation && (
          <span className="rounded-md border border-interactive/30 bg-interactive/10 px-1.5 font-mono text-[11px] font-semibold text-interactive-ink">[{target!.rank}]</span>
        )}
        <button
          type="button"
          onClick={onClose}
          aria-label="Close evidence panel"
          className="ml-auto flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      {!citation ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 px-8 text-center">
          <MousePointerClick className="h-6 w-6 text-muted-foreground" aria-hidden="true" />
          <p className="text-sm font-medium text-foreground">No source selected</p>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Select a citation chip such as <span className="rounded border border-interactive/30 bg-interactive/10 px-1 font-mono text-interactive-ink">2</span> or a claim
            marker in an answer to read the exact passage it rests on.
          </p>
        </div>
      ) : (
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4">
          <div>
            <p className="font-serif text-base font-semibold leading-snug text-foreground">{displayCaseName(citation.case_name)}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {[citation.court, citation.date, passageRef(citation)].filter(Boolean).join(' · ')}
            </p>
            {citation.source_type === 'user_upload' && (
              <p className="mt-1.5 inline-flex rounded-full border border-border bg-muted/60 px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                Uploaded copy · not verified as an official report
              </p>
            )}
          </div>

          {claims.length > 0 && (
            <div>
              <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Claims linked to this passage</p>
              <ul className="space-y-1.5">
                {claims.map(({ claim, index }) => {
                  const V = VERIFY[claim.verification_status]
                  const sel = index === (target!.claimIndex ?? hl?.index)
                  return (
                    <li key={claim.claim_id} className={cn('flex gap-2 rounded-md px-2 py-1.5 text-xs', sel ? cn(V.bg, 'ring-1 ring-inset', V.ring) : 'bg-muted/40')}>
                      <V.icon className={cn('mt-0.5 h-3.5 w-3.5 flex-shrink-0', V.text)} aria-hidden="true" />
                      <span className="min-w-0">
                        <span className="text-foreground">{claim.claim}</span>
                        <span className={cn('ml-1 font-medium', V.text)}>— {V.label}</span>
                        {claim.cited_documents.includes(target!.rank) && claim.citation_correct === false && (
                          <span className="block text-[11px] text-muted-foreground">Cited here, but this passage does not establish it.</span>
                        )}
                        {claim.verification_status === 'UNSUPPORTED' && <span className="block text-[11px] text-muted-foreground">Removed from the answer.</span>}
                      </span>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}

          <div>
            <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              Passage{range ? ' — supporting text highlighted' : ''}
              {full.isLoading && <span className="ml-1 font-normal normal-case tracking-normal">(loading full text…)</span>}
            </p>
            <blockquote className="whitespace-pre-line rounded-lg border-l-2 border-interactive/60 bg-muted/30 py-2.5 pl-3 pr-2 text-[13.5px] leading-relaxed text-foreground/90">
              {range ? (
                <>
                  {passage.slice(0, range[0])}
                  <mark
                    ref={markRef}
                    className={cn('rounded px-0.5 text-foreground', hl ? cn(VERIFY[hl.claim.verification_status].bg, 'ring-1 ring-inset', VERIFY[hl.claim.verification_status].ring) : 'bg-interactive/15')}
                  >
                    {passage.slice(range[0], range[1])}
                  </mark>
                  {passage.slice(range[1])}
                </>
              ) : (
                passage || 'Passage text unavailable.'
              )}
            </blockquote>
            {hl && !range && (
              <p className="mt-1.5 text-[11px] text-muted-foreground">
                Supporting sentence (from the verifier): “{hl.text}”
              </p>
            )}
          </div>

          <div className="flex flex-wrap gap-2">
            {sourceHref(citation) && (
              <Link
                to={sourceHref(citation)!}
                className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                Open in judgment <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            )}
            <Link
              to={`/cases/${encodeURIComponent(citation.case_id)}`}
              className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
            >
              Case details
            </Link>
          </div>
        </div>
      )}
    </div>
  )
}
