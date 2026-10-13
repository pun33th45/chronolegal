// Answer, citation and faithfulness results for a retrieval run, as the backend
// links them (GET /benchmarks/runs/{id} → answer_quality). Pure helpers only:
// a status is never upgraded, a rate with no denominator is "not measurable"
// (null) — never 0 — and the better system comes from the numbers.

export type EvalStatus = 'evaluated' | 'insufficient_data' | 'failed' | 'pending'

export interface AnswerSystemStats {
  answers: number
  correct: number
  partially_correct: number
  incorrect: number
  abstained: number
  failed: number
  required_points_covered: number
  required_points_total: number
  citations_total: number
  citations_supported: number
  citations_partially_supported: number
  citations_unsupported: number
  citations_invalid: number
  claims_total: number
  claims_supported: number
  abstained_with_sufficient_evidence: number
}

export interface AnswerQuality {
  status: EvalStatus
  label?: string | null
  reason?: string
  created_at?: string | null
  sample?: { questions: number; selection?: string; question_ids?: string[] } | null
  protocol?: Record<string, unknown> | null
  systems?: { bm25?: AnswerSystemStats; hybrid?: AnswerSystemStats } | null
  human_review?: string | null
  limitations?: string[] | null
  /** Set when the evaluation was done on another run whose dataset, corpus and
   * retrieved evidence for every evaluated question are identical to this run's. */
  applies_via?: { run: string; reason: string } | null
}

/** Below this many evaluated questions the result is shown as insufficient data. */
export const MIN_ANSWER_SAMPLE = 5

export const STATUS_TEXT: Record<EvalStatus, string> = {
  evaluated: 'Evaluated',
  insufficient_data: 'Insufficient data',
  failed: 'Failed',
  pending: 'Pending evaluation',
}

/** The status to show. Missing or unknown data is "pending" or "failed", and a
 * tiny sample is "insufficient data" even if the file says "evaluated". */
export function answerStatus(aq?: AnswerQuality | null): EvalStatus {
  if (!aq) return 'pending'
  if (aq.status === 'evaluated') {
    const n = aq.sample?.questions ?? 0
    if (!aq.systems?.bm25 || !aq.systems?.hybrid) return 'failed'
    return n >= MIN_ANSWER_SAMPLE ? 'evaluated' : 'insufficient_data'
  }
  return aq.status === 'insufficient_data' || aq.status === 'failed' ? aq.status : 'pending'
}

export const rate = (num: number, den: number): number | null => (den > 0 ? num / den : null)

export interface AnswerMeasure {
  key: 'correct' | 'coverage' | 'citations' | 'faithfulness' | 'abstained'
  label: string
  help: string
  bm25: number | null
  hybrid: number | null
  /** Shown as e.g. "5 of 12". */
  bm25Detail: string
  hybridDetail: string
  /** null when there is nothing to compare (or the measure has no "better"). */
  better: 'bm25' | 'hybrid' | 'tie' | null
}

const pick = (a: number | null, b: number | null): AnswerMeasure['better'] =>
  a === null || b === null ? null : a === b ? 'tie' : a > b ? 'bm25' : 'hybrid'

export function answerMeasures(aq?: AnswerQuality | null): AnswerMeasure[] {
  const b = aq?.systems?.bm25
  const h = aq?.systems?.hybrid
  if (!b || !h) return []
  const m = (
    key: AnswerMeasure['key'], label: string, help: string,
    f: (s: AnswerSystemStats) => [number, number], comparable = true,
  ): AnswerMeasure => {
    const [bn, bd] = f(b)
    const [hn, hd] = f(h)
    const bv = rate(bn, bd)
    const hv = rate(hn, hd)
    return { key, label, help, bm25: bv, hybrid: hv, bm25Detail: `${fmtN(bn)} of ${bd}`, hybridDetail: `${fmtN(hn)} of ${hd}`,
      better: comparable ? pick(bv, hv) : null }
  }
  return [
    m('correct', 'Answer correctness', 'Answers graded correct against the reference key (all required points, no material error)',
      (s) => [s.correct, s.answers]),
    m('coverage', 'Required points covered', 'Share of the reference key’s required points the answers covered (partial = half)',
      (s) => [s.required_points_covered, s.required_points_total]),
    m('citations', 'Citation correctness', 'Citations whose cited passage supports the claim it is attached to',
      (s) => [s.citations_supported, s.citations_total]),
    m('faithfulness', 'Evidence faithfulness', 'Material factual claims supported by the passages the answer was given',
      (s) => [s.claims_supported, s.claims_total]),
    m('abstained', 'Abstentions', 'Answers that declined to answer; every evaluated question is answerable from the corpus',
      (s) => [s.abstained, s.answers], false),
  ]
}

function fmtN(n: number) {
  return Number.isInteger(n) ? String(n) : n.toFixed(1)
}

const pctText = (v: number | null) => (v === null ? 'not measurable' : `${Math.round(v * 100)}%`)

/** Plain sentences from the measured answer results — wins and losses both. */
export function answerSentences(aq?: AnswerQuality | null): { chronolegal: string[]; bm25: string[]; notes: string[] } {
  const out = { chronolegal: [] as string[], bm25: [] as string[], notes: [] as string[] }
  const status = answerStatus(aq)
  if (status !== 'evaluated' && status !== 'insufficient_data') return out
  const n = aq?.sample?.questions ?? 0
  for (const x of answerMeasures(aq)) {
    if (x.better === 'hybrid') out.chronolegal.push(`ChronoLegal’s generated answers did better on ${x.label.toLowerCase()} (${pctText(x.hybrid)} vs ${pctText(x.bm25)}, ${n} questions).`)
    else if (x.better === 'bm25') out.bm25.push(`Answers from BM25’s evidence did better on ${x.label.toLowerCase()} (${pctText(x.bm25)} vs ${pctText(x.hybrid)}, ${n} questions).`)
  }
  const ab = aq?.systems
  if (ab?.bm25 && ab?.hybrid && (ab.bm25.abstained || ab.hybrid.abstained)) {
    out.notes.push(`Abstentions: ChronoLegal ${ab.hybrid.abstained} of ${ab.hybrid.answers}, BM25 ${ab.bm25.abstained} of ${ab.bm25.answers}` +
      ` (with enough evidence to answer: ${ab.hybrid.abstained_with_sufficient_evidence} and ${ab.bm25.abstained_with_sufficient_evidence}).`)
  }
  if (aq?.human_review && aq.human_review !== 'done') out.notes.push(`Answer grading: ${aq.label ?? 'AI-graded'}; human review ${aq.human_review}.`)
  return out
}
