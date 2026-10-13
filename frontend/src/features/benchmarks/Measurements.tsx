import type { ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'
import { cn } from '@/utils/cn'
import type { BenchmarkRun } from './api'
import { answerMeasures, answerStatus, STATUS_TEXT, type AnswerQuality, type EvalStatus } from './answerQuality'
import { pairOf } from './math'

const BADGE: Record<EvalStatus, string> = {
  evaluated: 'border-emerald-600/30 bg-emerald-600/10 text-emerald-800 dark:text-emerald-300',
  insufficient_data: 'border-amber-600/30 bg-amber-500/10 text-amber-800 dark:text-amber-300',
  failed: 'border-destructive/30 bg-destructive/10 text-destructive',
  pending: 'border-border bg-muted text-muted-foreground',
}

export function StatusBadge({ status }: { status: EvalStatus }) {
  return (
    <span className={cn('inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium', BADGE[status])}>
      {STATUS_TEXT[status]}
    </span>
  )
}

function Area({ title, status, sample, protocol, explain }: { title: string; status: EvalStatus; sample: ReactNode; protocol: ReactNode; explain: string }) {
  return (
    <li className="rounded-xl border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-foreground">{title}</h3>
        <StatusBadge status={status} />
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{explain}</p>
      <dl className="mt-2 grid gap-1 text-xs">
        <div><dt className="inline text-muted-foreground">Sample: </dt><dd className="inline text-foreground">{sample}</dd></div>
        <div><dt className="inline text-muted-foreground">Protocol: </dt><dd className="inline text-foreground">{protocol}</dd></div>
      </dl>
    </li>
  )
}

/** What this run actually measured, and how — one honest status per area. */
export function MeasurementStatus({ run }: { run: BenchmarkRun }) {
  const { baseline, candidate } = pairOf(run.summary?.systems ?? [])
  const n = candidate?.questions ?? baseline?.questions
  const retrievalStatus: EvalStatus = run.summary && n ? 'evaluated' : 'pending'
  const latencyStatus: EvalStatus = typeof candidate?.latency_ms_median === 'number' ? 'evaluated' : 'pending'
  const aq = run.answer_quality
  const aqStatus = answerStatus(aq)
  const aqSample = aqStatus === 'pending' ? (aq?.reason ?? 'not run for this retrieval run')
    : aqStatus === 'failed' ? (aq?.reason ?? 'the evaluation file could not be used')
    : `${aq?.sample?.questions ?? 0} questions${aq?.sample?.selection ? ` (${aq.sample.selection})` : ''}`
  const aqProtocol = aq?.label ?? (aqStatus === 'pending' ? 'answers generated from each system’s retrieved passages and graded against a reference key' : '—')
  return (
    <ul className="grid gap-3 md:grid-cols-2" aria-label="Measurement status">
      <Area title="Retrieval quality" status={retrievalStatus}
        explain="Does each system put the passages that answer the question near the top? Recall@5/10 and MRR@10 against labelled passages."
        sample={n ? `${n} questions, both systems` : '—'}
        protocol={`${run.dataset?.name ?? run.request?.dataset_id ?? 'dataset'}; same corpus, questions and labels for both systems; read-only corpus`} />
      <Area title="Latency" status={latencyStatus}
        explain="Time to retrieve and rank passages per question (no answer generation). Lower is better."
        sample={n ? `${n} questions, one pass per system` : '—'}
        protocol="median and p95 (nearest-rank) of one run on this machine; single-pass timings vary between runs" />
      <Area title="Answer quality" status={aqStatus}
        explain="Are the generated answers correct and complete against a reference answer key?"
        sample={aqSample} protocol={aqProtocol} />
      <Area title="Citation quality" status={aqStatus}
        explain="Does each [N] citation point to a passage that supports the claim, and are claims supported by the evidence given?"
        sample={aqSample} protocol={aqProtocol} />
    </ul>
  )
}

const pct = (v: number | null) => (v === null ? 'not measurable' : `${Math.round(v * 100)}%`)

/** Answer, citation and faithfulness results, or the reason they are missing —
 * with a pointer to runs that do have an evaluation (scores are never copied
 * across runs: each evaluation used that run's questions, corpus and evidence). */
export function AnswerQualityTable({ aq, evaluatedRuns = [], onSelectRun }: {
  aq?: AnswerQuality | null; evaluatedRuns?: BenchmarkRun[]; onSelectRun?: (id: string) => void
}) {
  const status = answerStatus(aq)
  const measures = answerMeasures(aq)
  if (!measures.length || (status !== 'evaluated' && status !== 'insufficient_data')) {
    return (
      <div className="space-y-2">
        <p className="rounded-lg border border-dashed border-border px-4 py-3 text-sm text-muted-foreground">
          <StatusBadge status={status} /> <span className="ml-1">{aq?.reason ?? 'Answer and citation quality have not been evaluated for this retrieval run.'}</span>
        </p>
        {evaluatedRuns.length > 0 && (
          <div className="rounded-lg border border-border bg-muted/30 px-4 py-3 text-sm">
            <p className="text-foreground">Answer and citation quality were evaluated for {evaluatedRuns.length === 1 ? 'this run' : 'these runs'}:</p>
            <ul className="mt-2 space-y-1.5">
              {evaluatedRuns.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="break-all font-mono text-foreground">{r.id}</span>
                  <span className="text-muted-foreground">{r.dataset?.name ?? r.request?.dataset_id}</span>
                  {onSelectRun && (
                    <button type="button" onClick={() => onSelectRun(r.id)}
                      className="rounded-md border border-legal-gold/60 bg-card px-2 py-0.5 font-medium text-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
                      View this run
                    </button>
                  )}
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-muted-foreground">Results are not copied between runs: each evaluation used its own run’s questions, corpus and retrieved passages.</p>
          </div>
        )}
      </div>
    )
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <StatusBadge status={status} />
        <span>{aq?.sample?.questions} questions · {aq?.label}</span>
      </div>
      {aq?.applies_via && (
        <p className="rounded-lg border border-border bg-muted/30 px-3 py-2 text-xs text-foreground">
          Evaluated on run <span className="break-all font-mono">{aq.applies_via.run}</span>. {aq.applies_via.reason}
        </p>
      )}
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full table-fixed text-sm">
          <caption className="sr-only">Answer quality from BM25 evidence and from ChronoLegal evidence. The better value is in bold.</caption>
          <thead className="bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="w-[44%] px-3 py-2 text-left font-medium">Measure</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">From BM25 evidence</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">From ChronoLegal evidence</th>
            </tr>
          </thead>
          <tbody>
            {measures.map((m) => (
              <tr key={m.key} className="border-t border-border">
                <th scope="row" className="px-3 py-2.5 text-left font-normal">
                  <span className="text-foreground">{m.label}</span>
                  <span className="block text-xs text-muted-foreground">{m.help}</span>
                </th>
                <td className={cn('px-3 py-2.5 text-right tabular-nums', m.better === 'bm25' && 'font-semibold text-foreground')}>
                  {pct(m.bm25)} <span className="block text-xs font-normal text-muted-foreground">{m.bm25Detail}</span>
                  {m.better === 'bm25' && <span className="sr-only"> (better)</span>}
                </td>
                <td className={cn('px-3 py-2.5 text-right tabular-nums', m.better === 'hybrid' && 'font-semibold text-foreground')}>
                  {pct(m.hybrid)} <span className="block text-xs font-normal text-muted-foreground">{m.hybridDetail}</span>
                  {m.better === 'hybrid' && <span className="sr-only"> (better)</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!!aq?.limitations?.length && (
        <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">{aq.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
      )}
    </div>
  )
}

/** Which code produced this run, when the run recorded it. */
export function CodeVersionNote({ run }: { run: BenchmarkRun }) {
  const code = run.config?.code
  if (!code) {
    return <p className="text-xs text-muted-foreground">This run did not record which retrieval code produced it (runs saved before the code record was added).</p>
  }
  if (code.code_matches_disk === false) {
    return (
      <p role="note" className="flex gap-2 rounded-lg border border-amber-600/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>The server that ran this benchmark started before these files changed: {(code.modified_after_process_start ?? []).join(', ')}. The results reflect the older code it had loaded, not the files on disk now.</span>
      </p>
    )
  }
  return <p className="text-xs text-muted-foreground">Retrieval code recorded: {Object.keys(code.files).length} source files hashed{code.code_matches_disk ? '; they match the code the run used' : ''}.</p>
}
