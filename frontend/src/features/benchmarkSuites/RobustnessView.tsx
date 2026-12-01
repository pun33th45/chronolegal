import { cn } from '@/utils/cn'
import type { RobustnessResults, SuiteRun } from './api'
import { ComparisonTable, ms, pct, score } from './common'

const CATEGORY_TEXT: Record<string, string> = {
  keyword_heavy: 'Keyword-heavy', paraphrased: 'Paraphrased / semantic', legal_principle: 'Legal principle', multi_passage: 'Needs several passages',
}
const LEVEL_TEXT = { full: 'Whole collection', judgment: 'Single judgment (case-scoped)' } as const

export function RobustnessView({ results, endToEnd }: { results: RobustnessResults; endToEnd?: SuiteRun['end_to_end'] }) {
  return (
    <div className="space-y-6">
      <p className="text-xs text-muted-foreground">
        {results.questions} labelled questions, {results.trials} timed trial(s) per question after untimed warm-up. Categories use rules
        fixed before any run (v{results.categories.rules_version}): {Object.entries(results.categories.counts).map(([k, v]) => `${CATEGORY_TEXT[k] ?? k} ${v}`).join(', ')}.
      </p>
      {(['full', 'judgment'] as const).map((lvl) => {
        const d = results.levels[lvl]
        if (!d) return null
        return (
          <section key={lvl} aria-labelledby={`rb-${lvl}`} className="space-y-3">
            <h3 id={`rb-${lvl}`} className="font-serif text-lg font-semibold text-foreground">
              {LEVEL_TEXT[lvl]} <span className="text-sm font-normal text-muted-foreground">· {d.questions} questions · ~{Math.round(d.passages_in_scope)} passages in scope</span>
            </h3>
            {lvl === 'judgment' && results.skipped_at_judgment_level.length > 0 && (
              <p className="text-xs text-muted-foreground">
                {results.skipped_at_judgment_level.length} questions whose labels span several judgments are not part of this level.
              </p>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">{LEVEL_TEXT[lvl]}: quality, latency and errors</caption>
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="py-2 pr-3 font-medium">System</th>
                    <th className="py-2 pr-3 text-right font-medium">Recall@5</th>
                    <th className="py-2 pr-3 text-right font-medium">Recall@10</th>
                    <th className="py-2 pr-3 text-right font-medium">MRR@10</th>
                    <th className="py-2 pr-3 text-right font-medium">Median latency</th>
                    <th className="py-2 pr-3 text-right font-medium">p95 latency</th>
                    <th className="py-2 text-right font-medium">Errors / timeouts</th>
                  </tr>
                </thead>
                <tbody>
                  {d.aggregates.map((a) => {
                    const er = d.error_rate[a.system]
                    return (
                      <tr key={a.system} className="border-b border-border/60">
                        <th scope="row" className="py-2 pr-3 text-left font-medium text-foreground">{a.system === 'hybrid' ? 'ChronoLegal' : 'BM25'}</th>
                        <td className="py-2 pr-3 text-right tabular-nums">{pct(a['recall@5'], 1)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{pct(a['recall@10'], 1)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{score(a['mrr@10'])}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{ms(a.latency_ms_median)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{ms(a.latency_ms_p95)}</td>
                        <td className={cn('py-2 text-right tabular-nums', er && er.errors + er.timeouts ? 'text-destructive' : 'text-muted-foreground')}>
                          {er ? `${er.errors} / ${er.timeouts} of ${er.queries}` : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">{LEVEL_TEXT[lvl]}: quality by query category</caption>
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th className="py-2 pr-3 font-medium">Category</th>
                    <th className="py-2 pr-3 text-right font-medium">n</th>
                    <th className="py-2 pr-3 text-right font-medium">BM25 Recall@10</th>
                    <th className="py-2 pr-3 text-right font-medium">ChronoLegal Recall@10</th>
                    <th className="py-2 pr-3 text-right font-medium">BM25 MRR@10</th>
                    <th className="py-2 text-right font-medium">ChronoLegal MRR@10</th>
                  </tr>
                </thead>
                <tbody>
                  {d.by_category.map((c) => {
                    const b = c.systems.bm25, h = c.systems.hybrid
                    return (
                      <tr key={c.category} className="border-b border-border/60">
                        <th scope="row" className="py-2 pr-3 text-left font-normal text-foreground">{CATEGORY_TEXT[c.category] ?? c.category}</th>
                        <td className="py-2 pr-3 text-right tabular-nums text-muted-foreground">{c.questions}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{pct(b?.['recall@10'], 1)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{pct(h?.['recall@10'], 1)}</td>
                        <td className="py-2 pr-3 text-right tabular-nums">{score(b?.['mrr@10'])}</td>
                        <td className="py-2 text-right tabular-nums">{score(h?.['mrr@10'])}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <ComparisonTable comparisons={d.comparisons} caption={`${LEVEL_TEXT[lvl]}: ChronoLegal minus BM25, paired by question`} />
          </section>
        )
      })}

      <section aria-labelledby="rb-other" className="grid gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-border bg-card p-4 text-sm">
          <h3 id="rb-other" className="font-serif text-lg font-semibold text-foreground">Unsupported questions</h3>
          <p className="mt-1 text-foreground">
            ChronoLegal’s evidence gate refused {pct(results.unsupported.gate_refusal_rate)} of {results.unsupported.used} questions the corpus
            cannot answer{results.unsupported.questions > results.unsupported.used ? ` (${results.unsupported.questions - results.unsupported.used} excluded because the corpus mentions their subject)` : ''}.
          </p>
          <p className="mt-1 text-xs text-muted-foreground">BM25 has no evidence gate; refusals for both systems are measured in Legal answer quality.</p>
        </div>
        <div className="rounded-xl border border-border bg-card p-4 text-sm">
          <h3 className="font-serif text-lg font-semibold text-foreground">Cold start and end-to-end</h3>
          <p className="mt-1 text-foreground">First query of a fresh pipeline: BM25 {ms(results.cold_start.bm25_ms)}, ChronoLegal {ms(results.cold_start.hybrid_ms)}.</p>
          <p className="text-xs text-muted-foreground">{results.cold_start.note}</p>
          {endToEnd ? (
            <p className="mt-2 text-foreground">
              End-to-end (retrieval + answer), from answer-quality run <span className="font-mono text-xs">{endToEnd.run_id}</span>: BM25 median{' '}
              {ms(endToEnd.systems.bm25?.end_to_end_ms_median)} (p95 {ms(endToEnd.systems.bm25?.end_to_end_ms_p95)}), ChronoLegal median{' '}
              {ms(endToEnd.systems.hybrid?.end_to_end_ms_median)} (p95 {ms(endToEnd.systems.hybrid?.end_to_end_ms_p95)}).
            </p>
          ) : (
            <p className="mt-2 text-xs text-muted-foreground">End-to-end latency: no answer-quality run on the same dataset and corpus yet.</p>
          )}
        </div>
      </section>
      <p className="text-xs text-muted-foreground">{results.scaling_note}</p>
    </div>
  )
}
