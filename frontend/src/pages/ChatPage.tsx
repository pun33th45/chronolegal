import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import toast from 'react-hot-toast'
import {
  AlertTriangle,
  ArrowUp,
  BookOpen,
  Bot,
  CalendarClock,
  CheckCircle2,
  Columns2,
  FileText,
  GitBranch,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  Pin,
  PinOff,
  Globe,
  History,
  Loader2,
  Plus,
  Scale,
  Trash2,
  User,
  X,
} from 'lucide-react'
import { BASE_URL, casesApi, chatApi, refreshSession } from '@/services/api'
import { errorDetailText } from '@/lib/apiErrors'
import { useAuthStore } from '@/store/authStore'
import { cn } from '@/utils/cn'
import { TEMPORAL_EXAMPLES } from '@/features/temporal/TemporalAnswerView'
import { AssistantMessage } from '@/features/chat/AssistantMessage'
import { EvidencePanel } from '@/features/chat/EvidencePanel'
import type { EvidenceSelection } from '@/features/chat/AnswerContext'
import { Drawer } from '@/components/ui/Drawer'
import { TopBarActions } from '@/components/shell/TopBar'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { EmptyState } from '@/components/ui/EmptyState'
import type { Citation, LegalCaseSummary, TemporalAnswer, VerificationRecord } from '@/types'
import { displayCaseName } from '@/lib/caseMeta'
import { createSseParser } from '@/lib/sse'
import { CASE_STARTERS, chatHref, parseCaseScope, type CaseScope } from '@/lib/chatScope'

const HISTORY_HIDDEN_KEY = 'chronolegal-chat-history-hidden'
const EVIDENCE_PINNED_KEY = 'chronolegal-evidence-pinned'
function readFlag(key: string): boolean {
  try {
    return localStorage.getItem(key) === '1'
  } catch {
    return false
  }
}
function writeFlag(key: string, on: boolean) {
  try {
    localStorage.setItem(key, on ? '1' : '0')
  } catch {
    /* not remembered on this browser */
  }
}

const SUGGESTED = [
  'Explain Article 21 of the Indian Constitution.',
  'What is the doctrine of basic structure?',
  'Landmark cases on free speech in India.',
]

// Real pipeline stages, driven by actual backend signals (not fabricated):
// RAGPipeline.stream() emits SSE "status" events at the moment each stage
// starts — "understanding" (query rewrite), "retrieving" (LegalBERT + BM25
// search), "reranking" (cross-encoder + evidence check) and "generating"
// (only after the evidence gate passes and citations are sent).
// "verifying" follows generation: each claim of the answer is checked
// against the retrieved passages (claim-level evidence verification).
type PipelineStage = 'question' | 'retrieving' | 'reranking' | 'answering' | 'verifying' | null
const PIPELINE_STEPS: { key: Exclude<PipelineStage, null>; label: string }[] = [
  { key: 'question', label: 'Understanding question' },
  { key: 'retrieving', label: 'Finding relevant passages' },
  { key: 'reranking', label: 'Ranking & verifying sources' },
  { key: 'answering', label: 'Generating grounded answer' },
]
const STATUS_TO_STAGE: Record<string, Exclude<PipelineStage, null>> = {
  understanding: 'question',
  retrieving: 'retrieving',
  reranking: 'reranking',
  generating: 'answering',
  verifying: 'verifying',
}

