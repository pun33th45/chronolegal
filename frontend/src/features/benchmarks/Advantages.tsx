import { TrendingUp } from 'lucide-react'
import type { SystemSummary } from './api'
import { advantages, compareAll, formatDifference, formatValue, type MetricComparison } from './advantageMetrics'

function relativeText(c: MetricComparison) {
  if (c.relativeImprovementPct === null) return 'relative change not defined (BM25 value is 0)'
  return c.def.direction === 'lower'
    ? `${c.relativeImprovementPct.toFixed(1)}% less time than BM25`
    : `+${c.relativeImprovementPct.toFixed(1)}% relative to BM25`
}

/** Metrics where ChronoLegal is strictly better than BM25 in the selected run —
 * nothing else. Ties, losses and missing values never appear here. */
export function AdvantagesSection({ systems }: { systems: SystemSummary[] }) {
  const wins = advantages(systems)
  const behind = compareAll(systems).filter((c) => c.status === 'bm25')
  return (
    <div>
      {wins.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border px-4 py-3 text-sm text-muted-foreground">
          In this run ChronoLegal is not ahead of BM25 on any measured metric. The full comparison below shows every value.
        </p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="Metrics where ChronoLegal is better than BM25">
          {wins.map((c) => (
            <li key={c.def.key} className="flex flex-col rounded-xl border border-legal-gold/40 bg-legal-gold/5 p-4">
              <p className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
                <TrendingUp className="h-4 w-4 text-legal-gold" aria-hidden="true" /> {c.def.label}
              </p>
              <p className="mt-2 font-serif text-3xl font-semibold tabular-nums text-foreground">{formatDifference(c)}</p>
              <p className="text-xs text-muted-foreground">{relativeText(c)}</p>
              <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
                <div><dt className="text-xs text-muted-foreground">ChronoLegal</dt><dd className="font-medium tabular-nums text-foreground">{formatValue(c.def, c.chronolegal)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">BM25</dt><dd className="tabular-nums text-foreground">{formatValue(c.def, c.bm25)}</dd></div>
              </dl>
              <p className="mt-3 text-xs text-muted-foreground">{c.def.explain}</p>
            </li>
          ))}
        </ul>
      )}
      {behind.length > 0 && (
        <p className="mt-3 text-xs text-muted-foreground">
          BM25 is better on: {behind.map((c) => `${c.def.label} (${formatValue(c.def, c.bm25)} vs ${formatValue(c.def, c.chronolegal)})`).join('; ')}.
        </p>
      )}
    </div>
  )
}
