// =============================================================================
// ChronoLegal Type Definitions
// =============================================================================

export interface User {
  id: string
  email: string
  username: string
  full_name: string | null
  avatar_url: string | null
  is_active: boolean
  is_verified: boolean
  is_admin: boolean
  last_login_at: string | null
  created_at: string
  /** A Google account is linked for sign-in. */
  google_connected?: boolean
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: User
}

export interface Citation {
  case_id: string
  case_name: string
  citation_text?: string | null
  chunk_id: string
  chunk_text?: string | null
  content: string
  similarity_score: number
  relevance_score?: number
  rank: number
  page_number: number | null
  court: string | null
  date: string | null
  year?: string | null
  acts: string[] | null
  decision_type?: string | null
  /** Compare only: what the passage was selected to show (facts, decision, your question, …). */
  selected_for?: string | null
  /** Provenance: "user_upload" = a copy supplied by a user, not verified against an official report. */
  source_type?: 'user_upload' | 'corpus' | null
}

export interface RelatedCase {
  case_id: string
  case_name: string
  court: string | null
  similarity_score: number
  relationship_type: string
}

export interface Message {
  id: string
  conversation_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  citations: Citation[] | null
  token_count: number | null
  latency_ms: number | null
  created_at: string
  /** Assistant answers: temporal reasoning + claim verification records. */
  analysis?: MessageAnalysis | null
}

// ─── Temporal knowledge graph (backend app/services/temporal) ─────────────────
export type DatePrecision = 'day' | 'month' | 'year' | 'range' | 'unknown'
export type TemporalRelationType = 'BEFORE' | 'AFTER' | 'SIMULTANEOUS' | 'INCLUDES' | 'DURING' | 'OVERLAP'

export interface LegalEvent {
  event_id: string
  event_type: string
  event_label: string
  event_description: string
  trigger: string | null
  event_date: string | null
  event_date_end: string | null
  date_precision: DatePrecision
  date_qualifier: string | null
  temporal_expression: string | null
  entities: Record<string, string[]>
  source_document: { case_id: string; case_name: string }
  source_passage: { chunk_id: string | null; chunk_index: number | null; page_number: number | null; sentence: string }
  confidence: number
  confidence_basis: Record<string, number | string>
  narrative_scope: 'this_case' | 'cited_case'
  doc_position: number
  cue: { text: string; relation: TemporalRelationType; antecedent: string | null } | null
  also_stated_in?: string[]
  extraction_method: string
}

export interface TemporalRelation {
  source: string
  target: string
  relation: TemporalRelationType
  basis: 'date_comparison' | 'textual_cue'
  cue: string | null
  evidence: string
  evidence_chunk_id: string | null
  confidence: number
}

export interface TemporalContradiction {
  type: 'RELATION_CONFLICT' | 'DATE_CONFLICT' | 'CYCLE' | 'CHRONOLOGY_ANOMALY'
  severity: 'conflict' | 'possible' | 'warning'
  events: string[]
  detail: string
  evidence: string[]
}

export interface TemporalGraph {
  schema_version: number
  extractor_version: string
  extraction_method: string
  case_id: string
  case_name: string
  generated_at: string
  events: LegalEvent[]
  relations: TemporalRelation[]
  contradictions: TemporalContradiction[]
  graph: { nodes: Record<string, unknown>[]; edges: Record<string, unknown>[] }
  /** Typed case graph (backend case_graph.py); null/absent for graphs built without the passages. */
  case_graph?: CaseGraph | null
  stats: {
    events: number
    dated_events: number
    day_precision_events: number
    cited_case_events: number
    relations: Record<string, number>
    entities: number
    contradictions: number
  }
}

export type CaseNodeType = 'case' | 'court' | 'judge' | 'party' | 'order' | 'event' | 'statute'

export interface CaseGraphEvidence {
  text: string
  chunk_id: string | null
  chunk_index: number | null
  page_number: number | null
}

