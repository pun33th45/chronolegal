import { useMemo, useState } from 'react'
import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react'
import type { LegalEvent } from '@/types'
import { cn } from '@/utils/cn'
import { CATEGORY_BG, categoryLabel, categoryOf, DATE_ROLE_LABEL, dateRole, eventTitle, formatDateLabel, PRECISION_LABEL } from './eventModel'
import { compareEvents } from './timelineModel'

type Key = 'date' | 'event' | 'category' | 'confidence' | 'position'

const COLS: { key: Key; label: string; className?: string }[] = [
  { key: 'date', label: 'Date' },
  { key: 'event', label: 'Event' },
  { key: 'category', label: 'Category' },
  { key: 'position', label: 'In judgment' },
  { key: 'confidence', label: 'Rule score', className: 'text-right' },
]

/** Every event as a sortable table: the accessible, exhaustive view. */
export function EventTableView({
  events, selectedId, onSelect, isDimmed, highlighted, conflictIds,
}: {
  events: LegalEvent[]
  selectedId: string | null
  onSelect: (id: string) => void
  isDimmed: (id: string) => boolean
  highlighted: Set<string> | null
  conflictIds: Set<string>
}) {
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: 'date', dir: 1 })
  const rows = useMemo(() => {
    const cmp: Record<Key, (a: LegalEvent, b: LegalEvent) => number> = {
      date: compareEvents,
      event: (a, b) => eventTitle(a).localeCompare(eventTitle(b)),
      category: (a, b) => categoryLabel(categoryOf(a.event_type)).localeCompare(categoryLabel(categoryOf(b.event_type))) || compareEvents(a, b),
      confidence: (a, b) => a.confidence - b.confidence,
      position: (a, b) => a.doc_position - b.doc_position,
    }
    return [...events].sort((a, b) => cmp[sort.key](a, b) * sort.dir)
  }, [events, sort])

  if (!events.length) return <p className="text-sm text-muted-foreground">No events match the current filters.</p>

  return (
    <div className="answer-table max-h-[34rem] rounded-lg border border-border" role="region" aria-label="Events table" tabIndex={0} data-testid="event-table">
      <table className="w-full text-sm">
        <caption className="sr-only">Extracted events ({events.length}). Select a row to see its source sentence.</caption>
        <thead>
          <tr>
            {COLS.map((c) => {
              const active = sort.key === c.key
              const Icon = !active ? ArrowUpDown : sort.dir === 1 ? ArrowUp : ArrowDown
              return (
                <th key={c.key} scope="col" aria-sort={active ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none'} className={c.className}>
                  <button
                    type="button"
                    onClick={() => setSort((s) => ({ key: c.key, dir: s.key === c.key ? (s.dir === 1 ? -1 : 1) : 1 }))}
                    className="inline-flex items-center gap-1 font-semibold hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
                  >
                    {c.label}
                    <Icon className={cn('h-3 w-3', !active && 'opacity-40')} aria-hidden="true" />
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((e) => {
            const cat = categoryOf(e.event_type)
            const sel = e.event_id === selectedId
            return (
              <tr
                key={e.event_id}
                onClick={() => onSelect(e.event_id)}
                className={cn(
                  'cursor-pointer transition-colors hover:bg-accent/60',
                  sel && '!bg-interactive/10',
                  isDimmed(e.event_id) && 'opacity-45',
                )}
                aria-selected={sel}
              >
                <td className="whitespace-nowrap">
                  {e.event_date ? formatDateLabel(e.event_date) : <span className="text-muted-foreground">Not stated</span>}
                  {e.event_date && (
                    <span className="block text-[11px] text-muted-foreground">
                      {DATE_ROLE_LABEL[dateRole(e.event_type)]}{e.date_precision !== 'day' && ` · ${PRECISION_LABEL[e.date_precision]}`}
                    </span>
                  )}
                </td>
                <td className="min-w-[16rem]">
                  <button
                    type="button"
                    onClick={(ev) => { ev.stopPropagation(); onSelect(e.event_id) }}
                    className="text-left font-medium hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
                  >
                    {eventTitle(e)}
                  </button>
                  {highlighted?.has(e.event_id) && <span className="ml-1.5 rounded bg-interactive/10 px-1 text-[10px] font-medium text-interactive-ink">in answer</span>}
                  {conflictIds.has(e.event_id) && <span className="ml-1.5 rounded bg-destructive/10 px-1 text-[10px] font-medium text-destructive">inconsistent</span>}
                  {e.narrative_scope === 'cited_case' && <span className="ml-1.5 text-[10px] text-muted-foreground">cited case</span>}
                  <span className="mt-0.5 block line-clamp-2 text-xs text-muted-foreground">{e.event_description}</span>
                </td>
                <td className="whitespace-nowrap text-xs">
                  <span className={cn('mr-1.5 inline-block h-2 w-2 rounded-full', CATEGORY_BG[cat])} aria-hidden="true" />
                  {categoryLabel(cat)}
                </td>
                <td className="whitespace-nowrap text-xs text-muted-foreground">
                  {e.source_passage.chunk_index !== null ? `Passage ${e.source_passage.chunk_index}` : '—'}
                  {e.source_passage.page_number ? `, p. ${e.source_passage.page_number}` : ''}
                </td>
                <td className="text-right text-xs tabular-nums">{e.confidence.toFixed(2)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
