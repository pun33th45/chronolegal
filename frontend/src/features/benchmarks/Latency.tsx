import type { BenchmarkRun } from './api'
import { BM25_COLOR, HYBRID_COLOR } from './Charts'
import { formatRatio, latencyRows, rerankPairs, stageRows } from './latencyStats'
import { formatMs, formatScore, pairOf } from './math'

const th = 'px-3 py-2 font-medium'
const td = 'px-3 py-2 tabular-nums'

/** As the page's plain results table shows them: recall as a percentage, MRR as a score. */
function quality_(key: 'recall@5' | 'recall@10' | 'mrr@10', v: number | null): string {
  if (v === null || v === undefined) return '—'
  return key === 'mrr@10' ? formatScore(v) : `${Math.round(v * 100)}%`
}

function signedMs(v: number): string {
  return `${v > 0 ? '+' : v < 0 ? '−' : '±'}${formatMs(Math.abs(v))}`
}

/** What each system does per question, and why one is slower — never claims
 * ChronoLegal is faster unless the run's own numbers say so. */
function Explanation({ slower }: { slower: 'BM25' | 'ChronoLegal' | 'Tie' }) {
  return (
    <p className="text-sm text-foreground">
      BM25 is the lexical baseline: it scores the question's words against a prebuilt index and does nothing else, so it
      is the lightweight reference point. ChronoLegal adds a LegalBERT query embedding, a vector search and a cross-encoder that
      re-reads each candidate passage beside the question; those extra steps are what improve relevance, and they cost time.
      {slower === 'ChronoLegal' && ' In this run ChronoLegal was the slower system.'}
      {slower === 'BM25' && ' In this run BM25 measured slower.'}
    </p>
  )
}