export interface CaseGraphNode {
  id: string
  type: CaseNodeType
  label: string
  /** case: this_case | cited_case | later_case; party: petitioner | respondent … */
  role?: string
  citation?: string | null
  event_type?: string
  date?: string | null
  date_end?: string | null
  date_precision?: DatePrecision
  date_qualifier?: string | null
  narrative_scope?: 'this_case' | 'cited_case'
  confidence?: number
  description?: string
  evidence?: CaseGraphEvidence
  opinion?: { author: string; kind: string }
}

export interface CaseGraphEdge {
  id: string
  source: string
  target: string
  type: string
  label: string
  /** stated_in_text | stated_in_quoted_document | computed_from_dates | document_header | editorial_citator */
  basis: string
  evidence: CaseGraphEvidence[]
  cue?: string | null
  confidence?: number | null
  reasoning?: string | null
  note?: string
  opinion_kind?: string
  mentions?: number
}

export interface CaseGraph {
  version: number
  nodes: CaseGraphNode[]
  edges: CaseGraphEdge[]
  opinions: { author: string; kind: string; start: number; evidence: CaseGraphEvidence }[]
  event_opinion: Record<string, { author: string; kind: string }>
  references: { cited_in_body: { name: string; citation: string | null; evidence: CaseGraphEvidence }[]; later_cases_from_citator: number }
  notes: string[]
  stats: { nodes: number; edges: number; edges_by_type: Record<string, number> }
}

export interface TemporalEventSummary {
  event_id: string
  event_label: string
  event_type: string
  event_date: string | null
  date_precision: DatePrecision
  temporal_expression: string | null
  event_description: string
  confidence: number
  chunk_id: string | null
  chunk_index: number | null
  sentence: string | null
  inferred_date?: string | null
  inference_note?: string
  reason?: string
  /** "Which court" answers: courts the sentence names as acting in the event (rule-based). */
  courts?: string[]
  /** Courts the sentence mentions, whether or not they acted. */
  courts_mentioned?: string[]
  narrative_scope?: 'this_case' | 'cited_case'
  /** How a court was attributed when it is not named as the actor directly ("the learned Judge"). */
  court_note?: string
  /** Set when the event is inside a separate / dissenting opinion. */
  opinion?: { author: string; kind: string }
  /** A non-court body the sentence names as acting (e.g. a government department). */
  authorities?: string[]
  /** Who states the event when it is not the Court's own narrative (quoted affidavit, party submission). */
  attribution?: string
}

export interface TemporalAnswer {
  intent: { kind: string | null; anchors: string[]; asserted_relation: string | null }
  question: string
  status: string
  case_id: string | null
  case_name: string | null
  anchors: { phrase: string; event_id: string | null; score: number; event_label: string | null; event_date: string | null }[]
  events: TemporalEventSummary[]
  undetermined: TemporalEventSummary[]
  /** "Which court" answers: events the judgment attributes to an executive authority, not a court. */
  authority_events?: TemporalEventSummary[]
  /** "Which court decided the case": other courts' earlier acts, listed but not the answer. */
  other_decisions?: string[]
  relation: { source: string; target: string; relation: string | null; reason: string; answer?: 'yes' | 'no' } | null
  gap: {
    computable: boolean
    exact?: boolean
    days?: number
    breakdown?: { years: number; months: number; days: number }
    min_days?: number
    max_days?: number
    reason?: string
    notes?: string[]
  } | null
  excluded_cited_events: number
  contradictions: TemporalContradiction[]
  explanation: string
  evidence_chunk_ids: string[]
  citation_map?: Record<string, number>
  /** CHANGE answers: consecutive dated decisions and what happened between them. */
  segments?: {
    from: TemporalEventSummary
    to: TemporalEventSummary
    between: TemporalEventSummary[]
    gap: { computable: boolean; exact?: boolean; days?: number; min_days?: number; max_days?: number; reason?: string } | null
  }[]
  /** CITED answers: cases this judgment cites, and later cases that cite it (citator note). */
  references?: {
    name: string | null
    citation: string | null
    direction: 'cited_by_this_judgment' | 'cites_this_judgment'
    treatment: string | null
    sentence: string | null
    chunk_id: string | null
    chunk_index: number | null
    source: 'judgment' | 'citator_note'
  }[]
  latency_ms?: number
}

