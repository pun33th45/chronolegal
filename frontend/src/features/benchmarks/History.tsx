import { Link } from 'react-router-dom'
import { Download, MonitorPlay } from 'lucide-react'
import type { BenchmarkRun } from './api'
import { benchmarksApi } from './api'
import { experimentLabel, formatScore, pairOf } from './math'

const STATE_TEXT: Record<BenchmarkRun['state'], string> = {
  queued: 'Queued', running: 'Running', finalizing: 'Finalizing', completed: 'Completed', failed: 'Failed', cancelled: 'Cancelled', interrupted: 'Interrupted',
}

function when(iso: string | null | undefined) {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
}

export function DownloadButtons({ run, compact = false }: { run: BenchmarkRun; compact?: boolean }) {
  const files = run.files ?? ['aggregate_metrics.csv', 'per_question.csv', 'run_config.json', 'report.md']
  return (
    <div className="flex flex-wrap gap-2">
      {files.map((f) => (
        <button
          key={f}
          type="button"
          onClick={() => benchmarksApi.download(run.id, f)}
          className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-xs text-foreground transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
          aria-label={`Download ${f} for run ${run.id}`}
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          {compact ? f.replace(/\.(csv|json|md)$/, '') : f}
        </button>
      ))}
    </div>
  )
}

export function RunHistory({ runs, selectedId, onSelect }: { runs: BenchmarkRun[]; selectedId?: string; onSelect: (id: string) => void }) {
  if (runs.length === 0) return <p className="text-sm text-muted-foreground">No runs yet.</p>
  return (
    <div className="overflow-x-auto rounded-xl border border-border">
      <table className="w-full min-w-[760px] text-left text-sm">
        <thead className="bg-muted/40 text-xs text-muted-foreground">
          <tr>
            <th className="px-3 py-2 font-medium">Run</th>
            <th className="px-3 py-2 font-medium">Experiment</th>
            <th className="px-3 py-2 font-medium">Dataset · corpus</th>
            <th className="px-3 py-2 font-medium">Recall@10 (BM25 / ChronoLegal)</th>
            <th className="px-3 py-2 font-medium">Status</th>
            <th className="px-3 py-2 font-medium"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {runs.map((r) => {
            const { baseline, candidate } = pairOf(r.summary?.systems ?? [])
            const ds = r.dataset ?? r.config?.dataset
            const corpus = r.corpus ?? r.config?.corpus
            return (
              <tr key={r.id} className={`border-t border-border align-top ${r.id === selectedId ? 'bg-primary/5' : ''}`}>
                <td className="px-3 py-2">
                  <p className="text-foreground">{when(r.created_at)}</p>
                  <p className="font-mono text-[11px] text-muted-foreground break-all">{r.id}</p>
                  <p className="text-[11px] text-muted-foreground">{r.source === 'cli' ? 'Command line' : 'In app'}{r.request?.rewrite ? ` · rewrite ${r.request.rewrite}` : ''}</p>
                </td>
                <td className="px-3 py-2 text-xs">{experimentLabel(r)}</td>
                <td className="px-3 py-2 text-xs">
                  <p>{ds ? `${ds.name} (${ds.questions} q)` : r.request?.dataset_id ?? '—'}</p>
                  {ds?.sha256 && <p className="font-mono text-[11px] text-muted-foreground">dataset {ds.sha256.slice(0, 10)}…</p>}
                  {corpus && <p className="font-mono text-[11px] text-muted-foreground">corpus {corpus.passages} passages · {corpus.sha256.slice(0, 10)}…</p>}
                </td>
                <td className="px-3 py-2 tabular-nums">{r.state === 'completed' ? `${formatScore(baseline?.['recall@10'])} / ${formatScore(candidate?.['recall@10'])}` : '—'}</td>
                <td className="px-3 py-2 text-xs">{STATE_TEXT[r.state]}</td>
                <td className="px-3 py-2">
                  {r.state === 'completed' && (
                    <div className="flex flex-col items-start gap-1.5">
                      <button type="button" onClick={() => onSelect(r.id)} aria-pressed={r.id === selectedId}
                        className="text-xs font-medium text-legal-navy underline decoration-[#C8A951] underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary rounded-sm">
                        {r.id === selectedId ? 'Showing' : 'View'}
                      </button>
                      <Link to={`/benchmarks/${encodeURIComponent(r.id)}/present`} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                        <MonitorPlay className="h-3.5 w-3.5" aria-hidden="true" /> Present
                      </Link>
                    </div>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
