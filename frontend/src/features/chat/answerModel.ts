import type { ClaimVerification, Message, TemporalAnswer, VerificationRecord, VerificationStatus } from '@/types'
import { normalizeCitationMarkers } from '@/lib/citations'

/**
 * Turns a stored/streamed answer + its verification record into what the
 * answer view renders. Verification is shown as UI, never as text in the
 * answer body:
 *
 *  - When the record has the draft (`original_answer`) and claim spans, the
 *    display text is rebuilt from the draft: UNSUPPORTED claims are left out
 *    (as the backend's corrected answer does), and every kept claim is wrapped
 *    in invisible marker characters that the renderer turns into a claim span
 *    with a status icon. This also fixes answers saved before the backend's
 *    table fix, whose `content` carries inline markers that broke tables.
 *  - Otherwise (no record, or no spans) the backend's fixed verification
 *    phrases are stripped from `content`.
 *
 * Nothing is invented: every marker comes from a claim the verifier returned.
 */

// Private-use code points: never produced by the LLM, survive markdown parsing as text.
export const CLAIM_START = '\uE000'
export const CLAIM_ID_END = '\uE001'
export const CLAIM_END = '\uE002'

/** The backend's exact inline phrases (verifier.correct_answer). */
const PARTIAL_MARKER = /\s*\*\(only partly supported by the cited passages\)\*/g
const REMOVED_NOTE = /\n*\*Evidence check: \d+ statement\(s\) from the draft answer were removed because the retrieved passages do not establish them\.\*\s*$/
/** verifier._INSUFFICIENT and the RAG evidence gate's refusal both contain this. */
const INSUFFICIENT_RE = /does not contain sufficient evidence|do not establish the statements in the generated answer|no verified answer can be given/i

export type AnswerKind = 'factual' | 'temporal' | 'unanswerable'

export interface ClaimView {
  index: number // position in record.claims
  claim: ClaimVerification
}

export interface DisplayAnswer {
  /** Markdown with claim markers (when claims could be placed). */
  markdown: string
  /** Same text without markers — for Copy / Export. */
  plain: string
  /** Claims placed in the text, by marker id. */
  placed: Map<number, ClaimVerification>
  /** Claims the verifier removed from the draft. */
  removed: ClaimVerification[]
  /** True when per-claim markers are available. */
  hasClaimMarkers: boolean
}

export function stripVerificationText(text: string): string {
  return (text || '').replace(PARTIAL_MARKER, '').replace(REMOVED_NOTE, '').trimEnd()
}

export function isInsufficientEvidence(text: string, record?: VerificationRecord | null): boolean {
  if (record && record.claims.length > 0) {
    // Any established claim means there is an answer to show, even if the model also
    // appended the refusal sentence its prompt suggests.
    if (record.claims.some((c) => c.verification_status === 'SUPPORTED' || c.verification_status === 'PARTIALLY_SUPPORTED')) return false
    if (record.claims.every((c) => c.verification_status === 'UNSUPPORTED')) return true
  }
  if (!INSUFFICIENT_RE.test(text || '')) return false
  // Without claim results: the backend's refusals cite nothing, so text that cites
  // sources [n] is a partial answer, not a refusal.
  return !/\[\d+\]/.test(normalizeCitationMarkers(text))
}

export function answerKind(message: Pick<Message, 'content' | 'analysis'>): AnswerKind {
  const v = message.analysis?.verification ?? null
  if (isInsufficientEvidence(message.content, v)) return 'unanswerable'
  if (isTemporalAnswered(message.analysis?.temporal)) return 'temporal'
  return 'factual'
}

const TEMPORAL_ANSWERED = new Set(['answered', 'answered_with_conflicts', 'answered_empty', 'undetermined', 'insufficient_dates'])
export function isTemporalAnswered(t: TemporalAnswer | null | undefined): t is TemporalAnswer {
  return !!t && TEMPORAL_ANSWERED.has(t.status)
}

/** Python str offsets count code points; JS strings count UTF-16 units. */
function codePointToUtf16(text: string): (cp: number) => number {
  if (!/[\uD800-\uDFFF]/.test(text)) return (cp) => cp
  const map: number[] = []
  let u = 0
  for (const ch of text) {
    map.push(u)
    u += ch.length
  }
  map.push(u)
  return (cp) => map[Math.min(cp, map.length - 1)]
}