// ─── Claim-level verification (backend app/services/verification) ─────────────
export type VerificationStatus = 'SUPPORTED' | 'PARTIALLY_SUPPORTED' | 'UNSUPPORTED'

export interface ClaimVerification {
  claim_id: string
  claim: string
  verification_status: VerificationStatus
  supporting_passage: string | null
  closest_passage: string | null
  document_reference: { doc_number: number; case_id: string; case_name: string; chunk_id: string } | null
  confidence: number
  support_score: number
  scores: {
    entailment: number
    contradiction: number
    max_contradiction: number
    fact_coverage: number
    content_coverage: number
  }
  missing_facts: string[]
  contradicted: boolean
  /** Who speaks in the claim and its evidence: the Court, a dissent / separate opinion, or a party. */
  speaker?: {
    claim: 'court' | 'dissent' | 'party' | null
    evidence: 'court' | 'dissent' | 'party' | 'unknown' | null
    note: string | null
    /** Set when the speaker lowered the status (dissent / submission / opinion not placeable). */
    issue: string | null
  }
  unsupported_reason?: 'contradicted' | 'unverifiable' | 'attribution_mismatch' | null
  cited_documents: number[]
  invalid_citations: number[]
  supporting_documents: number[]
  citation_correct: boolean | null
  method: 'nli' | 'lexical'
  /** "derived": a computed value (duration) re-checked by recomputation from evidence dates. */
  claim_type?: 'direct' | 'derived'
  derivation?: {
    status: VerificationStatus
    basis: 'claim' | 'context' | 'temporal_graph'
    endpoints: { date: string; doc_number: number }[]
    computed: { days: number; breakdown?: { years: number; months: number; days: number } }
    stated: string[]
    reason?: string
  }
}

export interface VerificationRecord {
  claims: ClaimVerification[]
  skipped_statements: { text: string; reason: string }[]
  summary: {
    total_claims: number
    supported: number
    partially_supported: number
    unsupported: number
    support_rate: number | null
    unsupported_rate: number | null
    cited_claims: number
    citation_correctness: number | null
    uncited_claims: number
    method: 'nli' | 'lexical'
    model: string | null
    latency_ms: number
    claims_truncated: number
  }
  original_answer: string
  verified_answer: string
  corrected: boolean
  changes: { removed: number; marked: number }
}

export interface MessageAnalysis {
  temporal?: TemporalAnswer | null
  verification?: VerificationRecord | null
}

export interface Conversation {
  id: string
  user_id: string
  title: string
  is_archived: boolean
  message_count: number
  created_at: string
  updated_at: string
  last_message?: Message | null
  messages?: Message[]
}

export interface ChatRequest {
  conversation_id?: string | null
  message: string
  stream?: boolean
  top_k?: number
  filters?: Record<string, unknown> | null
  include_related_cases?: boolean
}

export interface ChatResponse {
  conversation_id: string
  message_id: string
  answer: string
  citations: Citation[]
  related_cases: RelatedCase[]
  query_rewritten: string | null
  context_used: boolean
  sufficient_context: boolean
  latency_ms: number
  token_count: number | null
  generated_at: string
}

export interface SearchFilters {
  court?: string | null
  judge?: string | null
  date_from?: string | null
  date_to?: string | null
  year_from?: number | null
  year_to?: number | null
  acts?: string[] | null
  act?: string | null
  sections?: string[] | null
  decision_type?: string | null
  min_similarity?: number
  search_type?: string
}

export interface SearchResult {
  case_id: string
  case_name: string
  court: string | null
  judges: string[] | null
  judgment_date: string | null
  decision_date?: string | null
  acts: string[] | null
  chunk_content: string
  chunk_text?: string | null
  summary?: string | null
  decision_type?: string | null
  similarity_score: number
  /** Reranker score (0–1): results are ordered by it; shown as a band. */
  relevance_score?: number | null
  rank: number
  highlights: string[]
  chunk_id: string | null
  page_number: number | null
}