export function LatencyPanel({ run }: { run: BenchmarkRun }) {
  const systems = run.summary?.systems ?? []
  const rows = latencyRows(systems)
  const { baseline, candidate } = pairOf(systems)
  if (!rows.length || !baseline || !candidate) return null
  const median = rows.find((r) => r.label === 'Median')
  const { rows: stages, total } = stageRows(run.latency_breakdown, candidate.system)
  const pairs = rerankPairs(run.latency_breakdown, candidate.system)
  const m = run.config?.measurement
  const trials = m?.trials ?? run.request?.trials ?? null
  const quality = (['recall@5', 'recall@10', 'mrr@10'] as const)
  const qualityLabel = { 'recall@5': 'Recall@5', 'recall@10': 'Recall@10', 'mrr@10': 'MRR@10' }

  return (
    <div className="space-y-5">
      {median && (
        <p className="text-base text-foreground">
          {median.faster === 'BM25' ? (
            <>ChronoLegal took <span className="font-semibold tabular-nums">{signedMs(median.differenceMs)}</span> more per
              question than BM25 at the median ({formatMs(median.chronolegal)} vs {formatMs(median.bm25)},{' '}
              <span className="font-semibold">{formatRatio(median.ratio)}</span>).</>
          ) : median.faster === 'ChronoLegal' ? (
            <>ChronoLegal was <span className="font-semibold">{formatRatio(median.ratio)}</span> than BM25 at the median
              ({formatMs(median.chronolegal)} vs {formatMs(median.bm25)}).</>
          ) : <>Both systems had the same median latency ({formatMs(median.bm25)}).</>}
        </p>
      )}
      <Explanation slower={median?.faster === 'BM25' ? 'ChronoLegal' : median?.faster === 'ChronoLegal' ? 'BM25' : 'Tie'} />

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="overflow-x-auto rounded-xl border border-border">
          <table className="w-full min-w-[480px] text-left text-sm">
            <caption className="px-3 pt-2 text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Retrieval latency per question — lower is better
            </caption>
            <thead className="bg-muted/40 text-xs text-muted-foreground">
              <tr><th className={th}>Statistic</th><th className={th}>BM25</th><th className={th}>ChronoLegal</th>
                <th className={th}>Difference</th><th className={th}>ChronoLegal vs BM25</th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.label} className="border-t border-border">
                  <th scope="row" className="px-3 py-2 font-medium text-foreground">{r.label}</th>
                  <td className={td}>{formatMs(r.bm25)}</td>
                  <td className={td}>{formatMs(r.chronolegal)}</td>
                  <td className={`${td} font-medium`}>{signedMs(r.differenceMs)}</td>
                  <td className={td}>{formatRatio(r.ratio)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="overflow-x-auto rounded-xl border border-border">
          <table className="w-full min-w-[360px] text-left text-sm">
            <caption className="px-3 pt-2 text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Retrieval quality in the same run — higher is better
            </caption>
            <thead className="bg-muted/40 text-xs text-muted-foreground">
              <tr><th className={th}>Metric</th><th className={th}>BM25</th><th className={th}>ChronoLegal</th></tr>
            </thead>
            <tbody>
              {quality.map((k) => (
                <tr key={k} className="border-t border-border">
                  <th scope="row" className="px-3 py-2 font-medium text-foreground">{qualityLabel[k]}</th>
                  <td className={td}>{quality_(k, baseline[k])}</td>
                  <td className={td}>{quality_(k, candidate[k])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {stages.length > 0 && total && (
        <div>
          <h3 className="mb-1 text-sm font-semibold text-foreground">Where ChronoLegal's time goes (median per question)</h3>
          <p className="mb-3 text-xs text-muted-foreground">
            Measured stage by stage in this run{pairs !== null && <> · {pairs} passages reranked per question on average</>}.
            BM25's whole retrieval is shown for scale.
          </p>
          <ul className="space-y-2" aria-label="ChronoLegal latency by stage">
            {stages.map((s) => (
              <li key={s.key} className="grid grid-cols-[minmax(0,11rem)_1fr_auto] items-center gap-3 text-sm">
                <span className="truncate text-foreground" title={s.note}>{s.label}</span>
                <span className="h-2.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                  <span className="block h-full rounded-full"
                    style={{ width: `${Math.max(1, Math.min(100, (s.median / total.median) * 100))}%`, background: HYBRID_COLOR, opacity: s.share === null ? 0.45 : 1 }} />
                </span>
                <span className="tabular-nums text-muted-foreground">
                  {formatMs(s.median)}{s.share !== null ? ` · ${Math.round(s.share * 100)}%` : ' · in parallel'}
                </span>
              </li>
            ))}
            <li className="grid grid-cols-[minmax(0,11rem)_1fr_auto] items-center gap-3 border-t border-border pt-2 text-sm">
              <span className="font-medium text-foreground">ChronoLegal total</span>
              <span className="h-2.5 rounded-full" aria-hidden="true" style={{ background: HYBRID_COLOR }} />
              <span className="tabular-nums font-medium text-foreground">{formatMs(total.median)} · p95 {formatMs(total.p95)}</span>
            </li>
            <li className="grid grid-cols-[minmax(0,11rem)_1fr_auto] items-center gap-3 text-sm">
              <span className="text-foreground">BM25 total</span>
              <span className="h-2.5 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                <span className="block h-full rounded-full" style={{ width: `${Math.max(1, Math.min(100, (baseline.latency_ms_median ?? 0) / total.median * 100))}%`, background: BM25_COLOR }} />
              </span>
              <span className="tabular-nums text-muted-foreground">{formatMs(baseline.latency_ms_median)}</span>
            </li>
          </ul>
        </div>
      )}

      <p className="text-xs text-muted-foreground">
        Retrieval only (no answer generation), same corpus, questions and machine for both systems.{' '}
        {trials ? <>Each question was retrieved {trials} time{trials === 1 ? '' : 's'} per system; the statistics cover every one. </> : 'One measurement per question. '}
        {m ? (
          <>
            Untimed warm-up queries ran first and index builds are excluded. Query-vector cache: {m.query_embedding_cache?.startsWith('off') ? 'off' : m.query_embedding_cache ?? 'not recorded'}.
            {m.cpu && <> CPU: {m.cpu}{m.logical_cpus ? ` (${m.logical_cpus} logical cores` : ''}{m.torch_threads ? `, ${m.torch_threads} inference threads)` : m.logical_cpus ? ')' : ''}.</>}
            {m.power && <> Power: {m.power === 'ac' ? 'mains' : 'battery'}.</>}
          </>
        ) : <>This run did not record its warm-up or machine details, so its latency may include first-query start-up costs.</>}
      </p>
    </div>
  )
}
