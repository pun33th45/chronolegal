/**
 * Search results show the reranker's relevance_score (0–1, the score that
 * orders them) as a band, not a percentage: the cross-encoder's scores
 * cluster near 0 and 1, so "12%" would undersell a genuinely useful passage.
 *
 * Cut-offs calibrated on 20 queries (14 on-topic, 6 off-topic; 200 results):
 * no off-topic result reached High, the two off-topic look-alikes ("113th
 * Report" for a Section 113B query) fell in Medium, and on-topic results
 * split 52 High / 38 Medium / 50 Low.
 *
 * RE-CALIBRATE: that corpus held a SINGLE judgment (D.K. Basu). Once 20–30
 * judgments are indexed, re-run the same 20-query method —
 * backend/scripts/calibrate_relevance.py (with on/off-topic queries suited to
 * the new corpus) — and update these values if the bands no longer separate
 * on-topic from off-topic results.
 */
export const RELEVANCE_CUTOFFS = { high: 0.8, medium: 0.2 } as const

export type RelevanceBand = 'High' | 'Medium' | 'Low'

export function relevanceBand(score: number | null | undefined): RelevanceBand | null {
  if (score == null || Number.isNaN(score)) return null
  if (score >= RELEVANCE_CUTOFFS.high) return 'High'
  if (score >= RELEVANCE_CUTOFFS.medium) return 'Medium'
  return 'Low'
}

/** Text colour per band; each keeps AA contrast on the card background. */
export const BAND_CLASS: Record<RelevanceBand, string> = {
  High: 'text-[#1F6F43] dark:text-emerald-300',
  Medium: 'text-[#8A6A1F] dark:text-amber-300',
  Low: 'text-muted-foreground',
}
