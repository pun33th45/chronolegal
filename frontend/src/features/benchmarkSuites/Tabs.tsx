import { useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { cn } from '@/utils/cn'
import type { SuiteId } from './api'

export type BenchmarkTab = 'main' | SuiteId
export const TABS: { id: BenchmarkTab; label: string }[] = [
  { id: 'main', label: 'Main comparison' },
  { id: 'ablation', label: 'Retrieval ablation' },
  { id: 'answer_quality', label: 'Legal answer quality' },
  { id: 'robustness', label: 'Efficiency & robustness' },
]

/** The selected tab lives in the URL (?tab=...), so it survives a refresh and
 * can be linked. Changing tab drops any run chosen in the previous tab, so a
 * tab never opens on a run nobody picked there. */
export function useBenchmarkTab(): [BenchmarkTab, (t: BenchmarkTab) => void] {
  const [params, setParams] = useSearchParams()
  const raw = params.get('tab')
  const tab = (TABS.some((t) => t.id === raw) ? raw : 'main') as BenchmarkTab
  const set = (t: BenchmarkTab) =>
    setParams((p) => {
      const next = new URLSearchParams(p)
      if (t === 'main') next.delete('tab')
      else next.set('tab', t)
      if (t !== tab) next.delete('run')
      return next
    }, { replace: true })
  return [tab, set]
}

/** The run whose results are shown (?run=<id>). Nothing is chosen
 * automatically: the page starts clean and shows a run only when the user
 * starts it (its results appear when it completes) or opens a previous run.
 * Being in the URL, an explicit choice survives a refresh; a plain visit to
 * /benchmarks shows no results. */
export function useSelectedRun(): [string | undefined, (id: string | undefined) => void] {
  const [params, setParams] = useSearchParams()
  const id = params.get('run') || undefined
  const set = (next: string | undefined) =>
    setParams((p) => {
      const q = new URLSearchParams(p)
      if (next) q.set('run', next)
      else q.delete('run')
      return q
    }, { replace: true })
  return [id, set]
}

export function BenchmarkTabs({ value, onChange }: { value: BenchmarkTab; onChange: (t: BenchmarkTab) => void }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const move = (i: number) => {
    const n = (i + TABS.length) % TABS.length
    onChange(TABS[n].id)
    refs.current[n]?.focus()
  }
  return (
    <div role="tablist" aria-label="Benchmark suites" className="-mx-1 flex gap-1 overflow-x-auto border-b border-border px-1">
      {TABS.map((t, i) => (
        <button
          key={t.id}
          ref={(el) => { refs.current[i] = el }}
          role="tab"
          id={`tab-${t.id}`}
          aria-selected={value === t.id}
          // Only the selected tab's panel is rendered.
          aria-controls={value === t.id ? `panel-${t.id}` : undefined}
          tabIndex={value === t.id ? 0 : -1}
          onClick={() => onChange(t.id)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowRight') { e.preventDefault(); move(i + 1) }
            if (e.key === 'ArrowLeft') { e.preventDefault(); move(i - 1) }
          }}
          className={cn(
            '-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
            value === t.id ? 'border-legal-gold text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
          )}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}
