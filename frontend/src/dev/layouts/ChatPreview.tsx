import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'framer-motion'
import {
  ArrowUp,
  BookOpen,
  Bot,
  CalendarClock,
  Columns2,
  FileText,
  Globe,
  PanelLeftClose,
  PanelLeftOpen,
  Pin,
  PinOff,
  Scale,
  User,
} from 'lucide-react'
import { casesApi, chatApi } from '@/services/api'
import { AssistantMessage } from '@/features/chat/AssistantMessage'
import { EvidencePanel } from '@/features/chat/EvidencePanel'
import type { EvidenceSelection } from '@/features/chat/AnswerContext'
import { Drawer } from '@/components/ui/Drawer'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { displayCaseName, relativeTime } from '@/lib/caseMeta'
import { parseCaseScope } from '@/lib/chatScope'
import { cn } from '@/utils/cn'
import { useShellRouting } from '@/components/shell/ShellContext'

const PIN_KEY = 'chronolegal-evidence-pinned'

function readPinned() {
  try {
    return localStorage.getItem(PIN_KEY) === '1'
  } catch {
    return false
  }
}

/**
 * Chat layout preview: history in a collapsible left panel, the thread full
 * width, evidence in a right drawer that opens from a citation or claim (and
 * can be pinned). It shows saved conversations only; sending hands the
 * question to the real chat page, pre-filled, without asking the model.
 */
