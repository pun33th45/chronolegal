import { type ReactNode, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import ReactMarkdown from 'react-markdown'
import { SAFE_MARKDOWN } from '@/lib/markdown'
import { normalizeCitationMarkers } from '@/lib/citations'
import { AlertTriangle, ArrowLeftRight, GitCompareArrows, Loader2, ShieldQuestion, Upload } from 'lucide-react'
import { ErrorState } from '@/components/ui/ErrorState'
import { cn } from '@/lib/utils'
import { casesApi, compareApi } from '@/services/api'
import { Button } from '@/components/ui/Button'
import { PageHeader } from '@/components/ui/PageHeader'
import { EmptyState } from '@/components/ui/EmptyState'
import { Skeleton } from '@/components/ui/Skeleton'
import { CitationCard } from '@/components/chat/CitationCard'
import { courtLabel, displayCaseName, judgeNames, yearOf } from '@/lib/caseMeta'
import { CaseCombobox, CaseMiniSummary } from '@/components/compare/CaseCombobox'
import type { Citation, LegalCase } from '@/types'

function errorMessage(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  return typeof detail === 'string' ? detail : 'The comparison could not be completed. Please try again.'
}

// Starting points for the optional question; picking one only fills the field.
const SUGGESTED_QUESTIONS = [
  'How do the two courts reason differently about the main issue?',
  'Which statutes or constitutional provisions does each rely on?',
  'Do the outcomes or remedies granted differ, and why?',
]

export default function ComparePage() {
  const [params, setParams] = useSearchParams()
  const [caseA, setCaseA] = useState(params.get('a') ?? '')
  const [caseB, setCaseB] = useState(params.get('b') ?? '')
  const [question, setQuestion] = useState('')

  const { data: cases, isLoading: casesLoading, isError: casesError, refetch: refetchCases } = useQuery({
    queryKey: ['compare-case-options'],
    queryFn: () => casesApi.list({ page_size: 100, sort_by: 'name' }),
  })
  const indexed = useMemo(() => (cases ?? []).filter((c) => c.is_embedded), [cases])

  const detailAQuery = useQuery({
    queryKey: ['case', caseA],
    queryFn: () => casesApi.get(caseA),
    enabled: !!caseA,
  })
  const detailBQuery = useQuery({
    queryKey: ['case', caseB],
    queryFn: () => casesApi.get(caseB),
    enabled: !!caseB,
  })

  const detailA = detailAQuery.data
  const detailB = detailBQuery.data

  const comparison = useMutation({
    mutationFn: () => compareApi.compare(caseA, caseB, question.trim() || undefined),
  })

  const sameCase = !!caseA && caseA === caseB
  const canCompare = !!caseA && !!caseB && !sameCase && !comparison.isPending

  function select(side: 'a' | 'b', value: string) {
    if (side === 'a') setCaseA(value)
    else setCaseB(value)
    comparison.reset()
    const next = new URLSearchParams(params)
    if (value) next.set(side, value)
    else next.delete(side)
    setParams(next, { replace: true })
  }

  function swap() {
    setCaseA(caseB)
    setCaseB(caseA)
    comparison.reset()
    const next = new URLSearchParams(params)
    if (caseB) next.set('a', caseB)
    else next.delete('a')
    if (caseA) next.set('b', caseA)
    else next.delete('b')
    setParams(next, { replace: true })
  }

  function pickerCard(side: 'a' | 'b', label: string, value: string, other: string) {
    const chosen = indexed.find((c) => c.case_id === value)
    return (
      <div className="legal-card min-w-0">
        <p className="eyebrow mb-2" aria-hidden="true">{label}</p>
        <CaseCombobox
          label={label}
          value={value}
          onChange={(v) => select(side, v)}
          cases={indexed}
          exclude={other || undefined}
        />
        {chosen ? (
          <CaseMiniSummary c={chosen} />
        ) : (
          <p className="mt-3 rounded-xl border border-dashed border-border p-3 text-xs text-muted-foreground">
            Choose a judgment to see its court, year and bench here.
          </p>
        )}
      </div>
    )
  }

  // Citations belong to the pair that was compared, even if the selects
  // have changed since (the result is reset on change, but stay exact).
  const compared = comparison.data
  const citationsA = compared?.citations.filter((c) => c.case_id === compared.case_a) ?? []
  const citationsB = compared?.citations.filter((c) => c.case_id === compared.case_b) ?? []

  return (
    <div className="max-w-6xl mx-auto p-4 sm:p-6 md:p-8 space-y-6">
      <PageHeader
        eyebrow="Research"
        title="Compare"
        description="Put two judgments side by side: their recorded details, a written comparison, and the passages each point rests on."
      />

      {casesLoading ? (
        <Skeleton className="h-[188px] rounded-xl" aria-label="Loading judgments" />
      ) : casesError ? (
        <ErrorState
          className="legal-card"
          title="Your judgments could not be loaded"
          description="The list of judgments to compare didn’t load. Check your connection and try again."
          onRetry={() => refetchCases()}
        />
      ) : indexed.length < 2 ? (
        <EmptyState
          className="legal-card"
          icon={<Upload className="w-5 h-5" />}
          title="Not enough judgments to compare"
          description={`Comparison needs two indexed judgments; your library has ${indexed.length}. Upload another to compare.`}
          action={
            <Link to="/upload">
              <Button size="sm">Upload judgment</Button>
            </Link>
          }
        />
      ) : (
        <div className="space-y-4">
          <div className="relative grid grid-cols-1 gap-3 md:grid-cols-2 md:gap-6">
            {pickerCard('a', 'Case A', caseA, caseB)}
            {/* The VS badge sits between the cards (between them, overlapping both edges, on phones). */}
            <div className="relative z-[1] -my-6 flex justify-center md:my-0 md:absolute md:left-1/2 md:top-1/2 md:-translate-x-1/2 md:-translate-y-1/2 md:z-[1]">
              <button
                type="button"
                onClick={swap}
                disabled={!caseA && !caseB}
                aria-label="VS: swap cases"
                title="Swap cases"
                className="group flex h-12 w-12 flex-col items-center justify-center rounded-full border-2 border-primary/60 bg-card text-foreground shadow-md transition-[transform,background-color] hover:bg-accent active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50 motion-reduce:transition-none"
              >
                <span className="font-serif text-xs font-bold leading-none" aria-hidden="true">VS</span>
                <ArrowLeftRight className="mt-0.5 h-3 w-3 text-muted-foreground group-hover:text-foreground" aria-hidden="true" />
              </button>
            </div>
            {pickerCard('b', 'Case B', caseB, caseA)}
          </div>

          <div className="legal-card space-y-3">
            <div>
              <label htmlFor="compare-question" className="block text-xs font-medium text-muted-foreground mb-1.5">
                Comparison question <span className="font-normal">(optional)</span>
              </label>
              <input
                id="compare-question"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                maxLength={500}
                placeholder="e.g. How do these judgments treat Parliament's power to amend the Constitution?"
                className="w-full h-10 px-3 bg-card border border-input rounded-lg text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:border-ring transition-colors"
              />
            </div>
            <div role="group" aria-label="Suggested questions" className="flex flex-wrap gap-2">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => setQuestion(q)}
                  aria-pressed={question === q}
                  className={cn(
                    'rounded-full border px-3 py-1 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    question === q
                      ? 'border-interactive bg-interactive/10 text-interactive-ink'
                      : 'border-border text-muted-foreground hover:border-ring/60 hover:text-foreground',
                  )}
                >
                  {q}
                </button>
              ))}
            </div>

            <div className="flex flex-col sm:flex-row sm:items-center gap-3 sm:justify-between pt-1">
              <p className="text-xs text-muted-foreground">
                {sameCase
                  ? 'Select two different judgments to compare.'
                  : !caseA || !caseB
                    ? 'Select two judgments to compare.'
                    : 'Leave the question blank for a full comparison, or ask about something specific.'}
              </p>
              <Button onClick={() => comparison.mutate()} disabled={!canCompare} loading={comparison.isPending} className="gap-2 shrink-0">
                <GitCompareArrows className="w-4 h-4" aria-hidden />
                Compare
              </Button>
            </div>
          </div>
        </div>
      )}

      {caseA && caseB && !sameCase && (
        detailAQuery.isError || detailBQuery.isError ? (
          <ErrorState
            variant="banner"
            description="The details of one of these judgments could not be loaded."
            onRetry={() => {
              if (detailAQuery.isError) detailAQuery.refetch()
              if (detailBQuery.isError) detailBQuery.refetch()
            }}
          />
        ) : (
          <MetadataTable a={detailA} b={detailB} />
        )
      )}

      {comparison.isPending && (
        <div className="legal-card flex items-start gap-3" role="status" aria-live="polite">
          <Loader2 className="w-4 h-4 mt-0.5 text-interactive-ink animate-spin shrink-0" />
          <div>
            <p className="text-sm font-medium text-foreground">Comparing judgments…</p>
            <p className="text-xs text-muted-foreground mt-0.5">
              Selecting the facts, issue, reasoning, decision and directions of each judgment, then
              writing a cited comparison. This usually takes 15–30 seconds.
            </p>
          </div>
        </div>
      )}

      {comparison.isError && (
        <ErrorState
          className="legal-card"
          title="The comparison didn’t finish"
          description={errorMessage(comparison.error)}
          onRetry={canCompare ? () => comparison.mutate() : undefined}
        />
      )}

      {comparison.data && (
        <div className="space-y-4">
          <div className="legal-card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                How are these judgments related?
              </h2>
              {comparison.data.sufficient_context && (
                <span
                  className="inline-flex items-center gap-1.5 rounded-full border border-verify-partial/40 bg-verify-partial/10 px-2.5 py-0.5 text-xs font-medium text-foreground"
                  title="Comparisons are not yet checked claim by claim. Confirm each point against the cited passages."
                >
                  <ShieldQuestion className="h-3.5 w-3.5 text-verify-partial" aria-hidden="true" />
                  Not verified
                </span>
              )}
            </div>
            {comparison.data.sufficient_context && (
              <p className="mb-3 text-xs text-muted-foreground">
                This written comparison has not been checked claim by claim. Confirm each point against the passages below.
              </p>
            )}
            {comparison.data.sufficient_context ? (
              <div className="prose prose-sm max-w-none prose-headings:font-sans prose-headings:font-semibold prose-headings:text-foreground prose-h3:text-base prose-h3:mt-5 first:prose-h3:mt-0 prose-p:text-foreground/90 prose-li:text-foreground/90">
                <ReactMarkdown {...SAFE_MARKDOWN}>{normalizeCitationMarkers(comparison.data.answer)}</ReactMarkdown>
              </div>
            ) : (
              <div className="flex items-start gap-2.5 rounded-lg bg-verify-partial/10 border border-verify-partial/30 p-3">
                <AlertTriangle className="w-4 h-4 mt-0.5 text-verify-partial shrink-0" aria-hidden />
                <p className="text-sm text-foreground">{comparison.data.answer}</p>
              </div>
            )}
          </div>

          {comparison.data.sufficient_context && (
            <EvidenceByTopic
              nameA={detailA ? displayCaseName(detailA.case_name) : 'Case A'}
              nameB={detailB ? displayCaseName(detailB.case_name) : 'Case B'}
              citationsA={citationsA}
              citationsB={citationsB}
            />
          )}
        </div>
      )}
    </div>
  )
}

