import api from '@/services/api'
import type { AnswerQuality } from './answerQuality'

// Contracts of /api/v1/benchmarks (backend/app/api/v1/endpoints/benchmarks.py).

export type RunState = 'queued' | 'running' | 'finalizing' | 'completed' | 'failed' | 'cancelled' | 'interrupted'
/** States in which a run is still executing on the server. */
export const ACTIVE_STATES: RunState[] = ['queued', 'running', 'finalizing']
export const isActive = (r?: Pick<BenchmarkRun, 'state'> | null) => !!r && ACTIVE_STATES.includes(r.state)
export type Experiment = 'end_to_end' | 'matched_all' | 'matched_dense'
export type RewriteMode = 'off' | 'llm' | 'replay'

/** Server-defined three-way benchmark (BM25 vs dense vs ChronoLegal); the server fixes its questions. */
export interface BenchmarkPreset {
  id: 'quick' | 'extended'
  label: string
  dataset_id: string
  /** null = every question of the dataset */
  question_ids: string[] | null
  systems: string[]
  trials: number
  rewrite: string
}

export interface BenchmarkConfig {
  can_run: boolean
  presets?: BenchmarkPreset[]
  experiments: { id: Experiment; description: string }[]
  systems: string[]
  rewrite_options: RewriteMode[]
  cutoffs: number[]
  mrr_cutoff: number
  active_run_id: string | null
  can_cancel?: boolean
}

export interface CorpusSummary {
  collection: string
  passages: number
  sha256: string
  judgments: { case_id: string; case_name: string; passages: number }[]
}

export interface DatasetInfo {
  id: string
  valid: boolean
  errors: string[]
  name?: string
  version?: string
  description?: string | null
  sha256?: string
  questions?: number
  labelled_passages?: number
}

export interface SystemSummary {
  system: string
  questions: number
  'recall@5': number | null
  'recall@10': number | null
  'mrr@10': number | null
  'questions_with_hit@10': number | null
  candidate_recall: number | null
  candidates_mean: number | null
  latency_ms_mean: number | null
  latency_ms_median: number | null
  latency_ms_p95: number | null
  latency_ms_max: number | null
}

export interface Comparison {
  metric: 'Recall@5' | 'Recall@10' | 'MRR@10'
  baseline: string
  candidate: string
  baseline_value: number
  candidate_value: number
  difference_pp: number
  relative_change_pct: number | null
  better: string
}

export interface RunSummary {
  systems: SystemSummary[]
  comparisons: Comparison[]
}

export interface RunRequestInfo {
  dataset_id?: string
  experiment?: Experiment | null
  systems?: string[] | null
  rewrite?: string | null
  replay_run_id?: string | null
  /** Retrievals per question per system (latency statistics cover all of them); absent on older runs (= 1). */
  trials?: number | null
  /** Three-way presets: which one, and the questions it ran (null = all). */
  preset?: BenchmarkPreset['id'] | null
  question_ids?: string[] | null
}

/** One pipeline stage's timing over every timed query (questions × trials), in ms. */
export interface StageTiming { median: number; mean: number; p95: number; n: number }
/** Per system: stage (embed, vector_search, lexical, candidates, fusion, rerank, score, total) → timing. */
export type LatencyBreakdown = Record<string, Record<string, StageTiming | number>>

/** How the latency numbers were measured (run_config.json "measurement"); absent on older runs. */
export interface MeasurementConditions {
  trials?: number
  warm_up?: Record<string, unknown>
  latency_statistics?: string
  query_embedding_cache?: string
  result_cache?: string
  llm_answer_generation?: string
  cpu?: string
  logical_cpus?: number
  torch_threads?: number
  reranker_batch_size?: number | null
  device?: string
  power?: 'ac' | 'battery' | null
  memory_gb?: number
}

export interface RunConfigFile {
  created_at?: string
  experiment?: string
  dataset?: { name: string; version: string; sha256: string; questions: number; path?: string }
  corpus?: { collection: string; passages: number; judgments: Record<string, number>; sha256: string }
  settings?: Record<string, unknown>
  systems?: Record<string, Record<string, unknown>>
  measurement?: MeasurementConditions
  libraries?: Record<string, string | null>
  git?: { commit: string; dirty: boolean }
  integrity?: { before: string; after: string | null; unchanged: boolean | null }
  /** Retrieval source-file hashes; code_matches_disk is false when the server had started before a file changed. */
  code?: {
    process_started: string | null
    files: Record<string, { sha256: string; modified: string } | null>
    modified_after_process_start: string[] | null
    code_matches_disk: boolean | null
  }
}

export interface BenchmarkRun {
  id: string
  state: RunState
  source: 'app' | 'cli'
  created_at: string | null
  started_at?: string | null
  finished_at?: string | null
  /** done/total count (question, system) retrievals; questions_* count questions every system finished. */
  progress: { done: number; total: number; questions_done?: number; questions_total?: number; systems?: string[] }
  request: RunRequestInfo
  error: string | null
  summary?: RunSummary | null
  /** While running (and kept if it failed or was cancelled): the same aggregates over the finished questions only. */
  live?: (RunSummary & { questions: number }) | null
  /** Corpus fingerprint before and after the run (runs started in the app). */
  integrity?: { before: string; after: string | null; unchanged: boolean | null } | null
  config?: RunConfigFile | null
  dataset?: RunConfigFile['dataset'] | null
  corpus?: RunConfigFile['corpus'] | null
  experiment_description?: string | null
  files?: string[]
  /** Answer/citation evaluation linked to this run; absent from older backends (= pending). */
  answer_quality?: AnswerQuality | null
  /** In the run list: whether an answer-quality evaluation is linked to this run. */
  answer_quality_status?: AnswerQuality['status'] | null
  /** Per-stage latency (completed runs; recomputed from per-question timings for older runs). */
  latency_breakdown?: LatencyBreakdown | null
  /** While running: 'warming_up' (untimed index build and warm-up queries) or 'measuring'. */
  phase?: 'warming_up' | 'measuring' | null
  /** Retrievals per system that returned a ranking vs raised an error (runs started in the app). */
  retrievals?: Record<string, { ok: number; failed: number }> | null
}

