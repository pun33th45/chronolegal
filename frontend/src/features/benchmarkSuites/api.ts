// Additional benchmark suites (GET/POST /benchmark-suites/...). Every number
// the views show comes from these responses — measured runs only.
import api from '@/services/api'

export type SuiteId = 'ablation' | 'answer_quality' | 'robustness'
export type SuiteState = 'queued' | 'running' | 'finalizing' | 'completed' | 'failed' | 'cancelled' | 'interrupted'
export type Verdict = 'better' | 'worse' | 'inconclusive' | 'insufficient_data'

export interface Comparison {
  metric: string
  key: string
  baseline: string
  candidate: string
  higher_is_better: boolean
  n: number
  mean_difference: number
  ci_low: number
  ci_high: number
  wins: number
  losses: number
  ties: number
  verdict: Verdict
}

export interface Aggregate {
  system: string
  questions: number
  'recall@5': number
  'recall@10': number
  'mrr@10': number
  'ndcg@10': number
  candidate_recall?: number
  candidates_mean?: number
  relevant_passages_mean?: number
  errors?: number
  latency_ms_median: number
  latency_ms_p95: number
  latency_ms_mean: number
}

export interface CategoryRow {
  category: string
  questions: number
  systems: Record<string, { 'recall@5': number; 'recall@10': number; 'mrr@10': number; 'ndcg@10': number; latency_ms_median: number; latency_ms_p95: number }>
}

export interface AblationResults {
  suite: 'ablation'
  configs: string[]
  config_labels: Record<string, string>
  questions: number
  trials: number
  aggregates: Aggregate[]
  winners: Record<string, string[]>
  comparisons: Comparison[]
  by_category: CategoryRow[]
  per_question: {
    question_id: string
    question: string
    relevant_passages: number
    categories: string[]
    systems: Record<string, Record<string, number | null> & { first_relevant_rank: number | null; error: string | null }>
  }[]
  errors: { question_id: string; system: string; error: string }[]
}

export interface AnswerSystemSummary {
  answers: number
  failed: number
  supported_questions: number
  unsupported_questions: number
  refusal_rate_unsupported: number | null
  false_refusal_rate_supported: number | null
  invalid_citation_rate: number | null
  missing_citation_rate: number | null
  cited_labelled_relevant_rate: number | null
  end_to_end_ms_median?: number
  end_to_end_ms_p95?: number
  generation_ms_median?: number | null
  judge?: {
    answers_judged: number
    judge_failed: number
    correct_rate: number
    correct_or_partial_rate: number
    completeness_mean: number
    citation_support_rate: number | null
    faithfulness_rate: number | null
  }
}

export interface AnswerResults {
  suite: 'answer_quality'
  questions: { supported: number; unsupported: number }
  answers: number
  failed: number
  judge: { model: string; rubric_version: string } | null
  systems: { bm25: AnswerSystemSummary; hybrid: AnswerSystemSummary }
  comparisons: Comparison[]
  per_question: {
    question_id: string
    system: string
    kind: 'supported' | 'unsupported'
    question: string
    answer: string | null
    refused: boolean
    error: string | null
    end_to_end_ms: number | null
    judge: { correctness: string; completeness: number } | null
  }[]
}

export interface RobustnessLevel {
  questions: number
  passages_in_scope: number
  aggregates: Aggregate[]
  by_category: CategoryRow[]
  comparisons: Comparison[]
  error_rate: Record<string, { errors: number; timeouts: number; queries: number; rate: number }>
}

export interface RobustnessResults {
  suite: 'robustness'
  questions: number
  trials: number
  cold_start: { bm25_ms: number; hybrid_ms: number; note: string }
  levels: Record<'full' | 'judgment', RobustnessLevel>
  skipped_at_judgment_level: string[]
  categories: { rules_version: string; median_overlap: number; counts: Record<string, number> }
  unsupported: {
    questions: number
    used: number
    gate: { id: string; question: string; max_rerank_score: number | null; gate_refuses: boolean; error: string | null }[]
    gate_refusal_rate: number | null
    excluded: Record<string, string[]>
  }
  scaling_note: string
  latency_overall: Record<string, { median: number; p95: number; n: number }>
}