export default function ChatPage() {
  const { conversationId } = useParams()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { accessToken } = useAuthStore()

  const [input, setInput] = useState(searchParams.get('q') || '')
  const [streamingText, setStreamingText] = useState('')
  const [streamingCitations, setStreamingCitations] = useState<Citation[]>([])
  const [streamingTemporal, setStreamingTemporal] = useState<TemporalAnswer | null>(null)
  const [streamingVerification, setStreamingVerification] = useState<VerificationRecord | null>(null)
  const [isStreaming, setIsStreaming] = useState(false)
  const [chatError, setChatError] = useState<string | null>(null)
  const [lastFailedMessage, setLastFailedMessage] = useState<string | null>(null)
  const [activeConvId, setActiveConvId] = useState<string | null>(conversationId || null)
  const [pipelineStage, setPipelineStage] = useState<PipelineStage>(null)
  const [convPendingDelete, setConvPendingDelete] = useState<{ id: string; title: string } | null>(null)
  const [isDeletingConv, setIsDeletingConv] = useState(false)
  // Echoed immediately on send so the user's own question never disappears
  // while the real backend round trip (query rewrite, retrieval, rerank,
  // Groq) is in flight — it's replaced by the persisted copy once
  // refetchConv() runs, not a substitute for real data.
  const [pendingUserMessage, setPendingUserMessage] = useState<string | null>(null)
  // The conversation-history panel has nowhere to go on a narrow screen
  // (it previously had no responsive behavior at all, squeezing the whole
  // chat into a cramped column) — below md it becomes a drawer instead.
  const [historyOpen, setHistoryOpen] = useState(false)
  // md+: the history column can be hidden to give the thread the full width.
  const [historyHidden, setHistoryHidden] = useState(() => readFlag(HISTORY_HIDDEN_KEY))
  // Evidence panel: which source of which answer is open. Closed until a
  // citation or claim is chosen; on desktop it slides over the thread's right
  // edge, or sits in a column of its own when pinned. Below lg: bottom sheet.
  const [evidence, setEvidence] = useState<EvidenceSelection | null>(null)
  const [evidencePaneOpen, setEvidencePaneOpen] = useState(true)
  const [evidencePinned, setEvidencePinned] = useState(() => readFlag(EVIDENCE_PINNED_KEY))
  const isDesktop = useMediaQuery('(min-width: 1024px)')
  // The chip or claim marker that opened the evidence, to return focus to when the
  // desktop pane closes (the mobile sheet is a Drawer and does this itself).
  const evidenceTrigger = useRef<HTMLElement | null>(null)
  // Desktop pane: focus moves into it when a source is opened (its Close button is then
  // the next Tab stop), and Escape inside it closes it and returns to the chip.
  const evidencePaneRef = useRef<HTMLElement | null>(null)
  const [paneFocusRequest, setPaneFocusRequest] = useState(0)
  const openEvidence = useCallback((sel: EvidenceSelection) => {
    const a = document.activeElement
    // A chip clicked while the pane already has focus (or a browser that does not focus
    // buttons on click) keeps the previous opener rather than recording the pane itself.
    if (a instanceof HTMLElement && a !== document.body && !evidencePaneRef.current?.contains(a)) evidenceTrigger.current = a
    setEvidence(sel)
    setEvidencePaneOpen(true)
    if (isDesktop) setPaneFocusRequest((n) => n + 1)
  }, [isDesktop])
  useEffect(() => {
    if (paneFocusRequest) evidencePaneRef.current?.focus({ preventScroll: true })
  }, [paneFocusRequest])
  const closeEvidencePane = useCallback(() => {
    setEvidencePaneOpen(false)
    const el = evidenceTrigger.current
    if (el?.isConnected) requestAnimationFrame(() => el.focus({ preventScroll: true }))
  }, [])
  const showEvidencePane = evidencePaneOpen && !!evidence
  function togglePinned() {
    const next = !evidencePinned
    setEvidencePinned(next)
    writeFlag(EVIDENCE_PINNED_KEY, next)
    // The pane remounts in its new place; keep focus inside it.
    setPaneFocusRequest((n) => n + 1)
  }
  const onEvidencePaneKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key !== 'Escape' || e.defaultPrevented) return
    // Handled here only: no outer handler (a dialog, the palette, the app shell) sees it.
    e.preventDefault()
    e.stopPropagation()
    closeEvidencePane()
  }, [closeEvidencePane])

  // Research scope comes from the URL (?case=<id>), which every navigation
  // below carries forward, so it survives refreshes, follow-up questions and
  // "New Research". Only the case id is used for retrieval; the judgment is
  // loaded first, and research stays disabled until it is confirmed.
  const parsedScope = useMemo(() => parseCaseScope(searchParams), [searchParams])
  const scope: CaseScope | null = parsedScope && 'id' in parsedScope ? parsedScope : null
  const scopeCase = useQuery({
    queryKey: ['case-summary', scope?.id],
    queryFn: () => casesApi.getSummary(scope!.id),
    enabled: !!scope,
    staleTime: 60_000,
    retry: (failures, err) => httpStatus(err) !== 404 && failures < 1,
  })
  const scopeError = scopeErrorMessage(parsedScope, scopeCase.data, scopeCase.error)
  const scopeStatus: 'global' | 'loading' | 'ready' | 'error' = !parsedScope
    ? 'global'
    : scopeError
      ? 'error'
      : scopeCase.data
        ? 'ready'
        : 'loading'
  const scopeName = scopeCase.data?.case_name ?? scope?.name ?? null
  const canAsk = scopeStatus === 'global' || scopeStatus === 'ready'
  // Guards against a double submit before the isStreaming re-render lands.
  const sendingRef = useRef(false)

  // RAG_REQUEST_TIMEOUT_MS: the backend's own real, measured round trip
  // (query rewrite -> embed -> Chroma retrieve -> rerank -> Groq generate)
  // is ~20-25s under normal conditions. This bounds the wait generously
  // above that rather than tuning it tightly, since the fetch() below
  // previously had no timeout at all -- if the backend ever stalls (e.g.
  // a stuck embedded-Chroma call), the UI would show "Searching legal
  // corpus..." forever with no way to recover short of a page reload.
  const RAG_REQUEST_TIMEOUT_MS = 90_000

  const bottomRef = useRef<HTMLDivElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const atBottomRef = useRef(true)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Conversations list
  const { data: conversations } = useQuery({
    queryKey: ['conversations'],
    queryFn: () => chatApi.getConversations(),
  })

  // Real indexed judgments for the starter cards (same cache entry as the dashboard).
  const recentCases = useQuery({
    queryKey: ['cases', 'recent'],
    queryFn: () => casesApi.list({ page_size: 5, sort_by: 'recent' }),
    staleTime: 30_000,
    retry: false,
    enabled: !parsedScope,
  })
  const starters = useMemo(() => {
    if (scope) {
      return [
        { icon: FileText, kind: 'Summary', text: CASE_STARTERS[0] },
        { icon: Scale, kind: 'Principles', text: CASE_STARTERS[1] },
        { icon: BookOpen, kind: 'Reasoning', text: CASE_STARTERS[2] },
        { icon: CalendarClock, kind: 'Temporal', text: TEMPORAL_EXAMPLES[0] },
      ]
    }
    const ready = (Array.isArray(recentCases.data) ? recentCases.data : []).filter((c) => c.is_embedded && c.chunk_count > 0)
    const [a, b] = ready
    const name = (c: LegalCaseSummary) => displayCaseName(c.case_name)
    return [
      { icon: BookOpen, kind: 'Factual', text: SUGGESTED[0] },
      { icon: CalendarClock, kind: 'Temporal', text: a ? `What is the chronological sequence of events in ${name(a)}?` : TEMPORAL_EXAMPLES[0] },
      { icon: Columns2, kind: 'Compare', text: a && b ? `How do ${name(a)} and ${name(b)} differ on compensation?` : SUGGESTED[2] },
      { icon: Scale, kind: 'Case-specific', text: b ? `Summarize the court’s decision in ${name(b)}.` : SUGGESTED[1] },
    ]
  }, [scope, recentCases.data])

  // Messages for active conversation
  const { data: activeConv, refetch: refetchConv } = useQuery({
    queryKey: ['conversation', activeConvId],
    queryFn: () => chatApi.getConversation(activeConvId!),
    enabled: !!activeConvId,
  })

  const messages = useMemo(() => activeConv?.messages || [], [activeConv])

  // Follow new content only while the reader is already at the bottom, so
  // reading the top of a long answer is never yanked away mid-stream.
  useEffect(() => {
    if (!messages.length && !streamingText && !pendingUserMessage) return
    if (atBottomRef.current) bottomRef.current?.scrollIntoView?.({ block: 'end' })
  }, [messages, streamingText, pendingUserMessage])
  // A different conversation starts with nothing selected in the evidence panel.
  useEffect(() => setEvidence(null), [activeConvId])

  // Auto-fill from URL param
  useEffect(() => {
    const q = searchParams.get('q')
    if (q && !activeConvId) {
      setInput(q)
      setTimeout(() => inputRef.current?.focus(), 100)
    }
  }, [searchParams, activeConvId])

  async function sendMessage(messageOverride?: string) {
    const userMessage = (messageOverride ?? input).trim()
    if (!userMessage || isStreaming || sendingRef.current || !canAsk) return
    sendingRef.current = true
    if (!messageOverride) setInput('')
    setIsStreaming(true)
    setStreamingText('')
    setStreamingCitations([])
    setStreamingTemporal(null)
    setStreamingVerification(null)
    setChatError(null)
    setLastFailedMessage(null)
    setPipelineStage('question')
    setPendingUserMessage(userMessage)

    const controller = new AbortController()
    // An inactivity limit, not a total one: it restarts whenever data
    // arrives, so a long answer that is still streaming is never cut off,
    // while a backend that stops responding is still abandoned.
    let timeoutId = setTimeout(() => controller.abort(), RAG_REQUEST_TIMEOUT_MS)
    const restartTimeout = () => {
      clearTimeout(timeoutId)
      timeoutId = setTimeout(() => controller.abort(), RAG_REQUEST_TIMEOUT_MS)
    }
    let sawAnyChunk = false

    try {
      const post = (token: string | null) =>
        fetch(`${BASE_URL}/chat/stream`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            conversation_id: activeConvId,
            message: userMessage,
            stream: true,
            top_k: 5,
            include_related_cases: true,
            filters: scope ? { case_id: scope.id } : undefined,
          }),
          signal: controller.signal,
        })

      let response = await post(accessToken)
      // An expired access token: renew the session once (shared with any
      // other request doing the same), then retry. This request uses fetch
      // for streaming, so the axios 401 interceptor does not cover it.
      if (response.status === 401) {
        const renewed = await refreshSession()
        if (!renewed) throw new Error('Your session has expired. Please sign in again.')
        response = await post(renewed)
      }

      if (!response.ok) {
        let detail = `Request failed (HTTP ${response.status})`
        try {
          const body = await response.json()
          detail = errorDetailText(body.detail) ?? detail
        } catch {
          // response body wasn't JSON; keep the generic status-based message
        }
        throw new Error(detail)
      }

      const reader = response.body!.getReader()
      // Buffers partial events and multibyte characters across reads (lib/sse.ts).
      const parser = createSseParser()
      let convId = activeConvId

      while (true) {
        const { done, value } = await reader.read()
        if (!done) restartTimeout()
        const payloads = done ? parser.end() : parser.push(value)

        for (const payload of payloads) {
          // JSON.parse is the only step allowed to fail silently here (a
          // genuinely malformed event) — chunk handling is deliberately
          // outside this try so a backend `type: "error"` chunk always
          // propagates to the outer catch instead of being mistaken for a
          // parse failure and swallowed.
          let chunk: {
            type?: string
            content?: string
            citations?: unknown
            conversation_id?: string
            error?: string
            temporal?: TemporalAnswer | null
            verification?: VerificationRecord | null
          }
          try {
            chunk = JSON.parse(payload)
          } catch {
            continue
          }
          sawAnyChunk = true
          if (chunk.type === 'status') {
            const stage = chunk.content ? STATUS_TO_STAGE[chunk.content] : undefined
            if (stage) setPipelineStage(stage)
          } else if (chunk.type === 'text') {
            setPipelineStage('answering')
            setStreamingText((prev) => prev + (chunk.content || ''))
          } else if (chunk.type === 'citation') {
            setPipelineStage('answering')
            setStreamingCitations((chunk.citations as typeof streamingCitations) || [])
          } else if (chunk.type === 'temporal') {
            setStreamingTemporal(chunk.temporal ?? null)
          } else if (chunk.type === 'verification') {
            setStreamingVerification(chunk.verification ?? null)
          } else if (chunk.type === 'done') {
            if (chunk.conversation_id) convId = chunk.conversation_id
          } else if (chunk.type === 'error') {
            throw new Error(chunk.error || 'The assistant reported an error generating a response.')
          }
        }
        if (done) break
      }

      const newConvId = convId && convId !== activeConvId ? convId : null
      if (newConvId) {
        setActiveConvId(newConvId)
        navigate(chatHref(newConvId, scope), { replace: true })
      }

      // The streamed answer stays on screen until the saved conversation
      // replaces it; refresh the sidebar list and the thread in parallel.
      // A new conversation is loaded under its own id: refetchConv() still
      // belongs to the previous (null) id and would request
      // /chat/conversations/null.
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['conversations'] }),
        newConvId
          ? qc
              .fetchQuery({ queryKey: ['conversation', newConvId], queryFn: () => chatApi.getConversation(newConvId) })
              .catch(() => undefined)
          : activeConvId
            ? refetchConv()
            : undefined,
      ])
    } catch (err) {
      const aborted = controller.signal.aborted
      const message = aborted && !sawAnyChunk
        ? "This is taking longer than expected and was cancelled. The backend may be under load — please try again."
        : aborted
          ? 'The answer stopped arriving and was cancelled. The backend may be under load — please try again.'
        : err instanceof Error
          ? err.message
          : 'Something went wrong while generating a response.'
      console.error('Chat request failed:', err)
      setChatError(message)
      setLastFailedMessage(userMessage)
    } finally {
      clearTimeout(timeoutId)
      sendingRef.current = false
      setIsStreaming(false)
      setStreamingText('')
      setStreamingCitations([])
      setStreamingTemporal(null)
      setStreamingVerification(null)
      setPipelineStage(null)
      setPendingUserMessage(null)
    }
  }

  // What the evidence panel shows: the selected answer's citations + record.
  const evidenceTarget = useMemo(() => {
    if (!evidence) return null
    const msg = messages.find((m) => m.id === evidence.messageId)
    const citations = msg?.citations ?? (evidence.messageId === 'streaming-answer' ? streamingCitations : [])
    const record = msg?.analysis?.verification ?? null
    return { rank: evidence.rank, claimIndex: evidence.claimIndex, citations, record }
  }, [evidence, messages, streamingCitations])

  async function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      await sendMessage()
    }
  }

  async function confirmDeleteConversation() {
    if (!convPendingDelete || isDeletingConv) return
    const { id } = convPendingDelete
    setIsDeletingConv(true)
    // Optimistic: it leaves every cached conversation list at once; the
    // server stays authoritative and a failure puts it back.
    await qc.cancelQueries({ queryKey: ['conversations'] })
    const snapshot = qc.getQueriesData({ queryKey: ['conversations'] })
    qc.setQueriesData<unknown>({ queryKey: ['conversations'] }, (old: unknown) =>
      Array.isArray(old) ? old.filter((c: { id?: string }) => c.id !== id) : old,
    )
    setConvPendingDelete(null)
    if (id === activeConvId) {
      setActiveConvId(null)
      navigate(chatHref(null, scope))
    }
    try {
      await chatApi.deleteConversation(id)
      qc.invalidateQueries({ queryKey: ['conversations'], refetchType: 'none' })
    } catch {
      for (const [key, data] of snapshot) qc.setQueryData(key, data)
      toast.error('Couldn’t delete the conversation. It has been restored — please try again.')
    } finally {
      setIsDeletingConv(false)
    }
  }

  return (
    <div className="flex h-full relative">
      {/* Mobile backdrop for the conversation-history drawer */}
      <AnimatePresence>
        {historyOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => setHistoryOpen(false)}
            className="fixed inset-0 z-30 bg-black/50 md:hidden"
          />
        )}
      </AnimatePresence>

      {/* Sidebar: conversation history */}
      <aside
        className={cn(
          'w-72 border-r border-border flex flex-col bg-card',
          'fixed inset-y-0 left-0 z-40 transition-transform duration-200 ease-out',
          'md:static md:z-auto md:w-64 md:translate-x-0 md:bg-surface-sunken/40',
          historyOpen ? 'translate-x-0' : '-translate-x-full',
          historyHidden && 'md:hidden',
        )}
        aria-label="Conversation history"
      >
        <div className="p-3 border-b border-border flex items-center gap-2">
          <button
            onClick={() => { setActiveConvId(null); navigate(chatHref(null, scope)); setHistoryOpen(false) }}
            title={scope ? 'New conversation about this judgment' : 'New conversation across all judgments'}
            className="flex-1 flex items-center justify-center gap-2 px-3 py-2 rounded-lg border border-border bg-card text-foreground text-sm font-medium shadow-sm hover:bg-accent transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Plus className="w-4 h-4" aria-hidden="true" />
            New Research
          </button>
          <button
            type="button"
            onClick={() => { setHistoryHidden(true); writeFlag(HISTORY_HIDDEN_KEY, true) }}
            aria-label="Hide conversation history"
            title="Hide history"
            className="hidden md:flex w-9 h-9 flex-shrink-0 rounded-lg items-center justify-center text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <PanelLeftClose className="w-4 h-4" aria-hidden="true" />
          </button>
          <button
            onClick={() => setHistoryOpen(false)}
            aria-label="Close conversation history"
            className="md:hidden w-9 h-9 flex-shrink-0 rounded-lg flex items-center justify-center text-muted-foreground hover:bg-accent"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
          {conversations && conversations.length > 0 ? (
            conversations.map((conv) => (
              <div
                key={conv.id}
                className={cn(
                  'group flex items-start gap-2.5 px-3 py-2.5 rounded-lg cursor-pointer text-sm transition-colors',
                  conv.id === activeConvId
                    ? 'bg-accent text-foreground'
                    : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
                )}
                onClick={() => {
                  setActiveConvId(conv.id)
                  navigate(`/chat/${conv.id}`)
                  setHistoryOpen(false)
                }}
              >
                <Bot className={cn('w-3.5 h-3.5 flex-shrink-0 mt-0.5', conv.id === activeConvId && 'text-interactive-ink')} />
                <div className="flex-1 min-w-0">
                  <p className="truncate text-xs font-medium">{conv.title}</p>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {relativeTime(conv.updated_at)}
                  </p>
                </div>
                <button
                  onClick={(e) => { e.stopPropagation(); setConvPendingDelete({ id: conv.id, title: conv.title }) }}
                  aria-label={`Delete conversation "${conv.title}"`}
                  className="opacity-0 group-hover:opacity-100 text-muted-foreground hover:text-destructive transition-opacity flex-shrink-0 mt-0.5"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            ))
          ) : (
            <EmptyState
              title="Start a legal research conversation."
              description="Ask a question and it appears here."
              className="py-10"
            />
          )}
        </div>
      </aside>

      <Modal
        open={!!convPendingDelete}
        onClose={() => { if (!isDeletingConv) setConvPendingDelete(null) }}
        title="Delete conversation?"
        description={convPendingDelete ? `"${convPendingDelete.title}" will be permanently deleted.` : undefined}
        size="sm"
      >
        <div className="flex justify-end gap-2 mt-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setConvPendingDelete(null)}
            disabled={isDeletingConv}
          >
            Cancel
          </Button>
          <Button
            variant="destructive"
            size="sm"
            onClick={confirmDeleteConversation}
            loading={isDeletingConv}
          >
            Delete
          </Button>
        </div>
      </Modal>

      {/* Chat main */}
      <div className="relative flex-1 flex flex-col min-w-0">
        {/* Phones: the conversation-history drawer opens from the top bar. */}
        <TopBarActions>
          <button
            type="button"
            onClick={() => setHistoryOpen(true)}
            aria-label="Open conversation history"
            className="flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:hidden"
          >
            <History className="h-[18px] w-[18px]" aria-hidden="true" />
          </button>
        </TopBarActions>

        {historyHidden && (
          <button
            type="button"
            onClick={() => { setHistoryHidden(false); writeFlag(HISTORY_HIDDEN_KEY, false) }}
            aria-label="Show conversation history"
            title="Show history"
            className="absolute left-3 top-2 z-sticky hidden h-8 w-8 items-center justify-center rounded-md border border-border bg-card text-muted-foreground shadow-sm transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring md:flex"
          >
            <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
        {isDesktop && !evidencePaneOpen && evidence && (
          <button
            type="button"
            onClick={() => setEvidencePaneOpen(true)}
            className="absolute right-3 top-2 z-sticky hidden items-center gap-1.5 rounded-md border border-border bg-card px-2 py-1 text-xs text-muted-foreground shadow-sm transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:inline-flex"
          >
            <PanelRightOpen className="h-3.5 w-3.5" aria-hidden="true" /> Evidence
          </button>
        )}
        <div className={cn(historyHidden && 'md:pl-12', isDesktop && !evidencePaneOpen && evidence && 'lg:pr-28')}>
          <ScopeBar
            status={scopeStatus}
            caseId={scope?.id ?? null}
            name={scopeName}
            error={scopeError}
            onRetry={() => scopeCase.refetch()}
            onExit={() => navigate(chatHref(activeConvId, null), { replace: true })}
          />
        </div>

        {/* Messages */}
        <div
          ref={scrollRef}
          onScroll={(e) => {
            const el = e.currentTarget
            atBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120
          }}
          className="flex-1 overflow-y-auto px-4 pb-8 pt-6 [scroll-padding-top:1.5rem] sm:px-6"
        >
          <div className="mx-auto max-w-3xl space-y-8">
          {!activeConvId && messages.length === 0 && !isStreaming && scopeStatus !== 'error' && (
            <div className="pt-2 text-center md:pt-8">
              <p className="eyebrow mb-2">Legal AI Research</p>
              <h2 className="mx-auto mb-2 max-w-lg text-balance font-serif text-2xl font-bold text-foreground md:text-3xl">
                {scope
                  ? scopeName ? `Research ${displayCaseName(scopeName)}` : 'Loading the selected judgment…'
                  : 'Ask about your case law'}
              </h2>
              <p className="mx-auto mb-8 max-w-md text-[15px] leading-relaxed text-muted-foreground">
                {scope
                  ? "I'll search only this judgment's indexed passages and give you a grounded, cited answer."
                  : 'Answers cite the judgment passages they rest on. Pick a starting point or write your own question.'}
              </p>
              <ul className="grid grid-cols-1 gap-3 text-left sm:grid-cols-2" aria-label="Research starters">
                {starters.map((s) => (
                  <li key={s.kind}>
                    <button
                      type="button"
                      disabled={!canAsk}
                      onClick={() => { setInput(s.text); inputRef.current?.focus() }}
                      className="card-lift flex h-full w-full flex-col gap-2 rounded-2xl border border-border bg-card p-4 text-left shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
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
          )}

          {messages.map((msg, i) => {
            // The question an answer responds to: the closest user message before it.
            const question = msg.role === 'assistant' ? messages.slice(0, i).reverse().find((m) => m.role === 'user')?.content : undefined
            const isLast = i === messages.length - 1
            return msg.role === 'user' ? (
              <UserBubble key={msg.id} content={msg.content} />
            ) : (
              <AssistantRow key={msg.id}>
                <AssistantMessage
                  message={msg}
                  question={question}
                  scopeName={scope ? scopeName : null}
                  selected={evidence}
                  onOpenEvidence={openEvidence}
                  onRegenerate={isLast && question && !isStreaming && canAsk ? () => sendMessage(question) : undefined}
                  onSuggest={(q) => { setInput(q); inputRef.current?.focus() }}
                />
              </AssistantRow>
            )
          })}

          {/* Echo the user's own question immediately — the real answer can
              take 15-45s (query rewrite + retrieval + rerank + Groq), and it
              previously vanished from view for that entire duration since
              the persisted copy only arrives after the full round trip. */}
          {pendingUserMessage && <UserBubble content={pendingUserMessage} />}

          {/* Streaming message: the same answer view, fed by the live stream */}
          {isStreaming && (
            <AssistantRow>
              {streamingText ? (
                <div className="space-y-2">
                  <PipelineIndicator stage={pipelineStage} collapsed />
                  <AssistantMessage
                    streaming={!streamingVerification}
                    evidencePending
                    showActions={false}
                    message={{
                      id: 'streaming-answer',
                      conversation_id: activeConvId ?? '',
                      role: 'assistant',
                      content: streamingVerification?.verified_answer ?? streamingText,
                      citations: streamingCitations,
                      token_count: null,
                      latency_ms: null,
                      created_at: '',
                      analysis: { temporal: streamingTemporal, verification: streamingVerification },
                    }}
                    scopeName={scope ? scopeName : null}
                    selected={evidence}
                    onOpenEvidence={openEvidence}
                  />
                </div>
              ) : (
                <PipelineIndicator stage={pipelineStage} />
              )}
            </AssistantRow>
          )}

          <div ref={bottomRef} />
          </div>
        </div>

        {/* Error state: the previous implementation only console.error'd
            here, so a real failure (backend down, timeout, Groq error)
            silently reset the input with no visible explanation. */}
        {chatError && (
          <div className="border-t border-destructive/30 bg-destructive/10 px-4 py-3">
            <div className="max-w-4xl mx-auto flex items-center justify-between gap-4">
              <p className="text-sm text-destructive">{chatError}</p>
              <div className="flex items-center gap-2 flex-shrink-0">
                {lastFailedMessage && (
                  <button
                    onClick={() => sendMessage(lastFailedMessage)}
                    className="text-xs font-medium text-destructive hover:underline"
                  >
                    Retry
                  </button>
                )}
                <button
                  onClick={() => setChatError(null)}
                  className="text-xs text-muted-foreground hover:text-foreground"
                >
                  Dismiss
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Input */}
        <div className="px-4 pb-3 pt-2 sm:px-6">
          <div className="mx-auto max-w-3xl">
            <div className="rounded-2xl border border-border bg-card p-2 shadow-md transition-[border-color,box-shadow] focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/20">
              <label htmlFor="chat-composer" className="sr-only">Your question</label>
              <textarea
                id="chat-composer"
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={!canAsk}
                placeholder={
                  scopeStatus === 'ready' && scopeName
                    ? `Ask about ${displayCaseName(scopeName)}…`
                    : scopeStatus === 'loading'
                      ? 'Loading the selected judgment…'
                      : scopeStatus === 'error'
                        ? 'Case-scoped research is unavailable — see the message above'
                        : 'Ask about a judgment, legal principle, statute, or reasoning...'
                }
                rows={2}
                className="block w-full resize-none bg-transparent px-2 py-1.5 text-[15px] text-foreground outline-none placeholder:text-muted-foreground max-h-40 overflow-y-auto"
                style={{ minHeight: '48px' }}
                onInput={(e) => {
                  const el = e.currentTarget
                  el.style.height = 'auto'
                  el.style.height = Math.min(el.scrollHeight, 160) + 'px'
                }}
              />
              <div className="flex items-center gap-2 px-1 pt-1">
                <span
                  className="inline-flex min-w-0 max-w-[65%] items-center gap-1.5 rounded-full border border-border bg-surface-sunken px-2.5 py-1 text-xs text-foreground"
                  title="Knowledge scope"
                >
                  {scope ? <FileText className="h-3.5 w-3.5 flex-shrink-0 text-interactive-ink" aria-hidden="true" /> : <Globe className="h-3.5 w-3.5 flex-shrink-0" aria-hidden="true" />}
                  <span className="sr-only">Knowledge scope: </span>
                  <span className="truncate">{scope ? (scopeName ? displayCaseName(scopeName) : 'Loading…') : 'All indexed judgments'}</span>
                </span>
                <span className={cn('ml-auto hidden text-[11px] text-muted-foreground', !(isDesktop && showEvidencePane && evidencePinned) && 'sm:inline')}>Enter to send · Shift+Enter for a new line</span>
                <button
                  type="button"
                  onClick={() => sendMessage()}
                  disabled={!input.trim() || isStreaming || !canAsk}
                  aria-label="Send question"
                  className="ml-auto flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card disabled:cursor-not-allowed disabled:opacity-40 sm:ml-0"
                >
                  {isStreaming ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <ArrowUp className="h-4 w-4" aria-hidden="true" />}
                </button>
              </div>
            </div>
            <p className="mt-1.5 text-center text-[11px] text-muted-foreground">
              Answers are grounded in your indexed judgments. Check the cited passages before relying on them.
            </p>
          </div>
        </div>

        {/* Evidence, unpinned: slides over the thread's right edge. */}
        {isDesktop && showEvidencePane && !evidencePinned && (
            <motion.aside
              key="evidence-float"
              ref={evidencePaneRef}
              aria-label="Evidence panel"
              tabIndex={-1}
              onKeyDown={onEvidencePaneKeyDown}
              initial={{ x: 24, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              transition={{ duration: 0.18, ease: 'easeOut' }}
              className="absolute inset-y-0 right-0 z-overlay flex w-[min(30rem,92%)] flex-col border-l border-border bg-card shadow-xl focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
            >
              <EvidencePanel target={evidenceTarget} onClose={closeEvidencePane} />
              <PinButton pinned={false} onClick={togglePinned} />
            </motion.aside>
          )}
      </div>

      {/* Evidence, pinned: a column of its own (lg+). Unpinned it floats (above); below lg it is a bottom sheet. */}
      {isDesktop ? (
        showEvidencePane && evidencePinned && (
          <aside
            ref={evidencePaneRef}
            aria-label="Evidence panel"
            tabIndex={-1}
            onKeyDown={onEvidencePaneKeyDown}
            className="relative hidden w-[38%] min-w-[22rem] max-w-[30rem] flex-shrink-0 border-l border-border bg-card focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring lg:flex lg:flex-col"
          >
            <EvidencePanel target={evidenceTarget} onClose={closeEvidencePane} />
            <PinButton pinned onClick={togglePinned} />
          </aside>
        )
      ) : (
        <Drawer open={!!evidence} onClose={() => setEvidence(null)} side="bottom" title="Evidence" description="The source passage behind the selected citation or claim">
          <EvidencePanel target={evidenceTarget} onClose={() => setEvidence(null)} className="-mx-5 -my-4 [&>div:first-child]:hidden" />
        </Drawer>
      )}
    </div>
  )
}

/** Keeps the evidence pane open as a column (pinned) or lets it float over the thread. */
function PinButton({ pinned, onClick }: { pinned: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={pinned}
      aria-label={pinned ? 'Unpin evidence panel' : 'Pin evidence panel open'}
      title={pinned ? 'Unpin' : 'Pin open'}
      className="absolute right-12 top-2.5 rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      {pinned ? <PinOff className="h-4 w-4" aria-hidden="true" /> : <Pin className="h-4 w-4" aria-hidden="true" />}
    </button>
  )
}

function PipelineIndicator({ stage, collapsed }: { stage: PipelineStage; collapsed?: boolean }) {
  const order = PIPELINE_STEPS.map((s) => s.key)
  const currentIdx = stage ? order.indexOf(stage) : 0

  // Once the answer starts streaming, the pipeline has necessarily completed
  // retrieval + reranking (citations are only emitted after that gate) — show
  // a small, subtle "done" strip instead of the full step-by-step indicator.
  if (collapsed) {
    if (stage === 'verifying') {
      return (
        <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground" aria-live="polite">
          <Loader2 className="w-3 h-3 text-interactive-ink animate-spin" />
          Checking each claim against the cited passages…
        </div>
      )
    }
    return (
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <CheckCircle2 className="w-3 h-3 text-verify-supported" />
        Sources found and verified
      </div>
    )
  }

  return (
    <div className="space-y-2" aria-live="polite">
      <p className="text-xs font-medium text-foreground">Researching your question…</p>
      <ol className="space-y-1.5">
        {PIPELINE_STEPS.map((step, i) => {
          const state = i < currentIdx ? 'done' : i === currentIdx ? 'active' : 'pending'
          return (
            <li key={step.key} className="flex items-center gap-2 text-xs">
              {state === 'done' && <CheckCircle2 className="w-3.5 h-3.5 text-verify-supported shrink-0" />}
              {state === 'active' && <Loader2 className="w-3.5 h-3.5 text-interactive-ink animate-spin shrink-0" />}
              {state === 'pending' && <span className="w-3.5 h-3.5 rounded-full border border-border shrink-0" />}
              <span
                className={cn(
                  state === 'pending' && 'text-muted-foreground',
                  state === 'active' && 'text-foreground font-medium',
                  state === 'done' && 'text-foreground/80',
                )}
              >
                {step.label}
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

function UserBubble({ content }: { content: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }} className="flex justify-end gap-3">
      <div className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-tr-sm border border-border bg-surface-sunken px-4 py-2.5 text-[15px] leading-relaxed text-foreground">
        {content}
      </div>
      <div className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-structure text-structure-foreground" aria-hidden="true">
        <User className="h-4 w-4" />
      </div>
    </motion.div>
  )
}

function AssistantRow({ children }: { children: React.ReactNode }) {
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }} className="flex gap-3">
      <div className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-surface-sunken ring-1 ring-border" aria-hidden="true">
        <Bot className="h-4 w-4 text-foreground" />
      </div>
      <div className="min-w-0 flex-1">{children}</div>
    </motion.div>
  )
}

function httpStatus(err: unknown): number | undefined {
  return (err as { response?: { status?: number } } | null)?.response?.status
}

/** Why case-scoped research can't run, or null when it can (or is loading). */
function scopeErrorMessage(
  parsed: ReturnType<typeof parseCaseScope>,
  data: LegalCaseSummary | undefined,
  error: unknown,
): string | null {
  if (!parsed) return null
  if ('invalid' in parsed) return 'This link does not name a valid judgment, so case-scoped research can’t start.'
  if (error) {
    return httpStatus(error) === 404
      ? 'This judgment could not be found. It may have been deleted.'
      : 'Couldn’t load the selected judgment. Check your connection and try again.'
  }
  if (data && data.chunk_count === 0) return 'This judgment has no indexed passages yet, so it can’t be researched in chat.'
  return null
}

/** Always-visible research scope: which judgment is being searched, or that
 * the whole indexed corpus is. */
function ScopeBar({
  status,
  caseId,
  name,
  error,
  onRetry,
  onExit,
}: {
  status: 'global' | 'loading' | 'ready' | 'error'
  caseId: string | null
  name: string | null
  error: string | null
  onRetry: () => void
  onExit: () => void
}) {
  if (status === 'global') {
    return (
      <div role="status" aria-label="Research scope" className="flex items-center gap-2 px-4 py-2 border-b border-border bg-muted/30 text-xs text-muted-foreground">
        <span className="uppercase tracking-wider font-semibold text-[10px] px-1.5 py-0.5 rounded bg-muted text-foreground/80 flex items-center gap-1">
          <Globe className="w-3 h-3" aria-hidden="true" />
          Global research
        </span>
        <span>Searching all indexed judgments</span>
      </div>
    )
  }
  if (status === 'error') {
    return (
      <div role="alert" aria-label="Research scope" className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 border-b border-destructive/30 bg-destructive/10 text-xs">
        <span className="flex items-center gap-2 text-destructive">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" aria-hidden="true" />
          <span>
            <span className="uppercase tracking-wider font-semibold text-[10px] mr-2">Case-scoped research unavailable</span>
            <span className="text-sm">{error}</span>
          </span>
        </span>
        <span className="flex items-center gap-3">
          {error?.startsWith('Couldn’t load') && (
            <button onClick={onRetry} className="font-medium text-destructive hover:underline">Retry</button>
          )}
          <button onClick={onExit} className="text-muted-foreground hover:text-foreground">Switch to global research</button>
        </span>
      </div>
    )
  }
  return (
    <div role="status" aria-label="Research scope" className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-4 py-2 border-b border-interactive/20 bg-interactive/[0.06] text-xs">
      <span className="flex items-center gap-2 text-interactive-ink min-w-0">
        <span className="uppercase tracking-wider font-semibold text-[10px] px-1.5 py-0.5 rounded bg-interactive/10 flex-shrink-0">
          Case-scoped research
        </span>
        {status === 'loading' ? (
          <span className="flex items-center gap-1.5 text-muted-foreground">
            <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
            Loading the selected judgment…
          </span>
        ) : (
          <span className="flex items-center gap-1.5 min-w-0">
            <span className="w-2 h-2 rounded-full bg-verify-supported flex-shrink-0" aria-hidden="true" />
            <span className="sr-only">Active:</span>
            <span className="text-sm font-medium text-foreground break-words">{name ? displayCaseName(name) : caseId}</span>
          </span>
        )}
      </span>
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1 flex-shrink-0">
        {caseId && (
          <Link to={`/cases/${encodeURIComponent(caseId)}`} className="flex items-center gap-1 text-muted-foreground hover:text-foreground">
            <FileText className="w-3.5 h-3.5" aria-hidden="true" />
            View judgment
          </Link>
        )}
        {caseId && (
          <Link to={`/cases/${encodeURIComponent(caseId)}?tab=events`} className="flex items-center gap-1 text-muted-foreground hover:text-foreground">
            <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
            Timeline &amp; graph
          </Link>
        )}
        <button onClick={onExit} className="text-muted-foreground hover:text-foreground flex items-center gap-1" title="Ask across all indexed judgments instead">
          <X className="w-3.5 h-3.5" aria-hidden="true" />
          Exit case research
        </button>
      </span>
    </div>
  )
}

function relativeTime(isoDate: string): string {
  const diffMs = Date.now() - new Date(isoDate).getTime()
  const mins = Math.round(diffMs / 60_000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins}m ago`
  const hours = Math.round(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days}d ago`
  return new Date(isoDate).toLocaleDateString()
}
