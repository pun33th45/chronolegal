import type { BenchmarkRun, Comparison, SystemSummary } from './api'

/** The baseline/candidate pair of a run: bm25 vs hybrid, bm25@all vs hybrid@all, … */
export function pairOf(systems: SystemSummary[]): { baseline?: SystemSummary; candidate?: SystemSummary } {
  const by = new Map(systems.map((s) => [s.system, s]))
  for (const [b, c] of [['bm25', 'hybrid'], ['bm25@all', 'hybrid@all'], ['bm25@dense', 'hybrid@dense']]) {
    if (by.has(b) || by.has(c)) return { baseline: by.get(b), candidate: by.get(c) }
  }
  return {}
}

/** Percentage-point difference (candidate − baseline) for 0–1 metrics. */
export function differencePp(baseline: number, candidate: number): number {
  return Math.round((candidate - baseline) * 1000) / 10
}

/** Relative change in %, or null when the baseline is 0 (undefined). */
export function relativeChangePct(baseline: number, candidate: number): number | null {
  if (!(baseline > 0)) return null
  return Math.round(((candidate - baseline) / baseline) * 1000) / 10
}

export function better(baseline: number, candidate: number): 'baseline' | 'candidate' | 'tie' {
  return candidate > baseline ? 'candidate' : baseline > candidate ? 'baseline' : 'tie'
}

/** Recall@10 improvement of ChronoLegal over BM25, in percentage points
 * (ChronoLegal − BM25, rounded to 0.1 pp), from the run's own summary. Null
 * when either value is missing — never an invented number. */
export function recallAt10Improvement(
  baseline: { 'recall@10'?: number | null } | undefined,
  candidate: { 'recall@10'?: number | null } | undefined,
): { baseline: number; candidate: number; pp: number } | null {
  const b = baseline?.['recall@10']
  const c = candidate?.['recall@10']
  if (typeof b !== 'number' || typeof c !== 'number' || !Number.isFinite(b) || !Number.isFinite(c)) return null
  return { baseline: b, candidate: c, pp: differencePp(b, c) }
}

export function formatPp(pp: number): string {
  return `${pp > 0 ? '+' : pp < 0 ? '−' : '±'}${Math.abs(pp).toFixed(1)} pp`
}

export function formatPct(pct: number | null): string {
  if (pct === null) return 'n/a (baseline is 0)'
  return `${pct > 0 ? '+' : pct < 0 ? '−' : '±'}${Math.abs(pct).toFixed(1)}%`
}

export function formatScore(v: number | null | undefined): string {
  return v === null || v === undefined ? '—' : v.toFixed(3)
}

