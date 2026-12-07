import { memo, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { displayCaseName } from '@/lib/caseMeta'
import { Tooltip } from '@/components/ui/Tooltip'
import { cn } from '@/utils/cn'
import { citationByRank, useAnswer } from './AnswerContext'
import { parseCitationNumbers } from './answerModel'
import { rehypeAnswer } from './rehypeAnswer'
import { VERIFY } from './verificationStyle'

/**
 * The answer text: GFM markdown (real tables with sticky header, zebra rows,
 * horizontal scroll), claim spans with status markers, and citation chips.
 * Images are never rendered and links open safely (see lib/markdown.tsx).
 */
export const AnswerBody = memo(function AnswerBody({ markdown }: { markdown: string }) {
  return (
    <div className="answer-prose">
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeAnswer]} disallowedElements={['img']} components={COMPONENTS}>
        {markdown}
      </ReactMarkdown>
    </div>
  )
})

type SpanProps = { children?: ReactNode } & Record<string, unknown>

const COMPONENTS: Components = {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  a: ({ node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer nofollow" />,
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  table: ({ node, ...props }) => (
    <div className="answer-table" role="region" aria-label="Table" tabIndex={0}>
      <table {...props} />
    </div>
  ),
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  span: ({ node, ...rest }) => {
    const props = rest as SpanProps
    if (props['data-claim'] !== undefined) return <ClaimText index={Number(props['data-claim'])}>{props.children}</ClaimText>
    if (props['data-claim-end'] !== undefined) return <ClaimMarker index={Number(props['data-claim-end'])} />
    if (props['data-cite'] !== undefined) {
      const inClaim = props['data-in-claim'] !== undefined ? Number(props['data-in-claim']) : undefined
      return <CitationChips numbers={parseCitationNumbers(String(props['data-cite']))} claimIndex={inClaim} />
    }
    return <span {...(rest as object)} />
  },
}

function ClaimText({ index, children }: { index: number; children?: ReactNode }) {
  const { record, showVerification, filter, hovered, setHovered } = useAnswer()
  const claim = record?.claims[index]
  if (!claim) return <>{children}</>
  const st = VERIFY[claim.verification_status]
  const dim = !!filter && filter !== claim.verification_status
  return (
    <span
      data-claim-index={index}
      data-status={claim.verification_status}
      onMouseEnter={() => setHovered(index)}
      onMouseLeave={() => setHovered(null)}
      className={cn(
        'rounded-sm transition-[background-color,opacity] duration-150',
        showVerification && 'underline underline-offset-[5px] decoration-[1.5px]',
        showVerification && st.decoration,
        showVerification && claim.verification_status === 'PARTIALLY_SUPPORTED' && 'decoration-dashed',
        hovered === index && st.bg,
        dim && 'opacity-35',
      )}
    >
      {children}
    </span>
  )
}

/** Said by a chip or marker while the answer streams (it stays focusable and in the tooltip). */
const PENDING_LABEL = 'Opens when the answer is complete'

function ClaimMarker({ index }: { index: number }) {
  const { record, showVerification, filter, openEvidence, setHovered, selected, messageId, pending } = useAnswer()
  const claim = record?.claims[index]
  if (!claim || !showVerification) return null
  const st = VERIFY[claim.verification_status]
  const doc = claim.document_reference?.doc_number ?? claim.cited_documents[0]
  const where = claim.document_reference ? ` — best evidence: source [${claim.document_reference.doc_number}]` : ''
  const isSelected = selected?.messageId === messageId && selected.claimIndex === index
  return (
    <Tooltip content={<span><strong className={st.text}>{st.label}</strong>{where}</span>}>
      <button
        type="button"
        data-claim-marker={index}
        aria-label={`Claim ${index + 1}: ${st.label}. ${pending ? PENDING_LABEL : 'Show evidence'}`}
        aria-disabled={pending || undefined}
        onClick={() => !pending && doc !== undefined && openEvidence(doc, index)}
        onMouseEnter={() => setHovered(index)}
        onMouseLeave={() => setHovered(null)}
        onFocus={() => setHovered(index)}
        onBlur={() => setHovered(null)}
        className={cn(
          'mx-0.5 inline-flex translate-y-[2px] items-center rounded-full align-baseline transition-opacity',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          st.text,
          filter && filter !== claim.verification_status && 'opacity-35',
          pending && 'cursor-wait opacity-60',
          isSelected && 'ring-2 ring-current ring-offset-1 ring-offset-background',
        )}
      >
        <st.icon className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    </Tooltip>
  )
}

function CitationChips({ numbers, claimIndex }: { numbers: number[]; claimIndex?: number }) {
  return (
    <span className="whitespace-nowrap">
      {numbers.map((n) => (
        <CitationChip key={n} n={n} claimIndex={claimIndex} />
      ))}
    </span>
  )
}

export function CitationChip({ n, claimIndex }: { n: number; claimIndex?: number }) {
  const { citations, openEvidence, selected, messageId, setHovered, pending } = useAnswer()
  const c = citationByRank(citations, n)
  if (!c) {
    return <span className="mx-0.5 font-mono text-[0.8em] text-muted-foreground" title="This number does not match a retrieved source">[{n}]</span>
  }
  const passage = (c.chunk_text ?? c.content ?? '').trim()
  const preview = passage.length > 180 ? passage.slice(0, 180).trimEnd() + '…' : passage
  const active = selected?.messageId === messageId && selected.rank === n
  return (
    <Tooltip
      side="top"
      className="max-w-xs"
      content={
        <span className="block space-y-1">
          <span className="block text-[11px] font-semibold text-foreground">{displayCaseName(c.case_name)}</span>
          <span className="block text-[11px] leading-snug text-muted-foreground line-clamp-3">{preview || 'Passage text unavailable'}</span>
          {pending && <span className="block text-[11px] font-medium text-foreground">{PENDING_LABEL}.</span>}
        </span>
      }
    >
      <button
        type="button"
        data-citation={n}
        aria-label={`Source ${n}: ${displayCaseName(c.case_name)}. ${pending ? PENDING_LABEL : 'Open in evidence panel'}`}
        aria-disabled={pending || undefined}
        onClick={() => !pending && openEvidence(n, claimIndex)}
        onMouseEnter={() => claimIndex !== undefined && setHovered(claimIndex)}
        onMouseLeave={() => claimIndex !== undefined && setHovered(null)}
        className={cn(
          'mx-0.5 inline-flex h-[1.35em] min-w-[1.6em] -translate-y-px items-center justify-center rounded-md border px-1 align-middle',
          'font-mono text-[0.72em] font-semibold tabular-nums leading-none no-underline transition-colors duration-150',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
          pending && 'cursor-wait opacity-60',
          active
            ? 'border-interactive bg-interactive text-interactive-foreground'
            : 'border-interactive/30 bg-interactive/10 text-interactive-ink hover:border-interactive/60 hover:bg-interactive/20',
        )}
      >
        {n}
      </button>
    </Tooltip>
  )
}