const NOT_RECORDED = 'Not recorded'

type Cell = string[] | string | null | undefined

/** One value per line; nothing recorded -> "Not recorded" (never invented). */
function CellValue({ value }: { value: Cell }) {
  const items = (Array.isArray(value) ? value : value ? [value] : []).filter(Boolean)
  if (items.length === 0) return <span className="italic text-muted-foreground">{NOT_RECORDED}</span>
  if (items.length === 1) return <>{items[0]}</>
  return (
    <ul className="space-y-0.5">
      {items.map((v) => (
        <li key={v}>{v}</li>
      ))}
    </ul>
  )
}

function DirectionsValue({ c }: { c: LegalCase }) {
  const items = c.directions ?? []
  if (items.length === 0) return <span className="italic text-muted-foreground">{NOT_RECORDED}</span>
  const kind = c.directions_kind ?? 'directions'
  return (
    <details className="group">
      <summary className="cursor-pointer select-none rounded-sm text-foreground marker:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        {items.length} {kind} laid down
      </summary>
      <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs text-foreground/90">
        {items.map((d, i) => (
          <li key={i}>{d}</li>
        ))}
      </ol>
    </details>
  )
}

function MetadataTable({ a, b }: { a?: LegalCase; b?: LegalCase }) {
  if (!a || !b) {
    return <Skeleton className="h-[420px] rounded-xl" aria-label="Loading judgment details" />
  }
  const rows: { label: string; render: (c: LegalCase) => ReactNode }[] = [
    { label: 'Court', render: (c) => <CellValue value={courtLabel(c.court)} /> },
    { label: 'Year', render: (c) => <CellValue value={yearOf(c.judgment_date)} /> },
    { label: 'Bench', render: (c) => <CellValue value={judgeNames(c.judges)} /> },
    { label: 'Constitutional provisions', render: (c) => <CellValue value={c.constitutional_provisions} /> },
    { label: 'Statutes', render: (c) => <CellValue value={c.acts} /> },
    { label: 'Key provisions', render: (c) => <CellValue value={c.sections} /> },
    { label: 'Core issue', render: (c) => <CellValue value={c.core_issue} /> },
    { label: 'Decision', render: (c) => <CellValue value={c.outcome ?? c.decision_type} /> },
    { label: 'Guidelines / directions', render: (c) => <DirectionsValue c={c} /> },
  ]

  return (
    <section aria-label="Recorded details" className="rounded-xl border border-border bg-card">
      <div role="table" aria-label="Recorded details of both judgments" className="grid grid-cols-[minmax(92px,0.55fr)_1fr_1fr] text-sm">
        <div role="row" className="contents">
          <div role="columnheader" className="sticky top-0 z-sticky rounded-tl-xl px-3 sm:px-4 py-3 bg-muted border-b border-border text-xs font-medium text-muted-foreground self-stretch">
            <span className="sr-only">Detail</span>
          </div>
          {[a, b].map((c, i) => (
            <div key={c.case_id} role="columnheader" className={cn('sticky top-0 z-sticky px-3 sm:px-4 py-3 bg-muted border-b border-l border-border min-w-0', i === 1 && 'rounded-tr-xl')}>
              <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">Case {i === 0 ? 'A' : 'B'}</p>
              <Link to={`/cases/${c.case_id}`} className="font-semibold text-foreground hover:text-interactive-ink leading-snug line-clamp-2 break-words">
                {displayCaseName(c.case_name)}
              </Link>
            </div>
          ))}
        </div>
        {rows.map((r) => (
          <div key={r.label} role="row" className="contents">
            <div role="rowheader" className="px-3 sm:px-4 py-2.5 border-b border-border text-xs font-medium text-muted-foreground">{r.label}</div>
            {[a, b].map((c) => (
              <div key={c.case_id} role="cell" className="px-3 sm:px-4 py-2.5 border-b border-l border-border text-xs sm:text-sm break-words min-w-0 text-foreground">
                {r.render(c)}
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}

// The order the backend selects evidence in (compare_evidence.ASPECTS), then
// passages matched to the user's question. Anything else goes last, as sent.
const TOPIC_ORDER = ['facts', 'issue', 'reasoning', 'decision', 'directions', 'your question']
const TOPIC_LABEL: Record<string, string> = {
  facts: 'Facts',
  issue: 'Issue',
  reasoning: 'Reasoning',
  decision: 'Decision',
  directions: 'Directions',
  'your question': 'Your question',
  'title page': 'Title page',
}

/** Topic rows in backend order; citations keep their order within a topic. */
export function groupByTopic(a: Citation[], b: Citation[]) {
  const key = (c: Citation) => (c.selected_for ?? '').trim().toLowerCase() || 'other'
  const keys = [...new Set([...a, ...b].map(key))]
  const rank = (k: string) => {
    const i = TOPIC_ORDER.indexOf(k)
    return i === -1 ? TOPIC_ORDER.length + keys.indexOf(k) : i
  }
  return keys
    .sort((x, y) => rank(x) - rank(y))
    .map((k) => ({
      key: k,
      label: TOPIC_LABEL[k] ?? (k === 'other' ? 'Other passages' : k.charAt(0).toUpperCase() + k.slice(1)),
      a: a.filter((c) => key(c) === k),
      b: b.filter((c) => key(c) === k),
    }))
}

function EvidenceByTopic({
  nameA,
  nameB,
  citationsA,
  citationsB,
}: {
  nameA: string
  nameB: string
  citationsA: Citation[]
  citationsB: Citation[]
}) {
  const topics = groupByTopic(citationsA, citationsB)
  // Numbering follows each side's own list, as in the written comparison.
  const indexA = new Map(citationsA.map((c, i) => [c, i]))
  const indexB = new Map(citationsB.map((c, i) => [c, i]))
  if (topics.length === 0) {
    return (
      <EmptyState
        className="legal-card"
        title="No passages came back with this comparison"
        description="The written comparison above has no linked passages to show."
      />
    )
  }
  const none = (name: string, topic: string) => (
    <p className="text-xs italic text-muted-foreground py-2">No {topic.toLowerCase()} passage selected from {name}.</p>
  )
  return (
    <section aria-labelledby="evidence-heading" className="space-y-3">
      <div>
        <h2 id="evidence-heading" className="text-base font-semibold text-foreground">Evidence, topic by topic</h2>
        <p className="text-xs text-muted-foreground mt-0.5">
          The passages ChronoLegal selected from each judgment, lined up by what they were selected to show.
        </p>
      </div>
      <div className="rounded-xl border border-border bg-card">
        {/* Column headers stay visible while scrolling through long evidence. */}
        <div className="hidden lg:grid grid-cols-[120px_1fr_1fr] sticky top-0 z-sticky rounded-t-xl bg-muted border-b border-border">
          <div className="px-4 py-2.5 text-xs font-medium text-muted-foreground">Topic</div>
          {[nameA, nameB].map((n, i) => (
            <div key={i} className="px-4 py-2.5 border-l border-border min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">Case {i === 0 ? 'A' : 'B'}</p>
              <p className="text-sm font-semibold text-foreground truncate" title={n}>{n}</p>
            </div>
          ))}
        </div>
        {topics.map((t, ti) => (
          <div
            key={t.key}
            data-topic={t.key}
            className={cn('grid grid-cols-1 lg:grid-cols-[120px_1fr_1fr]', ti > 0 && 'border-t border-border')}
          >
            <h3 className="px-4 pt-3 lg:py-3 text-sm font-semibold text-foreground">{t.label}</h3>
            {([
              ['A', nameA, t.a, indexA],
              ['B', nameB, t.b, indexB],
            ] as const).map(([side, name, list, index]) => (
              <div key={side} className="px-4 py-3 lg:border-l border-border min-w-0 space-y-2">
                <p className="lg:hidden text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Case {side} · <span className="normal-case tracking-normal text-muted-foreground">{name}</span>
                </p>
                {list.length > 0
                  ? list.map((c) => <CitationCard key={c.chunk_id} citation={c} index={index.get(c) ?? 0} />)
                  : none(name, t.label)}
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  )
}
