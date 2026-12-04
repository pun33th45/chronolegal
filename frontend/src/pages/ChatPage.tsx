import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion, AnimatePresence } from 'framer-motion'
import ReactMarkdown from 'react-markdown'
import { SAFE_MARKDOWN } from '@/lib/markdown'
import toast from 'react-hot-toast'
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronRight,
  Copy,
  FileText,
  Globe,
  History,
  Loader2,
  Plus,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  User,
  X,
} from 'lucide-react'
import { BASE_URL, casesApi, chatApi, feedbackApi, refreshSession } from '@/services/api'
import { errorDetailText } from '@/lib/apiErrors'
import { useAuthStore } from '@/store/authStore'
import { cn } from '@/utils/cn'
import { CitationCard } from '@/components/chat/CitationCard'
import { normalizeCitationMarkers } from '@/lib/citations'
import { VerificationPanel } from '@/components/chat/VerificationPanel'
import { TemporalAnswerView } from '@/features/temporal/TemporalAnswerView'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { EmptyState } from '@/components/ui/EmptyState'
import type { Citation, LegalCaseSummary, Message, TemporalAnswer, VerificationRecord } from '@/types'
import { displayCaseName } from '@/lib/caseMeta'
import { createSseParser } from '@/lib/sse'
import { CASE_STARTERS, chatHref, parseCaseScope, type CaseScope } from '@/lib/chatScope'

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
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Conversations list
  const { data: conversations } = useQuery({
    queryKey: ['conversations'],
    queryFn: () => chatApi.getConversations(),
  })

  // Messages for active conversation
  const { data: activeConv, refetch: refetchConv } = useQuery({
    queryKey: ['conversation', activeConvId],
    queryFn: () => chatApi.getConversation(activeConvId!),
    enabled: !!activeConvId,
  })

  const messages = useMemo(() => activeConv?.messages || [], [activeConv])

  // Scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamingText])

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
          'md:static md:z-auto md:w-64 md:translate-x-0',
          historyOpen ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="p-3 border-b border-border flex items-center gap-2">
          <button
            onClick={() => { setActiveConvId(null); navigate(chatHref(null, scope)); setHistoryOpen(false) }}
            title={scope ? 'New conversation about this judgment' : 'New conversation across all judgments'}
            className="flex-1 flex items-center justify-center gap-2 px-3 py-2.5 rounded-lg bg-primary text-primary-foreground text-sm font-medium hover:bg-primary/90 transition-colors"
          >
            <Plus className="w-4 h-4" />
            New Research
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
                <Bot className={cn('w-3.5 h-3.5 flex-shrink-0 mt-0.5', conv.id === activeConvId && 'text-primary')} />
                <div className="flex-1 min-w-0">
                  <p className="truncate text-xs font-medium">{conv.title}</p>
                  <p className="text-[11px] text-muted-foreground/80 mt-0.5">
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
      <div className="flex-1 flex flex-col min-w-0">
        {/* Mobile-only: open the conversation-history drawer */}
        <div className="md:hidden flex items-center gap-2 px-3 py-2 border-b border-border">
          <button
            onClick={() => setHistoryOpen(true)}
            aria-label="Open conversation history"
            className="w-8 h-8 rounded-lg flex items-center justify-center text-muted-foreground hover:bg-accent"
          >
            <History className="w-4 h-4" />
          </button>
          <span className="text-sm font-medium text-foreground truncate">
            {activeConv?.title || 'Legal AI Chat'}
          </span>
        </div>

        <ScopeBar
          status={scopeStatus}
          caseId={scope?.id ?? null}
          name={scopeName}
          error={scopeError}
          onRetry={() => scopeCase.refetch()}
          onExit={() => navigate(chatHref(activeConvId, null), { replace: true })}
        />

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {!activeConvId && messages.length === 0 && !isStreaming && scopeStatus !== 'error' && (
            <div className="flex flex-col items-center justify-center h-full text-center">
              <div className="w-14 h-14 rounded-xl bg-accent flex items-center justify-center mb-5">
                <Bot className="w-6 h-6 text-primary" />
              </div>
              <p className="text-xs font-semibold text-primary uppercase tracking-wider mb-2">
                Legal AI Research
              </p>
              <h2 className="font-serif text-xl font-bold text-foreground mb-2 max-w-md text-balance">
                {scope
                  ? scopeName ? `Research ${displayCaseName(scopeName)}` : 'Loading the selected judgment…'
                  : 'Search across your indexed judgments'}
              </h2>
              <p className="text-muted-foreground mb-8 max-w-sm text-[15px] leading-relaxed">
                {scope
                  ? "I'll search only this judgment's indexed passages and give you a grounded, cited answer."
                  : 'Receive answers grounded in retrieved evidence from your legal knowledge base, with citations to the source judgments.'}
              </p>
              <p className="text-xs font-semibold text-muted-foreground uppercase tracking-wider mb-3">
                Research Starters
              </p>
              <div className="space-y-2 w-full max-w-md">
                {(scope ? CASE_STARTERS : SUGGESTED).map((p) => (
                  <button
                    key={p}
                    disabled={!canAsk}
                    onClick={() => setInput(p)}
                    className="w-full flex items-center gap-2 text-left px-4 py-3 rounded-lg border border-border hover:border-primary/40 hover:bg-accent/40 text-sm text-foreground/90 transition-all group"
                  >
                    <span className="flex-1">{p}</span>
                    <ChevronRight className="w-3.5 h-3.5 text-muted-foreground group-hover:text-primary group-hover:translate-x-0.5 transition-all flex-shrink-0" />
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg, i) => (
            <ChatMessage
              key={msg.id}
              message={msg}
              // The question an answer responds to: the closest user message before it.
              question={msg.role === 'assistant' ? messages.slice(0, i).reverse().find((m) => m.role === 'user')?.content : undefined}
            />
          ))}

          {/* Echo the user's own question immediately — the real answer can
              take 15-45s (query rewrite + retrieval + rerank + Groq), and it
              previously vanished from view for that entire duration since
              the persisted copy only arrives after the full round trip. */}
          {pendingUserMessage && (
            <ChatMessage
              message={{
                id: 'pending-user-message',
                conversation_id: activeConvId ?? '',
                role: 'user',
                content: pendingUserMessage,
                citations: null,
                token_count: null,
                latency_ms: null,
                created_at: new Date().toISOString(),
              }}
            />
          )}

          {/* Streaming message */}
          {isStreaming && (
            <div className="flex gap-4">
              <div className="w-8 h-8 rounded-full bg-primary/20 flex items-center justify-center flex-shrink-0">
                <Bot className="w-4 h-4 text-primary" />
              </div>
              <div className="flex-1">
                {streamingText ? (
                  <div className="space-y-2">
                    <PipelineIndicator stage={pipelineStage} collapsed />
                    <div className="legal-prose">
                      <ReactMarkdown {...SAFE_MARKDOWN}>
                        {normalizeCitationMarkers(streamingVerification?.verified_answer ?? streamingText)}
                      </ReactMarkdown>
                      {!streamingVerification && <span className="typing-cursor" />}
                    </div>
                  </div>
                ) : (
                  <PipelineIndicator stage={pipelineStage} />
                )}
                {streamingVerification && <div className="mt-2"><VerificationPanel record={streamingVerification} /></div>}
                {streamingTemporal && <TemporalCard answer={streamingTemporal} />}
                {streamingCitations.length > 0 && (
                  <CitationList citations={streamingCitations} />
                )}
              </div>
            </div>
          )}

          <div ref={bottomRef} />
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
        <div className="border-t border-border p-4">
          <div className="max-w-4xl mx-auto">
            <div className="flex items-center gap-1.5 mb-1.5 px-1 text-[11px] text-muted-foreground">
              <span className="font-medium">Knowledge scope:</span>
              <span className={cn(scope && 'text-primary font-medium')}>
                {scope ? `Case — ${scopeName ? displayCaseName(scopeName) : 'loading…'}` : 'All indexed judgments'}
              </span>
            </div>
            <div className="flex gap-3 items-end rounded-xl border border-border bg-card p-3 focus-within:border-primary/50 focus-within:ring-1 focus-within:ring-primary/30 transition-colors">
              <textarea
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
                rows={1}
                className="flex-1 bg-transparent resize-none outline-none text-sm text-foreground placeholder:text-muted-foreground max-h-40 overflow-y-auto"
                style={{ minHeight: '24px' }}
                onInput={(e) => {
                  const el = e.currentTarget
                  el.style.height = 'auto'
                  el.style.height = Math.min(el.scrollHeight, 160) + 'px'
                }}
              />
              <button
                onClick={() => sendMessage()}
                disabled={!input.trim() || isStreaming || !canAsk}
                aria-label="Send question"
                className="w-8 h-8 rounded-lg bg-primary flex items-center justify-center text-primary-foreground hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed transition-colors flex-shrink-0"
              >
                {isStreaming ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
              </button>
            </div>
            <p className="text-xs text-muted-foreground text-center mt-2">
              Enter to send, Shift+Enter for a new line. Answers grounded in the ChronoLegal corpus — always verify with official sources.
            </p>
          </div>
        </div>
      </div>
    </div>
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
          <Loader2 className="w-3 h-3 text-primary animate-spin" />
          Checking each claim against the cited passages…
        </div>
      )
    }
    return (
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <CheckCircle2 className="w-3 h-3 text-primary" />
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
              {state === 'done' && <CheckCircle2 className="w-3.5 h-3.5 text-primary shrink-0" />}
              {state === 'active' && <Loader2 className="w-3.5 h-3.5 text-primary animate-spin shrink-0" />}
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

function ChatMessage({ message, question }: { message: Message; question?: string }) {
  const isUser = message.role === 'user'
  const [feedback, setFeedback] = useState<'up' | 'down' | null>(null)
  const [copied, setCopied] = useState(false)

  async function copyContent() {
    await navigator.clipboard.writeText(message.content)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  async function submitFeedback(type: 'up' | 'down') {
    const previous = feedback
    setFeedback(type)
    try {
      await feedbackApi.submit({
        // The research question this answer responds to (the feedback's
        // `query`), not the answer text itself.
        query: question ?? message.content,
        message_id: message.id,
        is_helpful: type === 'up',
      })
    } catch {
      setFeedback(previous)
      toast.error('Your feedback could not be saved. Please try again.')
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className={cn('flex gap-4', isUser && 'flex-row-reverse')}
    >
      <div className={cn(
        'w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0',
        isUser ? 'bg-primary/20' : 'bg-primary/20',
      )}>
        {isUser ? (
          <User className="w-4 h-4 text-primary" />
        ) : (
          <Bot className="w-4 h-4 text-primary" />
        )}
      </div>

      <div className={cn('flex-1 max-w-3xl', isUser && 'flex flex-col items-end')}>
        {isUser ? (
          <div className="bg-primary/10 border border-primary/20 rounded-2xl rounded-tr-sm px-4 py-3 text-sm">
            {message.content}
          </div>
        ) : (
          <div className="space-y-3">
            <p className="text-[10px] font-semibold text-muted-foreground uppercase tracking-wider">
              Answer
            </p>
            <div className="legal-prose">
              <ReactMarkdown {...SAFE_MARKDOWN}>
                {normalizeCitationMarkers(message.content)}
              </ReactMarkdown>
            </div>

            {message.analysis?.verification && <VerificationPanel record={message.analysis.verification} />}
            {message.analysis?.temporal && <TemporalCard answer={message.analysis.temporal} />}

            {message.citations && message.citations.length > 0 && (
              <CitationList citations={message.citations} />
            )}

            <div className="flex items-center gap-2 mt-2">
              <button
                onClick={copyContent}
                className="text-xs text-muted-foreground hover:text-foreground flex items-center gap-1 transition-colors"
              >
                <Copy className="w-3 h-3" />
                {copied ? 'Copied!' : 'Copy'}
              </button>
              <button
                onClick={() => submitFeedback('up')}
                aria-label="Helpful answer"
                aria-pressed={feedback === 'up'}
                title="Helpful"
                className={cn(
                  'text-xs text-muted-foreground hover:text-foreground flex items-center gap-1 transition-colors',
                  feedback === 'up' && 'text-primary',
                )}
              >
                <ThumbsUp className="w-3 h-3" />
              </button>
              <button
                onClick={() => submitFeedback('down')}
                aria-label="Unhelpful answer"
                aria-pressed={feedback === 'down'}
                title="Not helpful"
                className={cn(
                  'text-xs text-muted-foreground hover:text-foreground flex items-center gap-1 transition-colors',
                  feedback === 'down' && 'text-destructive',
                )}
              >
                <ThumbsDown className="w-3 h-3" />
              </button>
              {message.latency_ms && (
                <span className="text-xs text-muted-foreground ml-auto">
                  {message.latency_ms}ms
                </span>
              )}
            </div>
          </div>
        )}
      </div>
    </motion.div>
  )
}

/** Graph-based temporal reasoning behind a temporal question's answer. */
function TemporalCard({ answer }: { answer: TemporalAnswer }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-2 rounded-lg border border-border bg-card/60 text-xs">
      <button onClick={() => setOpen((o) => !o)} className="w-full flex flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 text-left" aria-expanded={open}>
        <span className="font-medium">Temporal reasoning used</span>
        <span className="text-muted-foreground">
          {answer.intent.kind} · {answer.events.length} event(s) · {answer.status.replace(/_/g, ' ')}
        </span>
        {answer.case_id && (
          <Link
            to={`/cases/${answer.case_id}?tab=events`}
            onClick={(e) => e.stopPropagation()}
            className="ml-auto text-primary hover:underline"
          >
            Open event graph
          </Link>
        )}
      </button>
      {open && (
        <div className="border-t border-border px-3 py-2">
          <TemporalAnswerView answer={answer} compact />
        </div>
      )}
    </div>
  )
}

function CitationList({ citations }: { citations: Citation[] }) {
  const [expanded, setExpanded] = useState(false)
  const shown = expanded ? citations : citations.slice(0, 3)

  return (
    <div className="mt-3">
      <p className="text-xs font-medium text-muted-foreground mb-2">
        Sources ({citations.length})
      </p>
      <div className="space-y-2">
        {shown.map((c, i) => (
          <motion.div
            key={c.chunk_id}
            initial={{ opacity: 0, x: -8 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: i * 0.05 }}
          >
            <CitationCard citation={c} index={i} />
          </motion.div>
        ))}
      </div>
      {citations.length > 3 && (
        <button
          onClick={() => setExpanded(!expanded)}
          className="text-xs text-primary hover:underline mt-2 flex items-center gap-1"
        >
          {expanded ? 'Show less' : `Show ${citations.length - 3} more`}
          <ChevronRight className={cn('w-3 h-3 transition-transform', expanded && 'rotate-90')} />
        </button>
      )}
    </div>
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
    <div role="status" aria-label="Research scope" className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-4 py-2 border-b border-primary/20 bg-primary/5 text-xs">
      <span className="flex items-center gap-2 text-primary min-w-0">
        <span className="uppercase tracking-wider font-semibold text-[10px] px-1.5 py-0.5 rounded bg-primary/15 flex-shrink-0">
          Case-scoped research
        </span>
        {status === 'loading' ? (
          <span className="flex items-center gap-1.5 text-muted-foreground">
            <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
            Loading the selected judgment…
          </span>
        ) : (
          <span className="flex items-center gap-1.5 min-w-0">
            <span className="w-2 h-2 rounded-full bg-emerald-500 flex-shrink-0" aria-hidden="true" />
            <span className="sr-only">Active:</span>
            <span className="text-sm font-medium text-foreground break-words">{name ? displayCaseName(name) : caseId}</span>
          </span>
        )}
      </span>
      <span className="flex items-center gap-3 flex-shrink-0">
        {caseId && (
          <Link to={`/cases/${encodeURIComponent(caseId)}`} className="flex items-center gap-1 text-muted-foreground hover:text-foreground">
            <FileText className="w-3.5 h-3.5" aria-hidden="true" />
            View judgment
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