export interface HumanReview {
  status: 'pending' | 'evaluated' | 'failed'
  items?: number
  items_graded?: number
  error?: string
  systems?: Record<string, { graded: number; correct_rate: number; completeness_mean: number; citation_support_rate: number | null }>
  agreement_with_judge?: { items: number; cohen_kappa: number | null; raw_agreement: number | null }
}

/** The parts of run_config.json the page shows (the download has everything). */
export interface RunConfig {
  git?: { commit?: string; dirty?: boolean }
  dataset?: { name: string; version: string; questions: number; sha256: string }
  labels?: { human_reviewed?: boolean | null; description?: string }
  corpus?: { passages: number; judgments?: Record<string, number>; sha256: string }
  settings?: Record<string, string | number | boolean | null>
  measurement?: { trials?: number; warm_up?: { warmup_queries?: number }; query_embedding_cache?: string; cpu?: string; logical_cpus?: number }
  integrity?: { unchanged: boolean | null }
  generation?: { model?: string; system_prompt_sha256?: string }
}

export interface SuiteRun {
  id: string
  suite: SuiteId
  state: SuiteState
  phase?: string | null
  created_at: string | null
  started_at?: string | null
  finished_at?: string | null
  progress: { done: number; total: number | null; label?: string }
  request: Record<string, unknown>
  error: string | null
  config?: RunConfig | null
  results?: AblationResults | AnswerResults | RobustnessResults | null
  wins?: Comparison[]
  files?: string[]
  human_review?: HumanReview
  end_to_end?: { run_id: string; systems: Record<string, Record<string, number | null>> } | null
}

export interface SuitesConfig {
  can_run: boolean
  suites: { id: SuiteId; description: string }[]
  ablation_configs: { id: string; label: string; stages: string[] }[]
  judge_models: string[]
  max_trials: number
  busy: string | null
  metric_definitions: Record<string, string>
}

export const ACTIVE: SuiteState[] = ['queued', 'running', 'finalizing']

export const suitesApi = {
  config: () => api.get<SuitesConfig>('/benchmark-suites/config').then((r) => r.data),
  runs: (suite: SuiteId) => api.get<SuiteRun[]>(`/benchmark-suites/${suite}/runs`).then((r) => r.data),
  run: (suite: SuiteId, id: string) => api.get<SuiteRun>(`/benchmark-suites/${suite}/runs/${id}`).then((r) => r.data),
  start: (suite: SuiteId, body: Record<string, unknown>) =>
    api.post<SuiteRun>(`/benchmark-suites/${suite}/runs`, body).then((r) => r.data),
  cancel: (suite: SuiteId, id: string) => api.post(`/benchmark-suites/${suite}/runs/${id}/cancel`).then((r) => r.data),
  uploadGrades: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post<HumanReview>(`/benchmark-suites/answer_quality/runs/${id}/human-grades`, form).then((r) => r.data)
  },
  download: async (suite: SuiteId, id: string, filename: string) => {
    const r = await api.get<Blob>(`/benchmark-suites/${suite}/runs/${id}/files/${filename}`, { responseType: 'blob' })
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = `${suite}-${id}-${filename}`
    a.click()
    URL.revokeObjectURL(url)
  },
}

/** Series identity for the ablation configurations (validated palette: all
 * pairs pass the CVD and normal-vision floors on the light surface; on dark
 * the navy and wine are below 3:1, so every chart carries direct labels and a
 * table view). Colour follows the configuration, never its rank. */
export const CONFIG_COLORS: Record<string, string> = {
  bm25: '#3a5ba0',
  dense: '#3497b8',
  hybrid_fusion: '#9a3f6a',
  hybrid: '#b8892a',
}

export const SYSTEM_LABEL: Record<string, string> = { bm25: 'BM25', hybrid: 'ChronoLegal', dense: 'Dense only', hybrid_fusion: 'Hybrid, no rerank' }

export function describeError(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof detail === 'string') return detail
  return err instanceof Error ? err.message : 'Something went wrong.'
}
