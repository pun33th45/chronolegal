import axios, { AxiosError, type AxiosInstance, type InternalAxiosRequestConfig } from 'axios'
import { useAuthStore } from '@/store/authStore'
import { withCitationRanks } from '@/lib/citations'
import type {
  CaseStats,
  AdminStats,
  AnalyticsDashboard,
  AnalyticsInsights,
  CaseChunk,
  CasePassage,
  ChatRequest,
  CompareResponse,
  ChatResponse,
  Conversation,
  LegalCase,
  LegalCaseSummary,
  LegalEntities,
  SearchResponse,
  SimilarCaseResult,
  SummaryResponse,
  SummaryType,
  TimelineEvent,
  TimelineResult,
  TokenResponse,
  User,
  ChunkVector,
  RetrievalResult,
  IndexInfo,
  LegalEvent,
  TemporalAnswer,
  TemporalContradiction,
  TemporalGraph,
  VerificationRecord,
} from '@/types'

// VITE_API_URL is the backend's public origin (e.g. the Render service URL);
// "/api/v1" is appended unless already present. VITE_API_BASE_URL is the
// older name still passed by the Docker/CI build path. The localhost default
// is gated on DEV so it can never be baked into a production bundle — the
// production build itself fails without one of these set (vite.config.ts).
function resolveApiBaseUrl(): string {
  const configured = (import.meta.env.VITE_API_URL || import.meta.env.VITE_API_BASE_URL || '')
    .trim()
    .replace(/\/+$/, '')
  if (!configured) return import.meta.env.DEV ? 'http://localhost:8000/api/v1' : '/api/v1'
  return configured.endsWith('/api/v1') ? configured : `${configured}/api/v1`
}

export const BASE_URL = resolveApiBaseUrl()

const api: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  timeout: 120_000,
  headers: { 'Content-Type': 'application/json' },
})

// Request interceptor: attach token
api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// One refresh at a time. The backend rotates refresh tokens (the old one is
// revoked on first use), so when several requests get a 401 together — e.g.
// a page loading four sections after the access token expired — they must
// share a single /auth/refresh call. Separate calls each sent the same token;
// all but the first were rejected and the user was logged out.
let refreshInFlight: Promise<string | null> | null = null

// Every tab shares one saved session (localStorage), but each tab keeps its
// own copy in memory. Each refresh token works once, so a tab must use the
// newest saved token, and a 401 may only mean that another tab rotated the
// token a moment earlier: adopt that tab's tokens instead of signing out.
export const OTHER_TAB_GRACE_MS = 500

async function reloadSavedSession(): Promise<void> {
  await useAuthStore.persist?.rehydrate()
}

/** The saved access token if another tab has replaced `usedRefreshToken`. */
async function tokenFromAnotherTab(usedRefreshToken: string): Promise<string | null> {
  for (const wait of [0, OTHER_TAB_GRACE_MS]) {
    if (wait) await new Promise((resolve) => setTimeout(resolve, wait))
    await reloadSavedSession()
    const { refreshToken, accessToken } = useAuthStore.getState()
    if (!refreshToken) return null // signed out elsewhere
    if (refreshToken !== usedRefreshToken && accessToken) return accessToken
  }
  return null
}

/** Exchange the stored refresh token for a new access token (shared by
 *  concurrent callers). Resolves to the new access token, or null after
 *  logging the user out when the session cannot be renewed. */
export function refreshSession(): Promise<string | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      await reloadSavedSession()
      const { refreshToken, logout, setTokens } = useAuthStore.getState()
      if (!refreshToken) {
        logout()
        return null
      }
      try {
        const res = await axios.post(`${BASE_URL}/auth/refresh`, { refresh_token: refreshToken })
        const { access_token, refresh_token: new_refresh, user } = res.data as TokenResponse
        setTokens(access_token, new_refresh, user)
        return access_token
      } catch (err) {
        // 503: the server's session store is briefly unavailable, and the
        // refresh token was not used. Keep the session; the next request
        // tries again.
        if (axios.isAxiosError(err) && err.response?.status === 503) return null
        const adopted = await tokenFromAnotherTab(refreshToken)
        if (adopted) return adopted
        useAuthStore.getState().logout()
        return null
      }
    })().finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

