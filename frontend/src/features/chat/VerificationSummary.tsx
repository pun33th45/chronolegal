import { useContext, useState } from 'react'
import { ChevronDown, ShieldCheck } from 'lucide-react'
import type { ClaimVerification, VerificationRecord, VerificationStatus } from '@/types'
import { cn } from '@/utils/cn'
import ReactMarkdown from 'react-markdown'
import { SAFE_MARKDOWN } from '@/lib/markdown'
import { normalizeCitationMarkers } from '@/lib/citations'
import { STATUS_ORDER } from './answerModel'
import { AnswerContext } from './AnswerContext'
import { CitationChip } from './AnswerBody'
import { VERIFY } from './verificationStyle'

/**
 * The verification report behind one answer: "9 of 11 claims supported ·
 * 2 partially supported · 0 unsupported", a segmented bar (clicking a
 * segment filters the answer's inline claim marks to that status) and the
 * claim-by-claim evidence. Shown only after "Show verification" (it is
 * collapsed by default; see VerificationToggle in AssistantMessage).
 */
export function VerificationSummary({
  record,
  filter,
  onFilter,
  hasMarkers,
}: {
  record: VerificationRecord
  filter: VerificationStatus | null
  onFilter: (f: VerificationStatus | null) => void
  hasMarkers: boolean
}) {
  const s = record.summary
  const total = s.total_claims
  const counts: Record<VerificationStatus, number> = {
    SUPPORTED: s.supported,
    PARTIALLY_SUPPORTED: s.partially_supported,
    UNSUPPORTED: s.unsupported,
  }
  return (
    <section aria-label="Claim verification" className="rounded-xl border border-border bg-card px-3.5 py-3" data-testid="verification-summary">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <ShieldCheck className="h-4 w-4 text-interactive-ink" aria-hidden="true" />
        <p className="text-sm text-foreground">
          <strong className="font-semibold">{s.supported} of {total}</strong> claims supported
          <span className="text-muted-foreground"> · {s.partially_supported} partially · {s.unsupported} unsupported</span>
        </p>
        <p className="w-full text-[11px] text-muted-foreground sm:ml-auto sm:w-auto">{total} claim{total === 1 ? '' : 's'} checked</p>
      </div>

      {total > 0 && (
        <div className="mt-2.5 flex h-2 w-full overflow-hidden rounded-full bg-muted" role="group" aria-label="Filter claims by status">
          {STATUS_ORDER.map((st) =>
            counts[st] > 0 ? (
              <button
                key={st}
                type="button"
                aria-pressed={filter === st}
                aria-label={`${counts[st]} ${VERIFY[st].short} — ${filter === st ? 'show all claims' : 'highlight only these'}`}
                title={`${counts[st]} ${VERIFY[st].short}`}
                disabled={!hasMarkers}
                onClick={() => onFilter(filter === st ? null : st)}
                style={{ width: `${(counts[st] / total) * 100}%` }}
                className={cn(
                  'h-full transition-opacity duration-150 first:rounded-l-full last:rounded-r-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring',
                  VERIFY[st].bar,
                  filter && filter !== st && 'opacity-25',
                  hasMarkers && 'cursor-pointer hover:opacity-80',
                )}
              />
            ) : null,
          )}
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {STATUS_ORDER.map((st) => {
          const V = VERIFY[st]
          return (
            <button
              key={st}
              type="button"
              disabled={!hasMarkers || counts[st] === 0}
              aria-pressed={filter === st}
              onClick={() => onFilter(filter === st ? null : st)}
              className={cn(
                'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset transition-colors',
                V.text, V.bg, V.ring,
                counts[st] === 0 && 'opacity-50',
                filter === st && 'ring-2',
                'disabled:cursor-default focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
              )}
            >
              <V.icon className="h-3 w-3" aria-hidden="true" /> {counts[st]} {V.short}
            </button>
          )
        })}
        {filter && (
          <button type="button" onClick={() => onFilter(null)} className="text-[11px] text-muted-foreground underline-offset-2 hover:underline">
            Clear filter
          </button>
        )}
      </div>
      {!hasMarkers && total > 0 && (
        <p className="mt-2 text-[11px] text-muted-foreground">
          Claims could not be located in the answer text, so they are listed below instead of marked inline.
        </p>
      )}
      <ClaimDetails record={record} />
    </section>
  )
}

/** Full list (claim, status, why, evidence) — the audit trail behind the marks. Open by default. */
function ClaimDetails({ record }: { record: VerificationRecord }) {
  const [open, setOpen] = useState(true)
  const [draft, setDraft] = useState(false)
  const s = record.summary
  return (
    <div className="mt-2 border-t border-border pt-2">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 text-[11px] font-medium text-muted-foreground hover:text-foreground"
      >
        <ChevronDown className={cn('h-3 w-3 transition-transform duration-150', open && 'rotate-180')} aria-hidden="true" />
        Claim-by-claim details
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          <ol className="space-y-1.5">
            {record.claims.map((c, i) => (
              <ClaimLine key={c.claim_id} claim={c} n={i + 1} />
            ))}
          </ol>
          {record.skipped_statements.length > 0 && (
            <p className="text-[11px] text-muted-foreground">
              Not scored ({record.skipped_statements.length}): statements about what the sources do not say.
            </p>
          )}
          {record.corrected && (
            <div>
              <button type="button" onClick={() => setDraft((d) => !d)} aria-expanded={draft} className="text-[11px] font-medium text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
                {draft ? 'Hide' : 'Show'} original draft
              </button>
              {draft && (
                <div className="mt-1.5 rounded-md border border-dashed border-border bg-muted/30 p-2 text-xs opacity-90">
                  <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Draft before verification</p>
                  <div className="legal-prose">
                    <ReactMarkdown {...SAFE_MARKDOWN}>{normalizeCitationMarkers(record.original_answer)}</ReactMarkdown>
                  </div>
                </div>
              )}
            </div>
          )}
          <p className="text-[11px] text-muted-foreground">
            Method: {s.method === 'nli' ? `NLI entailment (${s.model}) + key-fact check` : 'lexical + key-fact check (NLI model unavailable)'}
            {s.citation_correctness !== null && ` · citations pointing at supporting passages: ${Math.round(s.citation_correctness * 100)}%`}
            {s.claims_truncated > 0 && ` · ${s.claims_truncated} further claim(s) not checked`}
            {' · '}scores indicate evidence strength, not calibrated probabilities.
          </p>
        </div>
      )}
    </div>
  )
}