export default function ChatPreview() {
  const { conversationId } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { href } = useShellRouting()
  const desktop = useMediaQuery('(min-width: 1024px)')
  const scope = useMemo(() => {
    const s = parseCaseScope(params)
    return s && !('invalid' in s) ? s : null
  }, [params])

  const [historyOpen, setHistoryOpen] = useState(true)
  const [evidence, setEvidence] = useState<EvidenceSelection | null>(null)
  const [pinned, setPinned] = useState(readPinned)
  const [input, setInput] = useState('')
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const paneRef = useRef<HTMLElement>(null)
  const trigger = useRef<HTMLElement | null>(null)

  const conversations = useQuery({ queryKey: ['conversations'], queryFn: () => chatApi.getConversations(), staleTime: 30_000 })
  const conversation = useQuery({
    queryKey: ['conversation', conversationId],
    queryFn: () => chatApi.getConversation(conversationId!),
    enabled: !!conversationId,
    staleTime: 30_000,
  })
  const recent = useQuery({ queryKey: ['cases', 'recent'], queryFn: () => casesApi.list({ page_size: 5, sort_by: 'recent' }), staleTime: 30_000 })
  const messages = useMemo(() => conversation.data?.messages ?? [], [conversation.data])

  useEffect(() => setEvidence(null), [conversationId])

  const openEvidence = useCallback((sel: EvidenceSelection) => {
    const a = document.activeElement
    if (a instanceof HTMLElement && !paneRef.current?.contains(a)) trigger.current = a
    setEvidence(sel)
    requestAnimationFrame(() => paneRef.current?.focus({ preventScroll: true }))
  }, [])
  const closeEvidence = useCallback(() => {
    setEvidence(null)
    trigger.current?.focus({ preventScroll: true })
  }, [])
  function togglePin() {
    const next = !pinned
    setPinned(next)
    try {
      localStorage.setItem(PIN_KEY, next ? '1' : '0')
    } catch {
      /* not remembered */
    }
  }

  const target = useMemo(() => {
    if (!evidence) return null
    const msg = messages.find((m) => m.id === evidence.messageId)
    return { rank: evidence.rank, claimIndex: evidence.claimIndex, citations: msg?.citations ?? [], record: msg?.analysis?.verification ?? null }
  }, [evidence, messages])

  // Starters: one per kind of question; the temporal and case ones name a real indexed judgment.
  const ready = (recent.data ?? []).filter((c) => c.is_embedded && c.chunk_count > 0)
  const a = ready[0]
  const b = ready[1]
  const starters = [
    { icon: BookOpen, kind: 'Factual', text: 'What safeguards must police follow when arresting a person?' },
    {
      icon: CalendarClock,
      kind: 'Temporal',
      text: a ? `What is the chronological sequence of events in ${displayCaseName(a.case_name)}?` : 'What is the chronological sequence of events?',
    },
    {
      icon: Columns2,
      kind: 'Compare',
      text: a && b ? `How do ${displayCaseName(a.case_name)} and ${displayCaseName(b.case_name)} differ on compensation?` : 'How do two judgments differ on compensation?',
    },
    { icon: Scale, kind: 'Case-specific', text: b ? `Summarize the court’s decision in ${displayCaseName(b.case_name)}.` : 'Summarize the court’s decision.' },
  ]

  function send() {
    const q = input.trim()
    if (!q) return
    // Hand over to the real chat page with the question filled in; nothing is sent here.
    const p = new URLSearchParams({ q })
    if (scope) {
      p.set('case', scope.id)
      if (scope.name) p.set('name', scope.name)
    }
    navigate(`/chat?${p.toString()}`)
  }

  const history = (conversations.data ?? [])
    .filter((c) => c.message_count > 0)
    .sort((x, y) => y.updated_at.localeCompare(x.updated_at))
  const showPane = desktop && !!evidence

  return (
    <div className="flex min-h-0 flex-1" style={{ height: 'calc(100dvh - 3.5rem - var(--shell-bottom, 0px))' }}>
      {/* History */}
      {desktop && historyOpen && (
        <aside aria-label="Conversation history" className="flex w-64 flex-shrink-0 flex-col border-r border-border bg-surface-sunken/40">
          <div className="flex items-center justify-between px-3 py-3">
            <h2 className="eyebrow">History</h2>
            <button
              type="button"
              onClick={() => setHistoryOpen(false)}
              aria-label="Hide history"
              className="rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <ul className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
            {history.map((c) => {
              const active = c.id === conversationId
              return (
                <li key={c.id}>
                  <Link
                    to={href(`/chat/${c.id}`)}
                    aria-current={active ? 'page' : undefined}
                    className={cn(
                      'block rounded-lg px-2.5 py-2 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                      active ? 'bg-card font-medium text-foreground shadow-sm ring-1 ring-border' : 'text-foreground/85 hover:bg-accent',
                    )}
                  >
                    <span className="block truncate">{c.title || 'Research thread'}</span>
                    <span className="block text-xs text-muted-foreground">{relativeTime(c.updated_at)}</span>
                  </Link>
                </li>
              )
            })}
            {!conversations.isLoading && history.length === 0 && <li className="px-2.5 py-2 text-sm text-muted-foreground">No conversations yet.</li>}
          </ul>
        </aside>
      )}

      {/* Thread + composer */}
      <div className="relative flex min-w-0 flex-1 flex-col">
        {desktop && !historyOpen && (
          <button
            type="button"
            onClick={() => setHistoryOpen(true)}
            aria-label="Show history"
            className="absolute left-3 top-3 z-10 rounded-md border border-border bg-card p-1.5 text-muted-foreground shadow-sm hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
          </button>
        )}

        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-6 md:px-6">
            {!conversationId ? (
              <div className="pt-4 md:pt-10">
                <h1 className="text-center font-serif text-2xl font-semibold text-foreground md:text-3xl">Ask about your case law</h1>
                <p className="mx-auto mt-2 max-w-lg text-center text-sm text-muted-foreground">
                  Answers cite the judgment passages they rest on. Pick a starting point or write your own question.
                </p>
                <ul className="mt-8 grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {starters.map((s) => (
                    <li key={s.kind}>
                      <button
                        type="button"
                        onClick={() => {
                          setInput(s.text)
                          inputRef.current?.focus()
                        }}
                        className="card-lift group flex h-full w-full flex-col gap-2 rounded-2xl border border-border bg-card p-4 text-left shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        <span className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-interactive-ink">
                          <s.icon className="h-3.5 w-3.5" aria-hidden="true" /> {s.kind}
                        </span>
                        <span className="text-sm leading-snug text-foreground">{s.text}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : conversation.isLoading ? (
              <div className="space-y-4" role="status" aria-label="Loading conversation">
                <div className="ml-auto h-10 w-2/3 animate-pulse rounded-2xl bg-surface-sunken" />
                <div className="h-48 animate-pulse rounded-2xl bg-surface-sunken" />
              </div>
            ) : (
              <>
                <h1 className="sr-only">{conversation.data?.title || 'Research thread'}</h1>
                {messages.map((msg, i) => {
                  const question = msg.role === 'assistant' ? messages.slice(0, i).reverse().find((m) => m.role === 'user')?.content : undefined
                  return msg.role === 'user' ? (
                    <div key={msg.id} className="flex justify-end gap-3">
                      <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-sm border border-border bg-surface-sunken px-4 py-2.5 text-[15px] leading-relaxed text-foreground">
                        {msg.content}
                      </div>
                      <div className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-structure text-structure-foreground" aria-hidden="true">
                        <User className="h-4 w-4" />
                      </div>
                    </div>
                  ) : (
                    <div key={msg.id} className="flex gap-3">
                      <div className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-surface-sunken ring-1 ring-border" aria-hidden="true">
                        <Bot className="h-4 w-4 text-foreground" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <AssistantMessage
                          message={msg}
                          question={question}
                          scopeName={scope?.name ?? null}
                          selected={evidence}
                          onOpenEvidence={openEvidence}
                          onSuggest={(q) => {
                            setInput(q)
                            inputRef.current?.focus()
                          }}
                        />
                      </div>
                    </div>
                  )
                })}
              </>
            )}
          </div>
        </div>

        {/* Composer */}
        <div className="px-4 pb-4 pt-2 md:px-6">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              send()
            }}
            className="mx-auto w-full max-w-3xl rounded-2xl border border-border bg-card p-2 shadow-md focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/20"
          >
            <label htmlFor="preview-composer" className="sr-only">Your question</label>
            <textarea
              id="preview-composer"
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  send()
                }
              }}
              rows={2}
              placeholder="Ask a legal question…"
              className="block w-full resize-none bg-transparent px-2 py-1.5 text-[15px] text-foreground placeholder:text-muted-foreground focus:outline-none"
            />
            <div className="flex items-center gap-2 px-1 pt-1">
              <span className="inline-flex max-w-[60%] items-center gap-1.5 truncate rounded-full border border-border bg-surface-sunken px-2.5 py-1 text-xs text-foreground">
                {scope ? <FileText className="h-3.5 w-3.5 flex-shrink-0" aria-hidden="true" /> : <Globe className="h-3.5 w-3.5 flex-shrink-0" aria-hidden="true" />}
                <span className="truncate">{scope ? scope.name || 'This judgment' : 'All judgments'}</span>
              </span>
              <span className="ml-auto hidden text-[11px] text-muted-foreground sm:inline">Enter to send · Shift+Enter for a new line</span>
              <button
                type="submit"
                disabled={!input.trim()}
                aria-label="Send question"
                className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:opacity-40"
              >
                <ArrowUp className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </form>
          <p className="mx-auto mt-1.5 max-w-3xl text-center text-[11px] text-muted-foreground">
            Answers can be wrong. Check the cited passages before relying on them.
          </p>
        </div>

        {/* Unpinned evidence floats over the thread's right edge. */}
        <AnimatePresence>
          {showPane && !pinned && (
            <motion.aside
              key="evidence-float"
              ref={paneRef}
              tabIndex={-1}
              aria-label="Evidence"
              onKeyDown={(e) => e.key === 'Escape' && closeEvidence()}
              initial={{ x: 24, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 24, opacity: 0 }}
              transition={{ duration: 0.18 }}
              className="absolute inset-y-0 right-0 z-overlay flex w-[min(440px,90%)] flex-col border-l border-border bg-card shadow-xl focus:outline-none"
            >
              <PinButton pinned={pinned} onClick={togglePin} />
              <EvidencePanel target={target} onClose={closeEvidence} className="min-h-0 flex-1" />
            </motion.aside>
          )}
        </AnimatePresence>
      </div>

      {/* Pinned evidence is a column of its own. */}
      {showPane && pinned && (
        <aside
          ref={paneRef}
          tabIndex={-1}
          aria-label="Evidence"
          onKeyDown={(e) => e.key === 'Escape' && closeEvidence()}
          className="relative flex w-[420px] flex-shrink-0 flex-col border-l border-border bg-card focus:outline-none"
        >
          <PinButton pinned={pinned} onClick={togglePin} />
          <EvidencePanel target={target} onClose={closeEvidence} className="min-h-0 flex-1" />
        </aside>
      )}

      {!desktop && (
        <Drawer open={!!evidence} onClose={() => setEvidence(null)} side="bottom" title="Evidence" description="The source passage behind the selected citation or claim">
          <EvidencePanel target={target} onClose={() => setEvidence(null)} className="-mx-5 -my-4 [&>div:first-child]:hidden" />
        </Drawer>
      )}
    </div>
  )
}

function PinButton({ pinned, onClick }: { pinned: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={pinned}
      aria-label={pinned ? 'Unpin evidence panel' : 'Pin evidence panel open'}
      title={pinned ? 'Unpin' : 'Pin open'}
      className="absolute right-12 top-3 z-10 rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {pinned ? <PinOff className="h-4 w-4" aria-hidden="true" /> : <Pin className="h-4 w-4" aria-hidden="true" />}
    </button>
  )
}