// Response interceptor: handle 401 → refresh or logout
api.interceptors.response.use(
  (r) => r,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean }
    if (error.response?.status === 401 && originalRequest && !originalRequest._retry) {
      originalRequest._retry = true
      const accessToken = await refreshSession()
      if (accessToken) {
        originalRequest.headers.Authorization = `Bearer ${accessToken}`
        return api(originalRequest)
      }
    }
    return Promise.reject(error)
  },
)

// ─── Auth ────────────────────────────────────────────────────────────────────
export const authApi = {
  register: (data: { email: string; username: string; password: string; full_name?: string }) =>
    api.post<User>('/auth/register', data).then((r) => r.data),

  login: (email: string, password: string) =>
    api.post<TokenResponse>('/auth/login', { email, password }).then((r) => r.data),

  refresh: (refresh_token: string) =>
    api.post<TokenResponse>('/auth/refresh', { refresh_token }).then((r) => r.data),

  /** Revoke the refresh token on the server, so it cannot be used after sign-out. */
  logout: (refresh_token: string) => api.post('/auth/logout', { refresh_token }),

  me: () => api.get<User>('/auth/me').then((r) => r.data),

  // Ends every other session; the response carries fresh tokens for this one.
  changePassword: (current_password: string, new_password: string) =>
    api.post<TokenResponse>('/auth/change-password', { current_password, new_password }).then((r) => r.data),

  providers: () =>
    api.get<{ password: boolean; google: boolean }>('/auth/providers').then((r) => r.data),

  // Google sign-in starts with a full-page navigation to the backend (which
  // redirects to Google), so this is a URL rather than an XHR call.
  // return_to brings the browser back to this site (Vercel or localhost);
  // the backend only honours its own allow-listed frontends.
  googleSignInUrl: `${BASE_URL}/auth/google?return_to=${encodeURIComponent(window.location.origin)}`,

  googleExchange: (code: string) =>
    api.post<TokenResponse>('/auth/google/exchange', { code }).then((r) => r.data),

  googleLink: (link_code: string, password: string) =>
    api.post<TokenResponse>('/auth/google/link', { link_code, password }).then((r) => r.data),
}

// ─── Chat ─────────────────────────────────────────────────────────────────────
export const chatApi = {
  send: (data: ChatRequest) =>
    api.post<ChatResponse>('/chat/', data).then((r) => r.data),

  getConversations: (page = 1, page_size = 20) =>
    api.get<Conversation[]>('/chat/conversations', { params: { page, page_size } }).then((r) => r.data),

  getConversation: (id: string) =>
    api
      .get<Conversation>(`/chat/conversations/${id}`)
      .then((r) => (r.data.messages ? { ...r.data, messages: r.data.messages.map(withCitationRanks) } : r.data)),

  updateConversation: (id: string, data: { title?: string; is_archived?: boolean }) =>
    api.patch<Conversation>(`/chat/conversations/${id}`, data).then((r) => r.data),

  deleteConversation: (id: string) =>
    api.delete(`/chat/conversations/${id}`),

  streamUrl: () => `${BASE_URL}/chat/stream`,
}

// ─── Search ───────────────────────────────────────────────────────────────────
export const searchApi = {
  search: (data: {
    query: string
    top_k?: number
    search_type?: string
    filters?: Record<string, unknown>
  }) => api.post<SearchResponse>('/search/', data).then((r) => r.data),

  suggestions: (q: string, limit = 5) =>
    api.get<string[]>('/search/suggestions', { params: { q, limit } }).then((r) => r.data),

  filters: () =>
    api
      .get<{ courts: string[]; judges: string[]; acts: string[]; decision_types: string[] }>(
        '/search/filters',
      )
      .then((r) => r.data),
}

