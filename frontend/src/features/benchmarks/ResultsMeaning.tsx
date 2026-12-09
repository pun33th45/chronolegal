import { CheckCircle2, Equal, MinusCircle } from 'lucide-react'
import type { BenchmarkRun } from './api'
import { answerStatus } from './answerQuality'
import { meaningStatements, missingMetrics } from './advantageMetrics'

const ICON = {
  chronolegal: <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-legal-gold" aria-hidden="true" />,
  bm25: <MinusCircle className="mt-0.5 h-4 w-4 shrink-0 text-legal-navy dark:text-muted-foreground" aria-hidden="true" />,
  tie: <Equal className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />,
  missing: null,
}

/** Plain statements generated from the selected run, plus what they apply to. */
export function ResultsMeaning({ run }: { run: BenchmarkRun }) {
  const systems = run.summary?.systems ?? []
  const statements = meaningStatements(systems)
  const missing = missingMetrics(systems)
  const dataset = run.dataset ?? run.config?.dataset
  const corpus = run.corpus ?? run.config?.corpus
  const n = systems[0]?.questions
  const aq = answerStatus(run.answer_quality)
  const answerLine = aq === 'evaluated' || aq === 'insufficient_data'
    ? `Answer and citation quality were evaluated separately on ${run.answer_quality?.sample?.questions} questions (${run.answer_quality?.label ?? 'AI-graded'}); see the answer-quality section.`
    : 'This run evaluates retrieval quality only. Answer correctness and citation correctness are pending evaluation and are not inferred from retrieval scores.'
  return (
    <div className="grid gap-5 md:grid-cols-[1.4fr_1fr]">
      <div>
        {statements.length ? (
          <ul className="space-y-2.5 text-[15px] leading-snug text-foreground">
            {statements.map((s) => <li key={s.text} className="flex gap-2">{ICON[s.who]}<span>{s.text}</span></li>)}
          </ul>
        ) : <p className="text-sm text-muted-foreground">No metric in this run could be compared.</p>}
        {missing.length > 0 && <p className="mt-3 text-xs text-muted-foreground">Not measured in this run: {missing.map((m) => m.label).join(', ')}.</p>}
        <p className="mt-3 text-sm text-muted-foreground">{answerLine}</p>
      </div>
      <div className="rounded-xl border border-border bg-muted/30 p-4 text-sm">
        <dl className="grid gap-2">
          <div><dt className="text-xs text-muted-foreground">Dataset</dt><dd className="break-words text-foreground">{dataset ? `${dataset.name} · version ${dataset.version}` : run.request?.dataset_id ?? '—'}</dd></div>
          <div><dt className="text-xs text-muted-foreground">Questions evaluated</dt><dd className="tabular-nums text-foreground">{n ?? '—'}</dd></div>
          <div><dt className="text-xs text-muted-foreground">Corpus</dt><dd className="text-foreground">{corpus ? <>{corpus.passages} passages · fingerprint <span className="font-mono text-xs">{corpus.sha256.slice(0, 12)}…</span></> : '—'}</dd></div>
          <div><dt className="text-xs text-muted-foreground">Run</dt><dd className="break-all font-mono text-xs text-foreground">{run.id}</dd></div>
        </dl>
        <p className="mt-3 text-xs text-muted-foreground">
          These results apply to this dataset, corpus and configuration only — not to every legal research query.
        </p>
      </div>
    </div>
  )
}