export interface RankedPassage {
  rank: number
  passage_id: string
  relevant: boolean
  rerank_score: number | null
  case_name?: string
  page_number?: number | null
  chunk_index?: number
  text?: string
}

export interface QuestionSystemResult {
  system: string
  metrics: Partial<Record<'recall@5' | 'recall@10' | 'rr@10' | 'candidate_recall', number>>
  first_relevant_rank: number | null
  latency_ms: number | null
  candidates: number | null
  rewritten_query: string | null
  timings: Record<string, number>
  ranked: RankedPassage[]
}

export interface QuestionEvidence {
  question_id: string
  question: string
  case_id: string | null
  relevant_ids: string[]
  label_notes: string | null
  relevant: { passage_id: string; case_name?: string; page_number?: number | null; chunk_index?: number; text?: string }[]
  systems: QuestionSystemResult[]
}

export type StartRunRequest =
  | { dataset_id: string; experiment: Experiment; systems: string[]; rewrite: RewriteMode; replay_run_id?: string | null; preset?: undefined }
  /** A preset: the server fixes dataset, questions, systems, trials and rewrite. */
  | { preset: BenchmarkPreset['id'] }

export const benchmarksApi = {
  config: () => api.get<BenchmarkConfig>('/benchmarks/config').then((r) => r.data),
  corpus: () => api.get<CorpusSummary>('/benchmarks/corpus').then((r) => r.data),
  datasets: () => api.get<DatasetInfo[]>('/benchmarks/datasets').then((r) => r.data),
  runs: () => api.get<BenchmarkRun[]>('/benchmarks/runs').then((r) => r.data),
  run: (id: string) => api.get<BenchmarkRun>(`/benchmarks/runs/${encodeURIComponent(id)}`).then((r) => r.data),
  questions: (id: string) =>
    api.get<QuestionEvidence[]>(`/benchmarks/runs/${encodeURIComponent(id)}/questions`).then((r) => r.data),
  start: (req: StartRunRequest) => api.post<BenchmarkRun>('/benchmarks/runs', req).then((r) => r.data),
  cancel: (id: string) => api.post<BenchmarkRun>(`/benchmarks/runs/${encodeURIComponent(id)}/cancel`).then((r) => r.data),
  /** Downloads go through the authenticated client, then save as a file. */
  download: async (id: string, file: string) => {
    const r = await api.get<Blob>(`/benchmarks/runs/${encodeURIComponent(id)}/files/${encodeURIComponent(file)}`, {
      responseType: 'blob',
    })
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = `benchmark-${id}-${file}`
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  },
}

/**
 * Why starting or cancelling a run failed, from the actual response. No
 * response at all means the request never reached a running backend (e.g. it
 * was restarting), so no run was created and it is safe to press Start again.
 * Otherwise the backend's own reason is shown: 409 (a run is already going),
 * 403, validation errors (400/422) and server errors with their status.
 */
export function describeActionError(err: unknown, action: 'start' | 'cancel'): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  if (!response) {
    return action === 'start'
      ? 'The backend did not respond, so no benchmark was started. Check that it is running (port 8000 locally); if it was restarting, wait a few seconds and press Start again.'
      : 'The backend did not respond, so the run was not cancelled. Check that it is running, then try again.'
  }
  const raw = response.data?.detail
  const detail =
    typeof raw === 'string'
      ? raw
      : Array.isArray(raw)
        ? raw.map((d) => (d as { msg?: unknown })?.msg).filter((m): m is string => typeof m === 'string').join('; ') || null
        : null
  switch (response.status) {
    case 401:
      return 'Your session has expired. Sign in again, then retry.'
    case 404:
      return detail && detail !== 'Not Found'
        ? detail
        : 'The backend does not have this benchmarks action. Restart it with the latest code, then try again.'
    case 400:
    case 403:
    case 409:
    case 422:
      return detail ?? `The request was rejected (${response.status}).`
    default:
      return `The benchmark service returned an error (${response.status ?? 'unknown'})${detail ? `: ${detail}` : '.'} Check the run history below before trying again.`
  }
}

/**
 * What went wrong loading the benchmarks page, from the actual response:
 * no response at all (backend down or unreachable), a backend without the
 * benchmarks API (404 — older code still running), access, or a server error
 * with the backend's own message.
 */
export function describeLoadError(err: unknown): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  if (!response) {
    return 'The backend did not respond. Check that it is running (port 8000 locally), then try again.'
  }
  const detail = typeof response.data?.detail === 'string' ? response.data.detail : null
  switch (response.status) {
    case 404:
      return 'The backend does not have the benchmarks API. Restart it with the latest code, then try again.'
    case 401:
      return 'Your session has expired. Sign in again to view benchmarks.'
    case 403:
      return detail ?? 'You do not have access to benchmarks.'
    default:
      return `The benchmark service returned an error (${response.status ?? 'unknown'})${detail ? `: ${detail}` : '.'}`
  }
}