/** A source number: an interactive chip inside an answer, plain "[n]" elsewhere. */
function SourceRef({ n, claimIndex }: { n: number; claimIndex: number }) {
  const ctx = useContext(AnswerContext)
  return ctx ? <CitationChip n={n} claimIndex={claimIndex} /> : <span className="font-mono">[{n}]</span>
}

const EXCERPT = 220

function ClaimLine({ claim, n }: { claim: ClaimVerification; n: number }) {
  const V = VERIFY[claim.verification_status]
  const evidence = claim.supporting_passage || claim.closest_passage
  const best = claim.document_reference?.doc_number
  return (
    <li className="flex gap-2 text-xs" data-status={claim.verification_status}>
      <V.icon className={cn('mt-0.5 h-3.5 w-3.5 flex-shrink-0', V.text)} aria-hidden="true" />
      <div className="min-w-0">
        <p className="text-foreground"><span className="font-mono text-[10px] text-muted-foreground">C{n}</span> {claim.claim}</p>
        {evidence && (
          <p className="mt-0.5 border-l-2 border-border pl-2 text-[11px] italic text-muted-foreground" data-testid="claim-evidence">
            {claim.supporting_passage ? 'Evidence' : 'Closest passage'}
            {best !== undefined && <> from <SourceRef n={best} claimIndex={n - 1} /></>}: “{evidence.length > EXCERPT ? `${evidence.slice(0, EXCERPT).trimEnd()}…` : evidence}”
          </p>
        )}
        <p className="text-[11px] text-muted-foreground">
          <span className={cn('font-medium', V.text)}>{V.label}</span>
          {claim.cited_documents.length > 0
            ? <> · cites {claim.cited_documents.map((d) => <SourceRef key={d} n={d} claimIndex={n - 1} />)}</>
            : ' · no citation'}
          {claim.citation_correct === false && ' · the cited source does not support it'}
          {claim.contradicted && ' · contradicted by a passage'}
          {claim.derivation && ` · computed duration ${claim.derivation.status === 'SUPPORTED' ? 'matches' : 'does not match'} the evidence dates`}
          {claim.missing_facts.length > 0 && !claim.derivation && ` · not found in evidence: ${claim.missing_facts.join(', ')}`}
        </p>
        {claim.speaker?.issue && (
          <p className="text-[11px] text-verify-partial" data-testid="claim-speaker-issue">{claim.speaker.issue}</p>
        )}
      </div>
    </li>
  )
}
