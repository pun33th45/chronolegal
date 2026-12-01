import { useState } from 'react'
import { Link } from 'react-router-dom'
import ReactMarkdown from 'react-markdown'
import { AlertCircle, CheckCircle2, ChevronDown, CircleDashed, ShieldCheck, XCircle } from 'lucide-react'
import type { ClaimVerification, VerificationRecord, VerificationStatus } from '@/types'
import { SAFE_MARKDOWN } from '@/lib/markdown'
import { normalizeCitationMarkers, sourceHref } from '@/lib/citations'
import { cn } from '@/utils/cn'

export const STATUS_STYLE: Record<VerificationStatus, { label: string; className: string; icon: typeof CheckCircle2 }> = {
  SUPPORTED: { label: 'Supported', className: 'text-green-700 bg-green-500/10 ring-green-500/30 dark:text-green-400', icon: CheckCircle2 },
  PARTIALLY_SUPPORTED: { label: 'Partially supported', className: 'text-amber-700 bg-amber-500/10 ring-amber-500/30 dark:text-amber-400', icon: CircleDashed },
  UNSUPPORTED: { label: 'Unsupported', className: 'text-red-700 bg-red-500/10 ring-red-500/30 dark:text-red-400', icon: XCircle },
}

function pct(v: number | null | undefined) {
  return v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`
}

/**
 * Claim-level evidence check of an answer: each factual statement, whether
 * the retrieved passages support it (entailment checked by an NLI model plus
 * dates/numbers/names/provisions), the passage that does, and whether its
 * own citation points at a supporting passage. Unsupported statements were
 * removed from the answer shown above; the original draft stays viewable.
 */
export function VerificationPanel({ record }: { record: VerificationRecord }) {
  const [open, setOpen] = useState(false)
  const [showDraft, setShowDraft] = useState(false)
  const s = record.summary
  if (!s.total_claims) {
    return (
      <p className="text-[11px] text-muted-foreground inline-flex items-center gap-1.5">
        <ShieldCheck className="w-3 h-3" /> Evidence check: no factual claims to verify in this answer.
      </p>
    )
  }
  return (
    <div className="rounded-lg border border-border bg-card/60" data-testid="verification-panel">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex flex-wrap items-center gap-2 px-3 py-2 text-xs text-left"
        aria-expanded={open}
      >
        <ShieldCheck className="w-3.5 h-3.5 text-primary" />
        <span className="font-medium">Claim-level evidence check</span>
        <StatusPill status="SUPPORTED" n={s.supported} />
        <StatusPill status="PARTIALLY_SUPPORTED" n={s.partially_supported} />
        <StatusPill status="UNSUPPORTED" n={s.unsupported} />
        <span className="text-muted-foreground">
          support rate {pct(s.support_rate)} · citation correctness {pct(s.citation_correctness)}
        </span>
        <ChevronDown className={cn('w-3.5 h-3.5 ml-auto transition-transform', open && 'rotate-180')} />
      </button>
      {record.corrected && (
        <div className="px-3 pb-2 text-[11px] text-amber-700 dark:text-amber-400 flex items-center gap-1.5">
          <AlertCircle className="w-3 h-3" />
          {record.changes.removed > 0 && `${record.changes.removed} unsupported statement(s) removed`}
          {record.changes.removed > 0 && record.changes.marked > 0 && ' · '}
          {record.changes.marked > 0 && `${record.changes.marked} marked as partly supported`}
          <button onClick={() => setShowDraft((d) => !d)} className="ml-2 underline">
            {showDraft ? 'Hide' : 'Show'} original draft
          </button>
        </div>
      )}
      {showDraft && (
        <div className="mx-3 mb-2 rounded-md border border-dashed border-border p-2 text-xs legal-prose opacity-80">
          <ReactMarkdown {...SAFE_MARKDOWN}>{normalizeCitationMarkers(record.original_answer)}</ReactMarkdown>
        </div>
      )}
      {open && (
        <div className="border-t border-border px-3 py-2 space-y-2">
          <ul className="space-y-2">
            {record.claims.map((c) => (
              <ClaimRow key={c.claim_id} claim={c} />
            ))}
          </ul>
          {record.skipped_statements.length > 0 && (
            <p className="text-[11px] text-muted-foreground">
              Not scored ({record.skipped_statements.length}): statements about what the sources do not say.
            </p>
          )}
          <p className="text-[11px] text-muted-foreground">
            Method: {s.method === 'nli' ? `NLI entailment (${s.model}) + key-fact check` : 'lexical + key-fact check (NLI model unavailable)'}
            {' · '}scores are evidence-strength indicators, not calibrated probabilities · {s.latency_ms} ms
            {s.claims_truncated > 0 && ` · ${s.claims_truncated} further claim(s) not checked`}
          </p>
        </div>
      )}
    </div>
  )
}

function StatusPill({ status, n }: { status: VerificationStatus; n: number }) {
  const st = STATUS_STYLE[status]
  return (
    <span className={cn('inline-flex items-center gap-1 rounded-full px-2 py-0.5 ring-1 ring-inset', st.className, n === 0 && 'opacity-50')}>
      <st.icon className="w-3 h-3" /> {n} {st.label.toLowerCase()}
    </span>
  )
}

function ClaimRow({ claim }: { claim: ClaimVerification }) {
  const [expanded, setExpanded] = useState(false)
  const st = STATUS_STYLE[claim.verification_status]
  const ref = claim.document_reference
  const href = ref ? sourceHref({ case_id: ref.case_id, chunk_id: ref.chunk_id, case_name: ref.case_name }) : null
  const passage = claim.supporting_passage ?? claim.closest_passage
  return (
    <li className={cn('rounded-md p-2 ring-1 ring-inset text-xs', st.className)} data-status={claim.verification_status}>
      <div className="flex items-start gap-2">
        <st.icon className="w-3.5 h-3.5 mt-0.5 shrink-0" />
        <div className="flex-1 text-foreground">
          <p>{claim.claim}</p>
          <p className="mt-1 text-[11px] text-muted-foreground">
            <strong className={st.className.split(' ')[0]}>{st.label}</strong> · confidence {claim.confidence.toFixed(2)}
            {claim.method === 'nli' && ` · entailment ${claim.scores.entailment.toFixed(2)}`}
            {' · '}facts {pct(claim.scores.fact_coverage)}
            {claim.cited_documents.length > 0 && (
              <>
                {' · '}cites [{claim.cited_documents.join(', ')}]{' '}
                {claim.citation_correct ? (
                  <span className="text-green-700 dark:text-green-400">citation supports it</span>
                ) : (
                  <span className="text-red-700 dark:text-red-400">citation does not support it</span>
                )}
              </>
            )}
            {claim.cited_documents.length === 0 && ' · no citation'}
            {claim.contradicted && <span className="text-red-700 dark:text-red-400"> · contradicted by a passage</span>}
          </p>
          {claim.derivation && (
            <p className="text-[11px] text-muted-foreground" data-testid="derivation">
              <strong>Computed claim</strong> — recalculated from evidence dates{' '}
              {claim.derivation.endpoints.map((e) => `${e.date} [${e.doc_number}]`).join(' → ')}:{' '}
              {claim.derivation.computed.days} days
              {claim.derivation.computed.breakdown &&
                ` (${claim.derivation.computed.breakdown.years} y, ${claim.derivation.computed.breakdown.months} m, ${claim.derivation.computed.breakdown.days} d)`}
              ; stated “{claim.derivation.stated.join('”, “')}” —{' '}
              {claim.derivation.status === 'SUPPORTED' ? 'matches' : 'does not match'}
            </p>
          )}
          {claim.missing_facts.length > 0 && !claim.derivation && (
            <p className="text-[11px] text-muted-foreground">Not found in the evidence: {claim.missing_facts.join(', ')}</p>
          )}
          {passage && (
            <button onClick={() => setExpanded((e) => !e)} className="mt-1 text-[11px] underline text-muted-foreground">
              {expanded ? 'Hide' : 'Show'} {claim.supporting_passage ? 'supporting' : 'closest'} passage
              {ref && ` [${ref.doc_number}]`}
            </button>
          )}
          {expanded && passage && (
            <blockquote className="mt-1 border-l-2 border-current pl-2 text-[11px] text-foreground/80">
              “{passage}”
              {ref && (
                <span className="block mt-1 text-muted-foreground">
                  — {ref.case_name}, passage {ref.chunk_id.split('__chunk_')[1]}{' '}
                  {href && (
                    <Link to={href} className="text-primary underline">
                      open
                    </Link>
                  )}
                </span>
              )}
            </blockquote>
          )}
        </div>
      </div>
    </li>
  )
}
