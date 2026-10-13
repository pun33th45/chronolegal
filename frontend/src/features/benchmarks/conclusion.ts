// Plain-English conclusion for a completed run, built only from its measured
// numbers. The overall call reuses verdict() (math.ts): a system is "better"
// only if it is higher on at least one quality metric and lower on none —
// never hardcoded, and latency is reported beside it, not folded in.

import type { Comparison, QuestionEvidence, SystemSummary } from './api'
import { answerSentences, answerStatus, type AnswerQuality } from './answerQuality'
import { formatMs, pairOf, verdict, type VerdictKind } from './math'
import { outcome } from './QuestionEvidence'

/** Below this many questions every conclusion is labelled preliminary. */
export const SMALL_SAMPLE = 50

export interface PlainConclusion {
  kind: VerdictKind
  headline: string
  chronolegalBetter: string[]
  bm25Better: string[]
  tradeoffs: string[]
  untested: string[]
}

const pct = (v: number) => `${Math.round(v * 100)}%`

const PLAIN: Record<string, (c: number, b: number) => string> = {
  'Recall@10': (c, b) => `found more of the relevant passages in its top 10 (${pct(c)} vs ${pct(b)})`,
  'Recall@5': (c, b) => `found more of the relevant passages in its top 5 (${pct(c)} vs ${pct(b)})`,
  'MRR@10': (c, b) => `placed the first relevant passage higher in the list (MRR@10 ${c.toFixed(2)} vs ${b.toFixed(2)})`,
}

/** Per-question outcomes, by the same rule as the question table
 * (QuestionEvidence.outcome: Recall@10 first, then reciprocal rank). */
export function questionTally(questions: QuestionEvidence[] | undefined): { chronolegal: number; bm25: number; equal: number; missed: number; incomplete: number } | null {
  if (!questions?.length) return null
  const t = { chronolegal: 0, bm25: 0, equal: 0, missed: 0, incomplete: 0 }
  for (const q of questions) {
    const o = outcome(q)
    if (o === 'hybrid') t.chronolegal++
    else if (o === 'bm25') t.bm25++
    else if (o === 'missed') t.missed++
    else if (o === 'incomplete') t.incomplete++
    else t.equal++
  }
  return t
}

export function plainConclusion(
  summary: { systems: SystemSummary[]; comparisons: Comparison[] },
  questions?: QuestionEvidence[],
  answerQuality?: AnswerQuality | null,
): PlainConclusion | null {
  const v = verdict(summary)
  if (!v) return null
  const { baseline, candidate } = pairOf(summary.systems)
  const n = baseline?.questions ?? candidate?.questions ?? 0
  const tally = questionTally(questions)

  const chronolegalBetter = v.wins.map((c) => `ChronoLegal ${PLAIN[c.metric]?.(c.candidate_value, c.baseline_value) ?? c.metric}.`)
  const bm25Better = v.losses.map((c) => `BM25 ${PLAIN[c.metric]?.(c.baseline_value, c.candidate_value) ?? c.metric}.`)
  if (tally && tally.chronolegal > 0) chronolegalBetter.push(`Question by question, ChronoLegal did better on ${tally.chronolegal} of ${n}.`)
  if (tally && tally.bm25 > 0) bm25Better.push(`Question by question, BM25 did better on ${tally.bm25} of ${n}.`)

  const tradeoffs: string[] = []
  const b = baseline?.latency_ms_median
  const h = candidate?.latency_ms_median
  if (typeof b === 'number' && typeof h === 'number' && b > 0 && h > 0) {
    tradeoffs.push(h > b
      ? `ChronoLegal is slower: median ${formatMs(h)} per question against ${formatMs(b)} for BM25, because it runs semantic search and a reranking model.`
      : `ChronoLegal answered faster: median ${formatMs(h)} against ${formatMs(b)} for BM25.`)
  }
  if (tally && tally.equal > 0) tradeoffs.push(`On ${tally.equal} of ${n} questions the two systems did equally well.`)
  if (tally && tally.missed > 0) tradeoffs.push(`On ${tally.missed} of ${n} questions neither system found any relevant passage in its top 10.`)
  if (tally && tally.incomplete > 0) tradeoffs.push(`${tally.incomplete} of ${n} questions are missing a result for one system and are not counted for either.`)

  const aq = answerSentences(answerQuality)
  chronolegalBetter.push(...aq.chronolegal)
  bm25Better.push(...aq.bm25)
  tradeoffs.push(...aq.notes)
  const aqStatus = answerStatus(answerQuality)
  const untested = [
    aqStatus === 'evaluated'
      ? `Answer and citation quality were evaluated on a ${answerQuality?.sample?.questions}-question subset only (AI-graded; see the answer-quality section).`
      : aqStatus === 'insufficient_data'
        ? 'Answer and citation quality: too few questions were evaluated to draw a conclusion.'
        : aqStatus === 'failed'
          ? 'Answer and citation quality: the evaluation for this run could not be used.'
          : 'Answer correctness and citation correctness: not evaluated for this run (it measures passage retrieval only).',
    n < SMALL_SAMPLE
      ? `Only ${n} labelled questions, so these results are preliminary and no statistical significance is claimed.`
      : 'No statistical significance test is applied to these differences.',
  ]

  const headline = {
    chronolegal: 'ChronoLegal retrieved relevant passages better than BM25 on this dataset.',
    bm25: 'BM25 retrieved relevant passages better than ChronoLegal on this dataset.',
    mixed: 'The result is mixed: each system did better on some measures.',
    tie: 'Neither system showed an advantage on this dataset.',
  }[v.kind]
  return { kind: v.kind, headline, chronolegalBetter, bm25Better, tradeoffs, untested }
}