export interface SearchResponse {
  query: string
  rewritten_query: string | null
  results: SearchResult[]
  total_results: number
  search_type: string
  latency_ms: number
}

export interface LegalCase {
  id: string
  case_id: string
  case_name: string
  case_number: string | null
  petitioner: string | null
  respondent: string | null
  parties: string[] | null
  court: string | null
  bench: string | null
  judges: string[] | null
  judgment_date: string | null
  acts: string[] | null
  sections: string[] | null
  keywords: string[] | null
  full_text: string | null
  summary: string | null
  headnotes: string | null
  decision_type: string | null
  outcome: string | null
  /** Articles of the Constitution of India the judgment relies on. */
  constitutional_provisions?: string[] | null
  /** One-line statement of the main legal question (from the judgment text). */
  core_issue?: string | null
  /** Numbered directions / requirements / guidelines laid down, if any. */
  directions?: string[] | null
  directions_kind?: string | null
  text_length: number | null
  cited_cases: string[] | null
  citation_count: number
  chunk_count: number
  is_embedded: boolean
  source_file: string | null
  created_at: string
  /** Whether the current user may delete it (uploader or admin). */
  can_delete?: boolean
}

/** GET /cases/stats — corpus overview for the dashboard. */
export interface CaseStats {
  total_judgments: number
  courts: number
  earliest_judgment_date: string | null
  latest_judgment_date: string | null
  last_indexed_at: string | null
  total_passages: number
}

export interface LegalCaseSummary {
  id: string
  case_id: string
  case_name: string
  court: string | null
  judges: string[] | null
  judgment_date: string | null
  acts: string[] | null
  decision_type: string | null
  summary: string | null
  citation_count: number
  chunk_count: number
  is_embedded: boolean
  source_file: string | null
  created_at: string
  /** Whether the current user may delete it (uploader or admin). */
  can_delete?: boolean
}

export interface CaseChunk {
  id: string
  chunk_index: number
  content: string
  page_number: number | null
  start_char: number | null
  end_char: number | null
  chroma_id: string | null
}

export interface ChunkVector {
  chunk_index: number
  dimensions: number
  l2_norm: number
  min: number
  max: number
  values: number[]
}

export interface RetrievalResult {
  question: string
  threshold: number
  latency_ms: number
  results: { chunk_index: number; page_number: number | null; relevance: number; excerpt: string }[]
}

export interface IndexInfo {
  embedding_provider: string
  embedding_model: { name: string; verified: string }
  embedding_dimensions: number | null
  normalization: string | null
  vector_store: string
  distance_metric: string | null
  total_vectors: number
  chunking: string
  chunk_size: number
  chunk_overlap: number
  hybrid_search: boolean
  reranker_model: string
  evidence_threshold: number
  case_retrieval_pool: number
}

export interface CasePassage {
  chunk_index: number
  content: string
  section_header: string | null
  page_number: number | null
  start_char: number | null
  end_char: number | null
}

export interface CompareResponse {
  case_a: string
  case_b: string
  question: string
  answer: string
  sufficient_context: boolean
  citations: Citation[]
  latency_ms: number
}

export interface SimilarCaseResult {
  case_id: string
  case_name: string
  court: string | null
  similarity_score: number
}

export interface LegalEntities {
  judges: string[]
  courts: string[]
  acts: string[]
  sections: string[]
  lawyers: string[]
  organizations: string[]
  dates: string[]
  locations: string[]
  parties: string[]
}

export interface TimelineEvent {
  date: string
  event: string
  description: string | null
}

/** GET /timeline/{case_id}: the events, plus how many sections of the
 *  judgment could not be analysed (from the X-Timeline-Incomplete header,
 *  "<failed>/<total>"); null when the timeline is complete. */
