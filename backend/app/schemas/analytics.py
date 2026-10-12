import uuid
from datetime import datetime

from pydantic import BaseModel


class SearchLogRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None = None
    query: str
    rewritten_query: str | None = None
    result_count: int | None = None
    top_score: float | None = None
    latency_ms: int | None = None
    search_type: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TopItem(BaseModel):
    name: str
    count: int


class CaseTrend(BaseModel):
    year: int
    count: int


class CourtDistribution(BaseModel):
    court: str
    count: int
    percentage: float


class DecisionTypeStats(BaseModel):
    decision_type: str
    count: int
    percentage: float


class AnalyticsDashboard(BaseModel):
    total_cases: int
    total_embeddings: int
    total_users: int | None = None  # admins only
    total_searches: int
    top_acts: list[TopItem]
    top_courts: list[CourtDistribution]
    top_judges: list[TopItem]
    top_keywords: list[TopItem]
    case_trends: list[CaseTrend]
    decision_types: list[DecisionTypeStats]
    # Judgments missing the metadata behind the court / year charts, so the
    # UI can say what those charts do not cover.
    cases_without_court: int = 0
    cases_without_date: int = 0
    avg_text_length: float
    avg_search_latency_ms: float
    storage_used_mb: float


class AdminStats(BaseModel):
    total_cases: int
    embedded_cases: int
    pending_embedding: int
    total_chunks: int
    chroma_collection_count: int
    total_users: int
    active_users_today: int
    total_searches_today: int
    avg_latency_ms: float
    cache_hit_rate: float
    storage_used_mb: float


# ─── GET /analytics/insights (the Analytics page, one request) ───────────────


class OutcomeShare(BaseModel):
    category: str  # Allowed | Partly allowed | Dismissed | Disposed with directions | Other
    count: int
    percentage: float  # of all judgments; the categories sum to 100


class GraphNode(BaseModel):
    id: str
    type: str  # case | article | section
    label: str
    case_id: str | None = None
    count: int | None = None  # judgments citing this provision
    shared: bool = False


class GraphLink(BaseModel):
    source: str
    target: str


class ProvisionGraph(BaseModel):
    nodes: list[GraphNode]
    links: list[GraphLink]
    shared: list[TopItem]  # provisions cited by 2+ judgments


class SearchDay(BaseModel):
    day: str  # YYYY-MM-DD (IST)
    count: int
    avg_latency_ms: float | None = None


class ResearchActivity(BaseModel):
    total_searches: int
    avg_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    by_day: list[SearchDay]
    # The requesting user's own most frequent searches — other users' query
    # text is never exposed.
    my_top_queries: list[TopItem]


class SystemStats(BaseModel):
    """Admin only — None for everyone else."""

    indexed_chunks: int
    total_users: int
    rewrite_searches: int  # searches since this backend process started
    rewrite_timeouts: int
    rewrite_timeout_rate: float | None = None  # 0-1, None before any search


class AnalyticsInsights(BaseModel):
    """Every field belongs to one page section (see INSIGHT_SECTIONS). A
    section whose data could not be computed is left None and its key is
    listed in `errors`, so the rest of the page still renders."""

    total_cases: int | None = None
    courts_count: int | None = None
    year_from: int | None = None
    year_to: int | None = None
    statutes_referenced: int | None = None
    cases_without_court: int | None = None
    cases_without_date: int | None = None
    case_trends: list[CaseTrend] | None = None
    top_courts: list[CourtDistribution] | None = None
    outcomes: list[OutcomeShare] | None = None
    top_acts: list[TopItem] | None = None
    top_articles: list[TopItem] | None = None
    top_provisions: list[TopItem] | None = None
    top_concepts: list[TopItem] | None = None
    provision_graph: ProvisionGraph | None = None
    research: ResearchActivity | None = None
    system: SystemStats | None = None
    errors: list[str] = []


# Section keys used in AnalyticsInsights.errors (the frontend shows Try Again
# on exactly these cards).
INSIGHT_SECTIONS = (
    "summary", "timeline", "courts", "statutes", "outcomes", "concepts", "provision_graph", "research", "system",
)
