import type { LatencyBreakdown, StageTiming, SystemSummary } from './api'
import { pairOf } from './math'

export interface LatencyRow {
  label: 'Median' | 'p95' | 'Mean'
  bm25: number
  chronolegal: number
  /** ChronoLegal − BM25, in ms (positive = ChronoLegal slower). */
  differenceMs: number
  /** ChronoLegal ÷ BM25 (> 1 = ChronoLegal slower). */
  ratio: number | null
  faster: 'BM25' | 'ChronoLegal' | 'Tie'
}

const STATS = [['Median', 'latency_ms_median'], ['p95', 'latency_ms_p95'], ['Mean', 'latency_ms_mean']] as const

/** Measured latency of both systems side by side; rows only where both values exist. */
export function latencyRows(systems: SystemSummary[]): LatencyRow[] {
  const { baseline, candidate } = pairOf(systems)
  if (!baseline || !candidate) return []
  const rows: LatencyRow[] = []
  for (const [label, key] of STATS) {
    const b = baseline[key]
    const c = candidate[key]
    if (typeof b !== 'number' || typeof c !== 'number') continue
    rows.push({
      label, bm25: b, chronolegal: c,
      differenceMs: Math.round((c - b) * 10) / 10,
      ratio: b > 0 ? c / b : null,
      faster: c < b ? 'ChronoLegal' : b < c ? 'BM25' : 'Tie',
    })
  }
  return rows
}

/** "47× slower" / "1.4× slower" / "2.0× faster" / "same" — from a measured ratio. */
export function formatRatio(ratio: number | null): string {
  if (ratio === null || !Number.isFinite(ratio)) return '—'
  if (ratio === 1) return 'same'
  const r = ratio > 1 ? ratio : 1 / ratio
  return `${r >= 10 ? r.toFixed(0) : r.toFixed(1)}× ${ratio > 1 ? 'slower' : 'faster'}`
}

export interface StageRow {
  key: string
  label: string
  median: number
  p95: number
  /** Share of the median total (0–1); null for a stage that runs alongside another. */
  share: number | null
  note?: string
}

const STAGES: [string, string, string?][] = [
  ['rewrite', 'Query rewrite (LLM)'],
  ['embed', 'Query embedding (LegalBERT)'],
  ['vector_search', 'Vector search (Chroma)'],
  ['lexical', 'BM25 candidates', 'runs at the same time as embedding + vector search'],
  ['candidates', 'Candidate generation'],
  ['fusion', 'Rank fusion (RRF)'],
  ['rerank', 'Cross-encoder reranking'],
  ['score', 'BM25 scoring'],
]

function timing(v: StageTiming | number | undefined): StageTiming | null {
  return v && typeof v === 'object' && typeof v.median === 'number' ? v : null
}

/** One system's stages in pipeline order. The "candidates" stage is shown only
 * for runs that did not record its parts (embedding / vector search). A
 * rewrite that took no time (rewrite off) is left out. */
export function stageRows(breakdown: LatencyBreakdown | null | undefined, system: string): { rows: StageRow[]; total: StageTiming | null } {
  const sys = breakdown?.[system]
  if (!sys) return { rows: [], total: null }
  const total = timing(sys.total)
  const hasParts = !!timing(sys.embed)
  const rows: StageRow[] = []
  for (const [key, label, note] of STAGES) {
    const t = timing(sys[key])
    if (!t) continue
    if (key === 'candidates' && hasParts) continue
    if (key === 'rewrite' && t.median < 0.5) continue
    const concurrent = key === 'lexical'
    rows.push({
      key, label, median: t.median, p95: t.p95, note,
      share: !concurrent && total && total.median > 0 ? t.median / total.median : null,
    })
  }
  return { rows, total }
}

/** Pairs reranked per question on average, if recorded. */
export function rerankPairs(breakdown: LatencyBreakdown | null | undefined, system = 'hybrid'): number | null {
  const v = breakdown?.[system]?.rerank_pairs_mean
  return typeof v === 'number' ? v : null
}