/** Markdown block syntax a claim span may start with; the marker must go after it. */
const BLOCK_PREFIX = /^(?:[ \t]*(?:>[ \t]*)*(?:[-*+][ \t]+|\d{1,3}[.)][ \t]+|#{1,6}[ \t]+)?)/

function claimSpan(c: ClaimVerification): [number, number] | null {
  const span = (c as ClaimVerification & { span?: [number, number] }).span
  return Array.isArray(span) && span.length === 2 && span[1] > span[0] ? span : null
}

/** A markdown table delimiter row: | --- | :--: | */
const TABLE_DELIM = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$/

/** Kind of table line at [ls, le): header and delimiter rows can hold no claim marker. */
function tableLine(text: string, ls: number, le: number): 'row' | 'header' | 'delimiter' | null {
  const line = text.slice(ls, le).replace(/\r?\n$/, '')
  if (!/^\s*\|/.test(line)) return null
  if (TABLE_DELIM.test(line)) return 'delimiter'
  const nextEnd = text.indexOf('\n', le)
  const next = le < text.length ? text.slice(le, nextEnd === -1 ? text.length : nextEnd) : ''
  return next.includes('|') && TABLE_DELIM.test(next) ? 'header' : 'row'
}

function lineBounds(text: string, at: number): [number, number] {
  const s = text.lastIndexOf('\n', at - 1) + 1
  const n = text.indexOf('\n', at)
  return [s, n === -1 ? text.length : n + 1]
}

export function buildDisplayAnswer(content: string, record?: VerificationRecord | null): DisplayAnswer {
  const empty = { placed: new Map<number, ClaimVerification>(), removed: [] as ClaimVerification[] }
  const draft = record?.original_answer
  const spans = record?.claims.map(claimSpan) ?? []
  const usable = !!draft && !!record && record.claims.length > 0 && spans.every(Boolean)
    && !isInsufficientEvidence(record.verified_answer, record)

  if (!usable) {
    const text = normalizeCitationMarkers(stripVerificationText(content))
    return { markdown: text, plain: text, ...empty, hasClaimMarkers: false }
  }

  const toU = codePointToUtf16(draft!)
  const order = record!.claims
    .map((claim, index) => {
      const [s, e] = spans[index]!
      return { claim, index, s: toU(s), e: toU(e) }
    })
    .sort((a, b) => b.s - a.s) // apply from the end so earlier offsets stay valid

  let text = draft!
  const placed = new Map<number, ClaimVerification>()
  const removed: ClaimVerification[] = []
  let lastStart = Infinity
  for (const { claim, index, s, e: spanEnd } of order) {
    let e = spanEnd
    if (e > lastStart || e > text.length) continue // overlapping/invalid span: leave unmarked
    lastStart = s
    // Answers saved before the table fix have spans over whole table lines, pipes
    // included, and their header row was a claim too. A marker on a header or
    // delimiter row, or outside a row's outer pipes, would break the table.
    const [tls, tle] = lineBounds(text, s)
    const table = tableLine(text, tls, tle)
    if (table === 'header' || table === 'delimiter') continue
    if (claim.verification_status === 'UNSUPPORTED') {
      removed.push(claim)
      const isRow = table === 'row' || (claim as ClaimVerification & { block?: string }).block === 'table_row'
      const [ls, le] = lineBounds(text, s)
      const wholeLine = isRow || text.slice(ls, s).replace(BLOCK_PREFIX, '') === '' && text.slice(e, le).trim() === ''
      text = wholeLine ? text.slice(0, ls) + text.slice(le) : text.slice(0, s) + text.slice(e)
      continue
    }
    // Start after any list/heading/quote marker at the start of the line.
    const [ls] = lineBounds(text, s)
    let start = s
    if (table === 'row') {
      // Keep the marker inside the outer pipes: | ⟨claim⟩ |
      const line = text.slice(ls, tle).replace(/\s+$/, '')
      const open = ls + line.indexOf('|') + 1
      const close = line.endsWith('|') && line.lastIndexOf('|') + ls >= open ? ls + line.lastIndexOf('|') : ls + line.length
      start = Math.max(s, open + (text.slice(open).match(/^[ \t]*/)?.[0].length ?? 0))
      e = Math.min(e, close)
      while (e > start && /[ \t]/.test(text[e - 1])) e--
    } else if (ls === s || text.slice(ls, s).trim() === '') {
      const prefix = text.slice(ls).match(BLOCK_PREFIX)?.[0] ?? ''
      start = Math.max(s, ls + prefix.length)
    }
    if (start >= e) continue
    text = text.slice(0, start) + CLAIM_START + index + CLAIM_ID_END + text.slice(start, e) + CLAIM_END + text.slice(e)
    placed.set(index, claim)
  }
  removed.reverse()
  // Same tidy-up as the backend correction: drop emptied bullets and blank runs.
  text = text
    .split('\n')
    .filter((ln) => !/^\s*(?:[-*•]|\d{1,2}[.)])\s*$/.test(ln))
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
  const markdown = normalizeCitationMarkers(text)
  const plain = markdown.replace(/\uE000\d+\uE001|\uE002/g, '')
  return { markdown, plain, placed, removed, hasClaimMarkers: placed.size > 0 }
}

// ─── Verification summary ───────────────────────────────────────────────────

export type ClaimFilter = VerificationStatus | null

export const STATUS_ORDER: VerificationStatus[] = ['SUPPORTED', 'PARTIALLY_SUPPORTED', 'UNSUPPORTED']

export function summaryText(s: VerificationRecord['summary']): string {
  const parts = [`${s.supported} of ${s.total_claims} claims supported`]
  parts.push(`${s.partially_supported} partially supported`)
  parts.push(`${s.unsupported} unsupported`)
  return parts.join(' · ')
}

/** "[2, 5]" / "[3]" in answer text -> the citation numbers. */
export function parseCitationNumbers(inner: string): number[] {
  return inner.split(/\s*,\s*/).map((n) => Number(n)).filter((n) => Number.isInteger(n) && n > 0)
}

/** Locate `needle` inside `haystack`, ignoring whitespace differences. Returns
 * [start, end] in haystack, or null. Used to highlight a supporting sentence. */
export function findLoose(haystack: string, needle: string): [number, number] | null {
  if (!haystack || !needle) return null
  const direct = haystack.indexOf(needle)
  if (direct >= 0) return [direct, direct + needle.length]
  const idx: number[] = []
  let norm = ''
  for (let i = 0; i < haystack.length; i++) {
    const ch = haystack[i]
    if (/\s/.test(ch)) {
      if (norm.endsWith(' ') || norm === '') continue
      norm += ' '
    } else norm += ch
    idx.push(i)
  }
  const n = needle.replace(/\s+/g, ' ').trim()
  const at = norm.indexOf(n)
  if (at < 0) return null
  return [idx[at], idx[at + n.length - 1] + 1]
}