// ─── Cases ────────────────────────────────────────────────────────────────────
export const casesApi = {
  list: (params?: Record<string, unknown>) =>
    api.get<LegalCaseSummary[]>('/cases/', { params }).then((r) => r.data),

  count: (params?: Record<string, unknown>) =>
    api.get<{ total: number }>('/cases/count', { params }).then((r) => r.data.total),

  /** Corpus overview for the dashboard (one fast query). */
  stats: () => api.get<CaseStats>('/cases/stats').then((r) => r.data),

  get: (caseId: string) =>
    api.get<LegalCase>(`/cases/${caseId}`).then((r) => r.data),

  getChunks: (caseId: string, page = 1, page_size = 20, q?: string) =>
    api
      .get<CaseChunk[]>(`/cases/${caseId}/chunks`, { params: { page, page_size, q: q || undefined } })
      .then((r) => r.data),

  countChunks: (caseId: string, q?: string) =>
    api
      .get<{ total: number }>(`/cases/${caseId}/chunks/count`, { params: { q: q || undefined } })
      .then((r) => r.data.total),

  /** Case metadata without the full judgment text. */
  getSummary: (caseId: string) =>
    api.get<LegalCaseSummary>(`/cases/${caseId}/summary`).then((r) => r.data),

  /** One passage's stored embedding (read-only). */
  getVector: (caseId: string, chunkIndex: number) =>
    api.get<ChunkVector>(`/cases/${caseId}/chunks/${chunkIndex}/vector`).then((r) => r.data),

  /** Passages the real case-scoped retrieval returns for a question. */
  retrieve: (caseId: string, question: string, top_k = 5) =>
    api.post<RetrievalResult>(`/cases/${caseId}/retrieve`, { question, top_k }).then((r) => r.data),

  indexInfo: () => api.get<IndexInfo>('/cases/index-info').then((r) => r.data),

  /** The original uploaded file (404 when none was kept). */
  getFile: (caseId: string) =>
    api.get<Blob>(`/cases/${caseId}/file`, { responseType: 'blob' }).then((r) => r.data),
  getPassage: (caseId: string, chunkIndex: number) =>
    api.get<CasePassage>(`/cases/${caseId}/passages/${chunkIndex}`).then((r) => r.data),

  getSimilar: (caseId: string, top_k = 5) =>
    api.get<SimilarCaseResult[]>(`/cases/${caseId}/similar`, { params: { top_k } }).then((r) => r.data),

  delete: (caseId: string) => api.delete(`/cases/${caseId}`),
}

// ─── Case Comparison ──────────────────────────────────────────────────────────
export const compareApi = {
  compare: (case_a: string, case_b: string, question?: string) =>
    api
      .post<CompareResponse>('/compare/', { case_a, case_b, question: question || undefined })
      .then((r) => r.data),
}

// ─── Summary ──────────────────────────────────────────────────────────────────
export const summaryApi = {
  generate: (case_id: string, summary_type: SummaryType, max_length = 500) =>
    api.post<SummaryResponse>('/summary/', { case_id, summary_type, max_length }).then((r) => r.data),
}

// ─── NER ──────────────────────────────────────────────────────────────────────
export const nerApi = {
  extract: (case_id?: string, text?: string) =>
    api.post<LegalEntities>('/ner/', { case_id, text }).then((r) => r.data),
}

// ─── Timeline ─────────────────────────────────────────────────────────────────
/** Parse the backend's X-Timeline-Incomplete header ("<failed>/<total>").
 *  Anything missing or malformed means the timeline is complete. */
export function parseTimelineIncomplete(header: unknown): TimelineResult['incomplete'] {
  const m = typeof header === 'string' ? /^\s*(\d+)\s*\/\s*(\d+)\s*$/.exec(header) : null
  if (!m) return null
  const failed = Number(m[1])
  const total = Number(m[2])
  return failed > 0 && total >= failed ? { failed, total } : null
}

export const timelineApi = {
  get: (caseId: string): Promise<TimelineResult> =>
    api.get<TimelineEvent[]>(`/timeline/${caseId}`).then((r) => ({
      events: r.data,
      incomplete: parseTimelineIncomplete(r.headers?.['x-timeline-incomplete']),
    })),
}

