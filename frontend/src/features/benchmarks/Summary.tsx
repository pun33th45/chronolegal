import { ArrowDown, ArrowUp, Equal, Scale } from 'lucide-react'
import type { BenchmarkRun, Comparison, RunSummary, SystemSummary } from './api'
import { BM25_COLOR, HYBRID_COLOR } from './Charts'
import {
  QUALITY_METRICS, VERDICT_RULE, formatMs, formatPct, formatPp, formatScore, latencySentence, pairOf,
  systemLabel, verdict,
} from './math'

export const METRIC_HELP: Record<string, string> = {
  'Recall@5': 'Of the passages labelled relevant for a question, the share that appear in the system’s top 5 results.',
  'Recall@10': 'The same, for the top 10 results.',
  'MRR@10': 'How high the first relevant passage appears: 1 if it is first, 0.5 if second … 0 if not in the top 10, averaged over questions.',
}

function Swatch({ color }: { color: string }) {
  return <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: color }} aria-hidden="true" />
}

function SystemCard({ s, title, subtitle, color }: { s: SystemSummary; title: string; subtitle: string; color: string }) {
  const rows: [string, string][] = [
    ['Questions evaluated', String(s.questions)],
    ['Recall@5', formatScore(s['recall@5'])],
    ['Recall@10', formatScore(s['recall@10'])],
    ['MRR@10', formatScore(s['mrr@10'])],
    ['Median latency', formatMs(s.latency_ms_median)],
    ['p95 latency', formatMs(s.latency_ms_p95)],
  ]
  return (
    <section aria-label={`${title} results`} className="rounded-xl border border-border bg-card p-4" style={{ borderTop: `3px solid ${color}` }}>
      <h3 className="flex items-center gap-2 text-sm font-semibold text-foreground"><Swatch color={color} />{title}</h3>
      <p className="text-xs text-muted-foreground">{subtitle} <span className="font-mono">({s.system})</span></p>
      <dl className="mt-3 divide-y divide-border">
        {rows.map(([k, v], i) => (
          <div key={k} className={`flex items-baseline justify-between gap-3 py-1.5 ${i === 4 ? 'mt-1 border-t-2' : ''}`}>
            <dt className="text-xs text-muted-foreground">{k}</dt>
            <dd className={`tabular-nums text-foreground ${i >= 1 && i <= 3 ? 'font-serif text-xl font-semibold' : 'text-sm font-medium'}`}>{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

/** BM25 and ChronoLegal side by side, values exactly as measured. */
export function SystemColumns({ summary }: { summary: Pick<RunSummary, 'systems'> }) {
  const { baseline, candidate } = pairOf(summary.systems)
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {baseline && <SystemCard s={baseline} title="BM25" subtitle="Keyword baseline" color={BM25_COLOR} />}
      {candidate && <SystemCard s={candidate} title="ChronoLegal" subtitle="Hybrid retrieval" color={HYBRID_COLOR} />}
    </div>
  )
}

function Direction({ c }: { c: Comparison }) {
  if (c.better === 'tie') {
    return <span className="inline-flex items-center gap-1 text-muted-foreground"><Equal className="h-3.5 w-3.5" aria-hidden="true" />Tie</span>
  }
  const up = c.better === c.candidate
  return (
    <span className="inline-flex items-center gap-1 font-medium text-foreground">
      {up ? <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" style={{ color: HYBRID_COLOR }} /> : <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" style={{ color: BM25_COLOR }} />}
      {up ? 'Positive' : 'Negative'}
    </span>
  )
}

/** Per-metric comparison: retrieval quality and latency kept apart. */
export function ComparisonTable({ summary }: { summary: RunSummary }) {
  const { baseline, candidate } = pairOf(summary.systems)
  const comps = QUALITY_METRICS.map((m) => summary.comparisons.find((c) => c.metric === m)).filter((c): c is Comparison => !!c)
  const th = 'px-3 py-2 font-medium'
  const td = 'px-3 py-2 tabular-nums'
  return (
    <div className="space-y-4">
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full min-w-[640px] text-left text-sm">
          <caption className="px-3 pt-2 text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Retrieval quality — higher is better · difference = ChronoLegal − BM25
          </caption>
          <thead className="bg-muted/40 text-xs text-muted-foreground">
            <tr><th className={th}>Metric</th><th className={th}>BM25</th><th className={th}>ChronoLegal</th><th className={th}>Higher</th>
              <th className={th}>Difference</th><th className={th}>Relative change</th><th className={th}>Direction</th></tr>
          </thead>
          <tbody>
            {comps.map((c) => (
              <tr key={c.metric} className="border-t border-border">
                <th scope="row" className="px-3 py-2 font-medium text-foreground" title={METRIC_HELP[c.metric]}>{c.metric}</th>
                <td className={td}>{formatScore(c.baseline_value)}</td>
                <td className={td}>{formatScore(c.candidate_value)}</td>
                <td className="px-3 py-2">{c.better === 'tie' ? 'Tie' : systemLabel(c.better)}</td>
                <td className={`${td} font-medium`}>{formatPp(c.difference_pp)}</td>
                <td className={td}>{formatPct(c.relative_change_pct)}</td>
                <td className="px-3 py-2"><Direction c={c} /></td>
              </tr>
            ))}
            {comps.length === 0 && <tr><td colSpan={7} className="px-3 py-4 text-center text-muted-foreground">This run measured one system only, so there is nothing to compare.</td></tr>}
          </tbody>
        </table>
      </div>
      {baseline && candidate && (
        <div className="overflow-x-auto rounded-xl border border-border">
          <table className="w-full min-w-[560px] text-left text-sm">
            <caption className="px-3 pt-2 text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Latency per question — lower is better · retrieval only, no answer generation
            </caption>
            <thead className="bg-muted/40 text-xs text-muted-foreground">
              <tr><th className={th}>Statistic</th><th className={th}>BM25</th><th className={th}>ChronoLegal</th><th className={th}>Faster</th><th className={th}>Difference</th><th className={th}>ChronoLegal ÷ BM25</th></tr>
            </thead>
            <tbody>
              {([['Median', 'latency_ms_median'], ['p95', 'latency_ms_p95']] as const).map(([label, k]) => {
                const b = baseline[k]
                const h = candidate[k]
                const ok = typeof b === 'number' && typeof h === 'number'
                return (
                  <tr key={k} className="border-t border-border">
                    <th scope="row" className="px-3 py-2 font-medium text-foreground">{label}</th>
                    <td className={td}>{formatMs(b)}</td>
                    <td className={td}>{formatMs(h)}</td>
                    <td className="px-3 py-2">{!ok ? '—' : h < b ? 'ChronoLegal' : b < h ? 'BM25' : 'Tie'}</td>
                    <td className={td}>{ok ? `${h - b > 0 ? '+' : h - b < 0 ? '−' : '±'}${formatMs(Math.abs(h - b))}` : '—'}</td>
                    <td className={td}>{ok && b > 0 ? `${(h / b).toFixed(h / b >= 10 ? 0 : 1)}×` : '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

const VERDICT_STYLE = {
  chronolegal: { color: HYBRID_COLOR, label: 'ChronoLegal higher on the measured metrics' },
  bm25: { color: BM25_COLOR, label: 'BM25 higher on the measured metrics' },
  mixed: { color: 'hsl(var(--muted-foreground))', label: 'Mixed result' },
  tie: { color: 'hsl(var(--muted-foreground))', label: 'No difference' },
} as const

/** The measured conclusion for a completed run, from its own comparisons. */
export function Conclusion({ run, large = false }: { run: BenchmarkRun; large?: boolean }) {
  if (!run.summary) return null
  const v = verdict(run.summary)
  if (!v) return null
  const latency = latencySentence(run.summary.systems)
  const line = (c: Comparison) => `${c.metric} ${formatScore(c.candidate_value)} vs ${formatScore(c.baseline_value)} (${formatPp(c.difference_pp)})`
  const style = VERDICT_STYLE[v.kind]
  const questions = pairOf(run.summary.systems).baseline?.questions ?? pairOf(run.summary.systems).candidate?.questions
  return (
    <section aria-labelledby="conclusion-h" className="rounded-2xl border border-border bg-card p-5" style={{ borderLeft: `4px solid ${style.color}` }}>
      <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
        <Scale className="h-3.5 w-3.5" aria-hidden="true" /> Measured conclusion · {style.label}
      </p>
      <h2 id="conclusion-h" className={`mt-1.5 font-serif font-semibold text-foreground ${large ? 'text-2xl sm:text-3xl' : 'text-xl'}`}>{v.headline}</h2>
      <ul className="mt-3 space-y-1 text-sm text-foreground">
        {v.wins.length > 0 && <li><span className="font-medium">ChronoLegal higher:</span> {v.wins.map(line).join('; ')}.</li>}
        {v.losses.length > 0 && <li><span className="font-medium">BM25 higher:</span> {v.losses.map(line).join('; ')}.</li>}
        {v.ties.length > 0 && <li><span className="font-medium">Tied:</span> {v.ties.map((c) => `${c.metric} ${formatScore(c.candidate_value)}`).join('; ')}.</li>}
        {latency && <li><span className="font-medium">Speed trade-off:</span> {latency}</li>}
      </ul>
      <p className="mt-3 text-xs text-muted-foreground">
        Values are ChronoLegal vs BM25 on {questions ?? '—'} questions of this dataset only. {VERDICT_RULE} No statistical significance is claimed.
      </p>
    </section>
  )
}

/** Candidate generation vs ranking (only when candidate counts were recorded). */
export function CandidateNote({ run }: { run: BenchmarkRun }) {
  const { baseline, candidate } = pairOf(run.summary?.systems ?? [])
  if (!candidate || candidate.candidate_recall === null || candidate.candidates_mean === null) return null
  return (
    <p className="rounded-lg border border-border bg-muted/40 px-4 py-3 text-sm text-foreground">
      <span className="font-medium">Candidate generation vs ranking:</span> ChronoLegal considered{' '}
      <span className="tabular-nums">{candidate.candidates_mean}</span> passages per question on average, and those contained{' '}
      <span className="tabular-nums">{(candidate.candidate_recall * 100).toFixed(1)}%</span> of the relevant passages — the most its ranking could
      return. {baseline && baseline.candidates_mean !== null && (
        <>BM25 considered <span className="tabular-nums">{baseline.candidates_mean}</span> passages ({baseline.candidate_recall === null || baseline.candidate_recall === undefined ? 'share of relevant passages not recorded' : `${(baseline.candidate_recall * 100).toFixed(1)}% of the relevant ones`}).</>
      )}
    </p>
  )
}

/** End-to-end vs ranking-only, in plain words. */
export function ExperimentExplainer() {
  return (
    <dl className="grid gap-3 text-sm md:grid-cols-2">
      <div className="rounded-lg border border-border bg-muted/30 p-3">
        <dt className="font-medium text-foreground">End-to-end</dt>
        <dd className="mt-1 text-muted-foreground">Each system as it is configured: BM25 searches every passage; ChronoLegal runs its own
          pipeline (LegalBERT candidates → BM25 + RRF fusion → cross-encoder rerank). Differences include candidate generation.</dd>
      </div>
      <div className="rounded-lg border border-border bg-muted/30 p-3">
        <dt className="font-medium text-foreground">Ranking only</dt>
        <dd className="mt-1 text-muted-foreground">Both rankers order the same candidate set, built without relevance labels — either every
          passage, or ChronoLegal’s production dense pool. This isolates ranking quality; the pool is built once and not timed.</dd>
      </div>
    </dl>
  )
}

export function Methodology({ compact = false }: { compact?: boolean }) {
  return (
    <div className="space-y-3 text-sm leading-relaxed text-foreground">
      <p>
        Each question in a dataset has passages labelled <span className="font-medium">relevant</span> (see the dataset’s description for
        who labelled them and how). Both systems search the same indexed passages, and we check how many of those relevant passages each
        system returns near the top.
      </p>
      <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
        <li><span className="text-foreground">BM25</span> — classic keyword search: it scores passages by shared words.</li>
        <li><span className="text-foreground">ChronoLegal</span> — the app’s own hybrid retrieval: LegalBERT semantic search, fused with BM25 by
          reciprocal rank fusion (RRF), then reordered by a cross-encoder reranker.</li>
        {!compact && (
          <li><span className="text-foreground">Experiments</span> — “end-to-end” compares the systems as configured; “ranking only” gives both the
            same candidate passages, isolating how well each one orders them.</li>
        )}
      </ul>
      <p className="text-muted-foreground">
        Runs are read-only: the vector store is opened with a write-blocking wrapper, and the corpus fingerprint is checked before and after every run.
      </p>
    </div>
  )
}

export function Limitations({ run, judgments }: { run: BenchmarkRun; judgments: number | null }) {
  const cfg = run.config ?? null
  const questions = cfg?.dataset?.questions ?? run.dataset?.questions ?? null
  const passages = cfg?.corpus?.passages ?? run.corpus?.passages ?? null
  return (
    <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
      <li>Measured on {questions ?? '—'} questions over {judgments ?? '—'} judgment{judgments === 1 ? '' : 's'} ({passages ?? '—'} passages). With a corpus this small the results are preliminary and may not generalise.</li>
      <li>Results are only as good as the relevance labels in the dataset; see its description for how they were made and whether they were reviewed.</li>
      <li>No statistical significance is claimed here. Differences of a few points on a few dozen questions can be noise.</li>
      <li>Latency was measured on the machine running the app, alongside other work; treat it as indicative.</li>
    </ul>
  )
}