export function formatMs(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${v < 10 ? v.toFixed(1) : Math.round(v)} ms`
}

/** Human labels for systems. */
export function systemLabel(system: string): string {
  if (system.startsWith('bm25')) return 'BM25'
  if (system.startsWith('hybrid')) return 'ChronoLegal'
  if (system === 'dense') return 'Semantic Search'
  return system
}

export const EXPERIMENT_LABELS: Record<string, string> = {
  end_to_end: 'End-to-end retrieval',
  matched_all: 'Ranking only — same candidates (all passages)',
  matched_dense: 'Ranking only — same candidates (production dense pool)',
}

export function experimentLabel(run: Pick<BenchmarkRun, 'request'>): string {
  const e = run.request?.experiment
  return (e && EXPERIMENT_LABELS[e]) || 'Benchmark run'
}

/** Latest completed run, else undefined. Runs arrive newest first. */
export function latestCompleted(runs: BenchmarkRun[] | undefined): BenchmarkRun | undefined {
  return runs?.find((r) => r.state === 'completed' && r.summary && r.summary.systems.length > 0)
}

export function comparisonFor(run: BenchmarkRun, metric: Comparison['metric']): Comparison | undefined {
  return run.summary?.comparisons.find((c) => c.metric === metric)
}

export const QUALITY_METRICS = ['Recall@5', 'Recall@10', 'MRR@10'] as const

export type VerdictKind = 'chronolegal' | 'bm25' | 'mixed' | 'tie'

export interface Verdict {
  kind: VerdictKind
  headline: string
  /** Quality metrics where ChronoLegal / BM25 scored higher, or tied. */
  wins: Comparison[]
  losses: Comparison[]
  ties: Comparison[]
  /** Median latency of ChronoLegal divided by BM25's (null if either is missing or 0). */
  latencyRatio: number | null
}

/**
 * The documented rule for the overall statement, over Recall@5, Recall@10 and
 * MRR@10 exactly as measured (no significance testing, no latency):
 *   higher on at least one and lower on none  → that system did better;
 *   higher on some and lower on others        → mixed;
 *   equal on all                              → neither.
 * Latency is reported beside it, never folded into it.
 */
export const VERDICT_RULE =
  'A system is called better only if it scored higher on at least one of Recall@5, Recall@10 and MRR@10 and lower on none. ' +
  'Higher on some and lower on others is reported as mixed. Latency is shown separately and never counts towards this.'

export function verdict(summary: { systems: SystemSummary[]; comparisons: Comparison[] }): Verdict | null {
  const comps = QUALITY_METRICS.map((m) => summary.comparisons.find((c) => c.metric === m)).filter((c): c is Comparison => !!c)
  if (comps.length === 0) return null
  const wins = comps.filter((c) => c.better === c.candidate)
  const losses = comps.filter((c) => c.better === c.baseline)
  const ties = comps.filter((c) => c.better === 'tie')
  const kind: VerdictKind =
    wins.length > 0 && losses.length === 0 ? 'chronolegal'
      : losses.length > 0 && wins.length === 0 ? 'bm25'
        : wins.length === 0 && losses.length === 0 ? 'tie'
          : 'mixed'
  const headline = {
    chronolegal: 'ChronoLegal retrieved more relevant passages on this benchmark dataset.',
    bm25: 'BM25 performed better on this benchmark dataset.',
    mixed: 'ChronoLegal improved some retrieval metrics, while BM25 performed better on others.',
    tie: 'Neither system demonstrated a retrieval-quality advantage on this dataset.',
  }[kind]
  const { baseline, candidate } = pairOf(summary.systems)
  const b = baseline?.latency_ms_median
  const h = candidate?.latency_ms_median
  const latencyRatio = typeof b === 'number' && typeof h === 'number' && b > 0 && h > 0 ? h / b : null
  return { kind, headline, wins, losses, ties, latencyRatio }
}

/** "ChronoLegal was 21.8× slower (median 202.7 ms vs 9.3 ms)" — from measured medians only. */
export function latencySentence(systems: SystemSummary[]): string | null {
  const { baseline, candidate } = pairOf(systems)
  const b = baseline?.latency_ms_median
  const h = candidate?.latency_ms_median
  if (typeof b !== 'number' || typeof h !== 'number' || !(b > 0) || !(h > 0)) return null
  const vs = `(median ${formatMs(h)} vs ${formatMs(b)} per question)`
  if (h === b) return `Both systems had the same median latency ${vs}.`
  const ratio = h > b ? h / b : b / h
  const times = ratio >= 10 ? ratio.toFixed(0) : ratio.toFixed(1)
  return h > b
    ? `ChronoLegal was ${times}× slower than BM25 ${vs} — lower latency is better.`
    : `ChronoLegal was ${times}× faster than BM25 ${vs}.`
}

/** Seconds between two ISO times (or until now), or null. */
export function elapsedSeconds(from?: string | null, to?: string | null, now = Date.now()): number | null {
  if (!from) return null
  const start = Date.parse(from)
  const end = to ? Date.parse(to) : now
  if (Number.isNaN(start) || Number.isNaN(end)) return null
  return Math.max(0, Math.round((end - start) / 1000))
}

export function formatDuration(s: number | null): string {
  if (s === null) return '—'
  const m = Math.floor(s / 60)
  return m > 0 ? `${m} min ${String(s % 60).padStart(2, '0')} s` : `${s} s`
}