// ─── Temporal knowledge graph & temporal QA ─────────────────────────────────
export const temporalApi = {
  graph: (caseId: string) =>
    api.get<TemporalGraph>(`/temporal/${caseId}/graph`).then((r) => r.data),
  events: (caseId: string) =>
    api
      .get<{ case_id: string; case_name: string; events: LegalEvent[]; contradictions: TemporalContradiction[] }>(
        `/temporal/${caseId}/events`,
      )
      .then((r) => r.data),
  /** Rebuild the graph from the judgment's indexed passages. */
  extract: (caseId: string) =>
    api.post<TemporalGraph>(`/temporal/${caseId}/extract`).then((r) => r.data),
  /** Deterministic graph reasoning (no language model). */
  query: (caseId: string, question: string) =>
    api.post<TemporalAnswer>(`/temporal/${caseId}/query`, { question }).then((r) => r.data),
}

// ─── Claim-level verification ───────────────────────────────────────────────
export const verifyApi = {
  verify: (answer: string, passages: { doc_number: number; text: string; case_id?: string; chunk_id?: string }[]) =>
    api.post<VerificationRecord>('/verify/', { answer, passages }).then((r) => r.data),
}

// ─── Analytics ────────────────────────────────────────────────────────────────
export const analyticsApi = {
  dashboard: () =>
    api.get<AnalyticsDashboard>('/analytics/dashboard').then((r) => r.data),

  insights: () =>
    api.get<AnalyticsInsights>('/analytics/insights').then((r) => r.data),

  topActs: (limit = 20) =>
    api.get('/analytics/top-acts', { params: { limit } }).then((r) => r.data),

  topCourts: (limit = 20) =>
    api.get('/analytics/top-courts', { params: { limit } }).then((r) => r.data),

  caseTrends: (years = 20) =>
    api.get('/analytics/case-trends', { params: { years } }).then((r) => r.data),
}

// ─── Admin ────────────────────────────────────────────────────────────────────
export const adminApi = {
  stats: () =>
    api.get<AdminStats>('/admin/stats').then((r) => r.data),

  users: (page = 1, page_size = 50) =>
    api.get('/admin/users', { params: { page, page_size } }).then((r) => r.data),

  reindex: () =>
    api.post('/admin/reindex').then((r) => r.data),

  searchLogs: (page = 1, page_size = 50) =>
    api.get('/admin/search-logs', { params: { page, page_size } }).then((r) => r.data),
}

// ─── Documents ────────────────────────────────────────────────────────────────
export type EstimateConfidence = 'low' | 'medium' | 'high'

export type UploadEstimate = { estimated_seconds: number; estimate_confidence: EstimateConfidence }

export type UploadStatus = {
  status:
    | 'queued'
    | 'extracting'
    | 'chunking'
    | 'extracting_entities'
    | 'embedding'
    | 'indexing'
    | 'done'
    | 'failed'
  filename: string
  chunks?: number
  chunk_count?: number
  case_id?: string
  error?: string
  /** Stage that was running when processing failed (set only on 'failed'). */
  failed_stage?: string | null
  /** Passages embedded so far (live during 'embedding'). */
  embedded_chunks?: number
  /** Backend estimate of processing time left; absent once finished. */
  estimated_seconds_remaining?: number | null
  estimate_confidence?: EstimateConfidence
}

export const documentsApi = {
  upload: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return api
      .post<{ task_id: string; message: string }>('/documents/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      .then((r) => r.data)
  },

  status: (taskId: string) =>
    api.get<UploadStatus>(`/documents/upload/status/${taskId}`).then((r) => r.data),
  estimate: (sizeBytes: number, filename: string) =>
    api
      .get<UploadEstimate>('/documents/upload/estimate', { params: { size_bytes: sizeBytes, filename } })
      .then((r) => r.data),
}

// ─── Feedback ─────────────────────────────────────────────────────────────────
export const feedbackApi = {
  submit: (data: {
    query: string
    message_id?: string
    rating?: number
    is_helpful?: boolean
    comment?: string
  }) => api.post('/feedback/', data),
}

export default api