export interface TimelineResult {
  events: TimelineEvent[]
  incomplete: { failed: number; total: number } | null
}

export interface SummaryResponse {
  case_id: string
  case_name: string
  summary_type: string
  summary: string
  generated_at: string
}

export interface AnalyticsDashboard {
  total_cases: number
  total_embeddings: number
  /** Admins only (null for everyone else). */
  total_users: number | null
  total_searches: number
  top_acts: { name: string; count: number }[]
  top_courts: { court: string; count: number; percentage: number }[]
  top_judges: { name: string; count: number }[]
  top_keywords: { name: string; count: number }[]
  case_trends: { year: number; count: number }[]
  decision_types: { decision_type: string; count: number; percentage: number }[]
  /** Judgments with no recorded court / judgment date (not shown in those charts). */
  cases_without_court: number
  cases_without_date: number
  avg_text_length: number
  avg_search_latency_ms: number
  storage_used_mb: number
}

export type OutcomeCategory = 'Allowed' | 'Partly allowed' | 'Dismissed' | 'Disposed with directions' | 'Other'

export interface ProvisionGraphNode {
  id: string
  type: 'case' | 'article' | 'section'
  label: string
  case_id?: string | null
  /** Judgments citing this provision. */
  count?: number | null
  shared: boolean
}

/** GET /analytics/insights — everything the Analytics page shows, in one request. */
/** Section keys the backend lists in `AnalyticsInsights.errors`. */
export type InsightSection =
  | 'summary'
  | 'timeline'
  | 'courts'
  | 'statutes'
  | 'outcomes'
  | 'concepts'
  | 'provision_graph'
  | 'research'
  | 'system'

/** Each field belongs to one section; a section the backend couldn't compute
 *  is null and named in `errors`, and only that card shows Try Again. */
export interface AnalyticsInsights {
  // summary
  total_cases: number | null
  courts_count: number | null
  year_from: number | null
  year_to: number | null
  statutes_referenced: number | null
  cases_without_court: number | null
  cases_without_date: number | null
  case_trends: { year: number; count: number }[] | null
  top_courts: { court: string; count: number; percentage: number }[] | null
  outcomes: { category: OutcomeCategory; count: number; percentage: number }[] | null
  top_acts: { name: string; count: number }[] | null
  top_articles: { name: string; count: number }[] | null
  top_provisions: { name: string; count: number }[] | null
  top_concepts: { name: string; count: number }[] | null
  provision_graph: {
    nodes: ProvisionGraphNode[]
    links: { source: string; target: string }[]
    shared: { name: string; count: number }[]
  } | null
  research: {
    total_searches: number
    avg_latency_ms: number | null
    p95_latency_ms: number | null
    by_day: { day: string; count: number; avg_latency_ms: number | null }[]
    /** The signed-in user's own most frequent searches. */
    my_top_queries: { name: string; count: number }[]
  } | null
  /** Admins only — null for everyone else (enforced by the backend). */
  system: {
    indexed_chunks: number
    total_users: number
    rewrite_searches: number
    rewrite_timeouts: number
    rewrite_timeout_rate: number | null
  } | null
  /** Sections that failed on the backend (absent from older backends). */
  errors?: InsightSection[]
}

export interface AdminStats {
  total_cases: number
  embedded_cases: number
  pending_embedding: number
  total_chunks: number
  chroma_collection_count: number
  total_users: number
  active_users_today: number
  total_searches_today: number
  avg_latency_ms: number
  cache_hit_rate: number
  storage_used_mb: number
}

export type SummaryType = 'concise' | 'detailed' | 'bullet'
export type SearchType = 'semantic' | 'hybrid' | 'keyword'

export type PipelineStatus = 'retrieving' | 'reranking'

export interface StreamChunk {
  type: 'status' | 'text' | 'citation' | 'done' | 'error'
  content?: string | PipelineStatus | null
  citations?: Citation[] | null
  conversation_id?: string | null
  message_id?: string | null
  error?: string | null
}

export interface ApiError {
  detail: string
  type?: string
}
