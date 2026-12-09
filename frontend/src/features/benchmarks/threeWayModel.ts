import type { BenchmarkRun, QuestionEvidence, SystemSummary } from './api'
import { formatMs, formatScore } from './math'

/**
 * Three-way retrieval comparison (BM25 vs Semantic Search vs ChronoLegal):
 * labels, per-system rows and a plain-language reading that only states what
 * the measured numbers show — including where a baseline does better.
 */

export const THREE_WAY_ORDER = ['bm25', 'dense', 'hybrid'] as const
export type ThreeWaySystem = (typeof THREE_WAY_ORDER)[number]

export const SYSTEM_INFO: Record<ThreeWaySystem, { name: string; kind: string; what: string; color: string }> = {
  bm25: {
    name: 'BM25',
    kind: 'Keyword Search',
    what: 'Ranks passages by the words they share with the question (classic search-engine scoring). Fast, but misses passages that say the same thing in other words.',
    color: '#3a5ba0',
  },
  dense: {
    name: 'Semantic Search',
    kind: 'Dense Retrieval',
    what: 'Turns the question and every passage into meaning vectors (LegalBERT) and returns the closest passages. No keyword matching and no reranking.',
    color: '#13906f',
  },
  hybrid: {
    name: 'ChronoLegal',
    kind: 'Hybrid Retrieval + Reranking',
    what: 'Combines semantic and keyword results (Reciprocal Rank Fusion), then a cross-encoder reads each question–passage pair and reorders the best candidates.',
    color: '#b8892a',
  },
}

export function isThreeWay(run?: Pick<BenchmarkRun, 'request' | 'summary'> | null): boolean {
  if (!run) return false
  const systems = run.request?.systems ?? run.summary?.systems.map((s) => s.system) ?? []
  return systems.includes('dense')
}

export interface ThreeWayRow {
  system: ThreeWaySystem
  recall10: number | null
  mrr10: number | null
  hits: number | null
  questions: number
  latencyMean: number | null
  latencyMedian: number | null
  ok: number | null
  failed: number | null
}

export function threeWayRows(systems: SystemSummary[], retrievals?: BenchmarkRun['retrievals']): ThreeWayRow[] {
  const by = new Map(systems.map((s) => [s.system, s]))
  return THREE_WAY_ORDER.filter((k) => by.has(k)).map((k) => {
    const s = by.get(k)!
    return {
      system: k, recall10: s['recall@10'], mrr10: s['mrr@10'], hits: s['questions_with_hit@10'], questions: s.questions,
      latencyMean: s.latency_ms_mean, latencyMedian: s.latency_ms_median,
      ok: retrievals?.[k]?.ok ?? null, failed: retrievals?.[k]?.failed ?? null,
    }
  })
}

type NumKey = 'recall10' | 'mrr10' | 'hits' | 'latencyMedian' | 'latencyMean'

/** Systems with the best value (ties keep all). Values are compared at the precision shown (3 decimals / whole ms). */
export function bestOf(rows: ThreeWayRow[], key: NumKey, higherIsBetter: boolean): ThreeWaySystem[] {
  const shown = (v: number) => (key.startsWith('latency') ? Math.round(v) : Math.round(v * 1000) / 1000)
  const vals = rows.filter((r) => r[key] !== null).map((r) => ({ s: r.system, v: shown(r[key] as number) }))
  if (!vals.length) return []
  const target = higherIsBetter ? Math.max(...vals.map((x) => x.v)) : Math.min(...vals.map((x) => x.v))
  return vals.filter((x) => x.v === target).map((x) => x.s)
}

const names = (xs: ThreeWaySystem[]) => {
  const n = xs.map((x) => SYSTEM_INFO[x].name)
  return n.length <= 1 ? n.join('') : `${n.slice(0, -1).join(', ')} and ${n[n.length - 1]}`
}

/** Plain sentences from the measured values only. */
export function readResults(rows: ThreeWayRow[], questions: number, quick: boolean): string[] {
  if (!rows.length) return []
  const out: string[] = []
  const metric = (label: string, key: NumKey) => {
    const best = bestOf(rows, key, true)
    const r = rows.find((x) => x.system === best[0])
    if (!r || r[key] === null) return
    out.push(best.length > 1
      ? `${label}: ${names(best)} tied for the highest score (${formatScore(r[key])}).`
      : `${label}: ${names(best)} scored highest (${formatScore(r[key])}).`)
  }
  metric('Recall@10 (share of the relevant passages found in the top 10)', 'recall10')
  metric('MRR@10 (how high the first relevant passage is ranked)', 'mrr10')
  const fastest = bestOf(rows, 'latencyMedian', false)
  const slowest = bestOf(rows, 'latencyMedian', true)
  if (fastest.length && slowest.length) {
    const f = rows.find((x) => x.system === fastest[0])!, s = rows.find((x) => x.system === slowest[0])!
    out.push(`Speed: ${names(fastest)} was fastest (median ${formatMs(f.latencyMedian)} per question); ${names(slowest)} was slowest (median ${formatMs(s.latencyMedian)}).`)
  }
  const failed = rows.filter((r) => (r.failed ?? 0) > 0)
  if (failed.length) out.push(`Failed retrievals: ${failed.map((r) => `${SYSTEM_INFO[r.system].name} ${r.failed}`).join(', ')} (counted as finding nothing).`)
  out.push(quick
    ? `This is a ${questions}-question demonstration sample. Differences on so few questions are not statistically tested and can change with other questions; the Extended benchmark runs all 30.`
    : `${questions} questions. Differences are not tested for statistical significance here.`)
  return out
}

export interface QuestionRow {
  id: string
  question: string
  relevant: number
  /** system → rank of the first relevant passage in the top 10 (null = none found), recall@10 */
  bySystem: Partial<Record<ThreeWaySystem, { rank: number | null; recall: number | null }>>
}

export function questionRows(questions: QuestionEvidence[]): QuestionRow[] {
  return questions.map((q) => {
    const bySystem: QuestionRow['bySystem'] = {}
    for (const s of q.systems) {
      if ((THREE_WAY_ORDER as readonly string[]).includes(s.system)) {
        bySystem[s.system as ThreeWaySystem] = {
          rank: s.first_relevant_rank !== null && s.first_relevant_rank <= 10 ? s.first_relevant_rank : null,
          recall: s.metrics['recall@10'] ?? null,
        }
      }
    }
    return { id: q.question_id, question: q.question, relevant: q.relevant_ids.length, bySystem }
  })
}

/** Wall-clock seconds from start to finish (or to `now` while running). */
export function runSeconds(run: Pick<BenchmarkRun, 'started_at' | 'finished_at' | 'created_at'>, now = Date.now()): number | null {
  const start = Date.parse(run.started_at ?? run.created_at ?? '')
  if (Number.isNaN(start)) return null
  const end = run.finished_at ? Date.parse(run.finished_at) : now
  return Number.isNaN(end) ? null : Math.max(0, (end - start) / 1000)
}
