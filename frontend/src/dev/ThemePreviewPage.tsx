/**
 * DEV ONLY — /dev/themes. Renders the app's real components in each candidate
 * palette (light + dark) so one can be chosen before any token changes ship.
 * Never part of a production build: App only imports this behind
 * `import.meta.env.DEV`, so Vite drops it from `vite build`.
 *
 * Data: the captured Rudul Sah v. State of Bihar fixtures the tests use (a real
 * saved answer, its verification record and the extracted event graph). Nothing
 * on this page calls the API.
 */
import { createRef, useEffect, useMemo, useRef, useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { LayoutGroup } from 'framer-motion'
import { ArrowRight, Check, Info, Search, X } from 'lucide-react'
import Sidebar from '@/components/layout/Sidebar'
import { SearchHero } from '@/components/dashboard/SearchHero'
import { KnowledgeBaseCard } from '@/components/dashboard/KnowledgeBaseCard'
import { JudgmentCard } from '@/pages/KnowledgeBasePage'
import { Button } from '@/components/ui/Button'
import { Badge } from '@/components/ui/Badge'
import { Input } from '@/components/ui/Input'
import { AssistantMessage } from '@/features/chat/AssistantMessage'
import type { EvidenceSelection } from '@/features/chat/AnswerContext'
import { GraphView } from '@/features/temporal/GraphView'
import { CATEGORIES, CATEGORY_BG, categoryOf, type EventCategory } from '@/features/temporal/eventModel'
import type { CaseStats, Citation, LegalCaseSummary, LegalEvent, Message, TemporalRelation, VerificationRecord } from '@/types'
import { cn } from '@/lib/utils'
import verification from '@/features/temporal/__fixtures__/rudul_verification.json'
import graph from '@/features/temporal/__fixtures__/rudul_graph.json'
import './palettes.css'

const PALETTES = [
  { key: 'a', name: 'A · Midnight & Brass', note: 'Recommended: keeps the brass brand, adds navy structure and a teal secondary.' },
  { key: 'b', name: 'B · Oxford & Burgundy', note: 'Traditional legal feel: Oxford blue structure, burgundy primary, blue links.' },
  { key: 'c', name: 'C · Slate & Emerald', note: 'Modern product feel: slate structure, emerald primary, indigo secondary.' },
] as const
type Mode = 'light' | 'dark'

// ── Fixture data (captured from the app; see file header) ────────────────────
const record = verification as unknown as VerificationRecord
const events = (graph as unknown as { events: LegalEvent[] }).events
const relations = (graph as unknown as { relations: TemporalRelation[] }).relations
const judgmentDate = events.find((e) => e.event_type === 'JUDGMENT_DELIVERED')?.event_date ?? null

/** Citations 1–3 of the saved answer, rebuilt from the verifier's own document references. */
const citations: Citation[] = (() => {
  const byDoc = new Map<number, Citation>()
  for (const c of record.claims as unknown as Array<{ document_reference?: { doc_number: number; case_id: string; case_name: string; chunk_id: string } | null; supporting_passage?: string; closest_passage?: string; claim_type?: string }>) {
    const ref = c.document_reference
    if (!ref || byDoc.has(ref.doc_number) || c.claim_type === 'derived') continue
    byDoc.set(ref.doc_number, {
      rank: ref.doc_number, case_id: ref.case_id, case_name: ref.case_name, chunk_id: ref.chunk_id,
      content: c.supporting_passage || c.closest_passage || '', similarity_score: 0, page_number: null,
      court: 'Supreme Court of India', date: judgmentDate, acts: null,
    })
  }
  return [...byDoc.values()].sort((a, b) => a.rank - b.rank)
})()

const answer: Message = {
  id: 'fixture-rudul', conversation_id: 'fixture', role: 'assistant', content: record.verified_answer ?? '',
  citations, token_count: null, latency_ms: null, created_at: (verification as { verified_at?: string }).verified_at ?? '',
  analysis: { verification: record, temporal: null },
}

const caseId = citations[0]?.case_id ?? 'fixture'
const judgment: LegalCaseSummary = {
  id: caseId, case_id: caseId, case_name: citations[0]?.case_name ?? '', court: 'Supreme Court of India', judges: null,
  judgment_date: judgmentDate, acts: null, decision_type: null, summary: null, citation_count: 0,
  chunk_count: FIXTURE_PASSAGES(), is_embedded: true, source_file: null, created_at: (graph as { generated_at: string }).generated_at, can_delete: true,
}
/** Highest passage index the fixtures reference + 1: a lower bound, labelled as such on the page. */
function FIXTURE_PASSAGES() {
  const idx = events.map((e) => e.source_passage?.chunk_index ?? 0)
  return Math.max(0, ...idx) + 1
}

const stats: CaseStats = {
  total_judgments: 1, courts: 1, earliest_judgment_date: judgmentDate, latest_judgment_date: judgmentDate,
  last_indexed_at: null, total_passages: judgment.chunk_count,
}

const eventCounts = events.reduce((m, e) => m.set(categoryOf(e.event_type), (m.get(categoryOf(e.event_type)) ?? 0) + 1), new Map<EventCategory, number>())

// ── Live contrast read-out (computed from the panel's resolved tokens) ──────
function hslToRgb(triplet: string): [number, number, number] | null {
  const m = triplet.trim().match(/^([\d.]+)\s+([\d.]+)%\s+([\d.]+)%$/)
  if (!m) return null
  const h = +m[1] / 360, s = +m[2] / 100, l = +m[3] / 100
  const f = (n: number) => {
    const k = (n + h * 12) % 12
    return l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))
  }
  return [f(0), f(8), f(4)]
}
function luminance([r, g, b]: [number, number, number]) {
  const c = (v: number) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
  return 0.2126 * c(r) + 0.7152 * c(g) + 0.0722 * c(b)
}
const PAIRS: [string, string, number][] = [
  ['foreground', 'background', 4.5], ['muted-foreground', 'card', 4.5], ['primary-foreground', 'primary', 4.5],
  ['primary-ink', 'card', 4.5], ['interactive-ink', 'card', 4.5], ['interactive-foreground', 'interactive', 4.5],
  ['structure-foreground', 'structure', 4.5], ['structure-muted', 'structure', 4.5], ['ring', 'card', 3],
  ['structure-ring', 'structure', 3], ['input', 'background', 3], ['verify-supported', 'card', 4.5],
  ['verify-partial', 'card', 4.5], ['verify-unsupported', 'card', 4.5], ['verify-unknown', 'card', 4.5],
]
function ContrastTable({ host }: { host: React.RefObject<HTMLDivElement | null> }) {
  const [rows, setRows] = useState<{ pair: string; ratio: number; need: number }[]>([])
  useEffect(() => {
    if (!host.current) return
    const cs = getComputedStyle(host.current)
    setRows(PAIRS.flatMap(([a, b, need]) => {
      const A = hslToRgb(cs.getPropertyValue(`--${a}`)), B = hslToRgb(cs.getPropertyValue(`--${b}`))
      if (!A || !B) return []
      const [hi, lo] = [luminance(A), luminance(B)].sort((x, y) => y - x)
      return [{ pair: `${a} on ${b}`, ratio: (hi + 0.05) / (lo + 0.05), need }]
    }))
  }, [host])
  return (
    <table className="w-full text-xs">
      <caption className="sr-only">Contrast of key token pairs</caption>
      <tbody>
        {rows.map((r) => (
          <tr key={r.pair} className="border-b border-border last:border-0">
            <td className="py-1 pr-2 font-mono text-muted-foreground">{r.pair}</td>
            <td className="py-1 text-right tabular-nums text-foreground">{r.ratio.toFixed(2)}:1</td>
            <td className="py-1 pl-2 text-right">
              {r.ratio >= r.need
                ? <span className="inline-flex items-center gap-1 text-verify-supported"><Check className="h-3 w-3" aria-hidden />AA</span>
                : <span className="inline-flex items-center gap-1 text-verify-unsupported"><X className="h-3 w-3" aria-hidden />fail</span>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// ── Proposed usage of the new roles (applied to components in step 2) ───────
const v = (t: string, a?: number) => (a === undefined ? `hsl(var(--${t}))` : `hsl(var(--${t}) / ${a})`)
function RoleStrip() {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm">Primary CTA</Button>
        <button type="button" className="inline-flex h-8 items-center rounded-lg px-3 text-sm font-medium" style={{ background: v('interactive'), color: v('interactive-foreground') }}>
          Secondary action
        </button>
        <Button size="sm" variant="secondary">Neutral</Button>
        <Button size="sm" variant="ghost">Ghost</Button>
        <a href="#roles" onClick={(e) => e.preventDefault()} className="text-sm font-medium underline-offset-4 hover:underline" style={{ color: v('interactive-ink') }}>
          Link text <ArrowRight className="inline h-3.5 w-3.5" aria-hidden />
        </a>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-foreground">
          <span className="h-2 w-2 rounded-full bg-verify-supported" aria-hidden /> Indexed
        </span>
        <span className="rounded-full border px-2.5 py-1 font-medium" style={{ borderColor: v('interactive', 0.5), background: v('interactive', 0.1), color: v('interactive-ink') }}>
          Selected chip
        </span>
        <span className="rounded-full border border-border px-2.5 py-1 text-foreground">Neutral chip</span>
        <span className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-medium" style={{ background: v('interactive', 0.1), color: v('interactive-ink') }}>
          <Info className="h-3 w-3" aria-hidden /> Info
        </span>
        <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">Eyebrow label</span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          {/* Shown in its focused state: the ring is the secondary accent. */}
          <input aria-label="Focused input example" readOnly value="Focus ring" className="h-9 w-full rounded-lg border bg-card pl-9 pr-3 text-sm text-foreground"
            style={{ borderColor: v('ring'), boxShadow: `0 0 0 3px ${v('ring', 0.25)}` }} />
        </div>
        <div className="flex gap-3" aria-label="Elevation levels">
          {(['background', 'card', 'popover'] as const).map((s, i) => (
            <div key={s} className="flex h-12 w-24 items-end rounded-xl border border-border p-1.5 text-[10px] text-muted-foreground"
              style={{ background: v(s), boxShadow: i === 0 ? 'none' : i === 1 ? 'var(--shadow-md)' : 'var(--shadow-lg)' }}>
              {s === 'background' ? 'App bg' : s === 'card' ? 'Card' : 'Popover'}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">{title}</h3>
      {children}
    </section>
  )
}

function Panel({ palette, mode, compact }: { palette: (typeof PALETTES)[number]; mode: Mode; compact: boolean }) {
  const host = useRef<HTMLDivElement>(null)
  const [sel, setSel] = useState<EvidenceSelection | null>(null)
  const svgRef = useMemo(() => createRef<SVGSVGElement>(), [])
  const empty = useMemo(() => new Set<string>(), [])
  const id = `${palette.key}-${mode}`
  return (
    <div
      ref={host}
      id={`panel-${id}`}
      data-palette={palette.key}
      data-testid={`panel-${id}`}
      className={cn(mode === 'dark' && 'dark', 'w-[880px] shrink-0 overflow-hidden rounded-2xl border border-black/10 bg-background text-foreground')}
      style={{ colorScheme: mode }}
    >
      <div className="flex items-baseline justify-between gap-3 border-b border-border bg-card px-5 py-3">
        <h2 className="text-sm font-semibold">{palette.name} <span className="font-normal text-muted-foreground">· {mode}</span></h2>
        <p className="truncate text-xs text-muted-foreground">{palette.note}</p>
      </div>
      <MemoryRouter initialEntries={['/dashboard']}>
        <LayoutGroup id={id}>
          <div className="flex">
            {/* Sidebar: the real component, on the structure colour. */}
            <div className="pv-structure flex h-[640px] shrink-0">
              <Sidebar open={false} onClose={() => {}} mobile={false} collapsed={false} onToggleCollapsed={() => {}} />
            </div>
            <div className="min-w-0 flex-1 space-y-5 p-5">
              <Section title="Dashboard search card">
                <SearchHero scopeHint={null} courts={['Supreme Court of India']} />
              </Section>
              <Section title="Stat card (fixture: 1 judgment)">
                <KnowledgeBaseCard stats={stats} loading={false} failed={false} onRetry={() => {}} />
              </Section>
            </div>
          </div>
          {/* Full panel width: the row's side-by-side layout keys off the viewport (xl), as on the Library page. */}
          <div className="border-t border-border p-5">
            <Section title="Library row">
              <JudgmentCard caseData={judgment} onDelete={() => {}} />
            </Section>
          </div>
          {!compact && (
            <div className="space-y-6 border-t border-border p-5">
              <Section title="Proposed colour roles (applied to components in step 2)">
                <RoleStrip />
              </Section>
              <Section title="Buttons, badges, input (current components)">
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm">Primary</Button>
                  <Button size="sm" variant="secondary">Secondary</Button>
                  <Button size="sm" variant="ghost">Ghost</Button>
                  <Button size="sm" variant="destructive">Destructive</Button>
                  <Badge variant="success">Supported</Badge>
                  <Badge variant="warning">Partial</Badge>
                  <Badge variant="danger">Unsupported</Badge>
                  <Badge variant="secondary">Neutral</Badge>
                  <div className="w-56"><Input aria-label="Example input" placeholder="Search judgments" /></div>
                </div>
              </Section>
              <Section title="Chat answer with citations and verification (saved answer, fixture)">
                <div className="rounded-2xl border border-border bg-card p-4 shadow-sm">
                  <AssistantMessage message={answer} question="How long was it between the acquittal and the release from jail?" scopeName={null}
                    selected={sel} onOpenEvidence={setSel} showActions={false} />
                </div>
              </Section>
              <Section title="Event graph and category legend (19 extracted events, fixture)">
                <div className="flex flex-wrap gap-1.5" aria-label="Event categories">
                  {CATEGORIES.filter((c) => eventCounts.get(c.key)).map((c) => (
                    <span key={c.key} className="inline-flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground">
                      <span className={cn('h-2.5 w-2.5 rounded-full', CATEGORY_BG[c.key])} aria-hidden />
                      {c.label}
                      <span className="tabular-nums">{eventCounts.get(c.key)}</span>
                    </span>
                  ))}
                </div>
                <GraphView events={events} relations={relations} selectedId={null} onSelect={() => {}} isDimmed={() => false}
                  highlighted={null} conflictIds={empty} svgRef={svgRef} />
              </Section>
              <Section title="Contrast (live, from this panel's tokens)">
                <ContrastTable host={host} />
              </Section>
            </div>
          )}
        </LayoutGroup>
      </MemoryRouter>
    </div>
  )
}

export default function ThemePreviewPage() {
  const params = new URLSearchParams(window.location.search)
  const only = params.get('only') // e.g. "a-light"
  const compact = params.has('compact')

  // Light/dark is set per panel; keep the page root light so a stored dark
  // theme cannot leak `dark:` styles into the light panels.
  useEffect(() => {
    const root = document.documentElement
    const was = root.classList.contains('dark')
    root.classList.remove('dark')
    root.style.colorScheme = 'light'
    document.title = 'Theme preview (dev) · ChronoLegal'
    return () => { if (was) root.classList.add('dark') }
  }, [])

  const panels = PALETTES.flatMap((p) => (['light', 'dark'] as const).map((m) => ({ p, m })))
    .filter(({ p, m }) => !only || only === `${p.key}-${m}`)

  return (
    <div className="min-h-screen bg-[#d9dbe0] p-6 text-[#111]">
      <header className="mb-5 max-w-4xl space-y-1">
        <h1 className="text-xl font-semibold">Theme preview: dev only</h1>
        <p className="text-sm text-[#333]">
          Real app components in three candidate palettes. Data comes from the captured Rudul Sah v. State of Bihar fixtures (a saved answer, its verification and
          the event graph). The library row's passage count is the highest passage the fixtures reference, a lower bound. Query: <code>?only=a-light</code>, <code>?compact</code>.
        </p>
      </header>
      <div className={cn('flex gap-6', only ? '' : 'flex-wrap')}>
        {panels.map(({ p, m }) => <Panel key={`${p.key}-${m}`} palette={p} mode={m} compact={compact} />)}
      </div>
    </div>
  )
}
