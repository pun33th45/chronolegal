import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, AliasPath, BaseModel, Field

from app.services.ai.judge_names import normalize_judges

# The bench as shown to users: honorifics stripped, duplicate mentions of one
# judge merged ("Dr. Anand, J." + "A.S. Anand"). Stored values are untouched
# until scripts/backfill_judges.py is applied.
Bench = Annotated[list[str] | None, AfterValidator(lambda v: None if v is None else (normalize_judges(v) or None))]


class LegalEntityExtraction(BaseModel):
    judges: list[str] = []
    courts: list[str] = []
    acts: list[str] = []
    sections: list[str] = []
    lawyers: list[str] = []
    organizations: list[str] = []
    dates: list[str] = []
    locations: list[str] = []
    parties: list[str] = []


class TimelineEvent(BaseModel):
    date: str
    event: str
    description: str | None = None


class CaseChunkRead(BaseModel):
    id: uuid.UUID
    chunk_index: int
    content: str
    page_number: int | None = None
    start_char: int | None = None
    end_char: int | None = None
    chroma_id: str | None = None

    model_config = {"from_attributes": True}


# Stored as LegalCase.court when entity extraction finds no court in an
# uploaded judgment. It marks "court unknown" — it is not a court name.
UNKNOWN_COURT = "Uploaded Document"


class CasePassageRead(BaseModel):
    """One retrieved passage, for citation "View Source" navigation."""

    chunk_index: int
    content: str
    section_header: str | None = None
    page_number: int | None = None
    start_char: int | None = None
    end_char: int | None = None


class LegalCaseSummary(BaseModel):
    id: uuid.UUID
    case_id: str
    case_name: str
    court: str | None = None
    judges: Bench = None
    judgment_date: date | None = None
    acts: list[str] | None = None
    decision_type: str | None = None
    summary: str | None = None
    citation_count: int = 0
    # Knowledge-base management fields (Knowledge Base page) — additive,
    # existing consumers of this schema (Dashboard recent cases, Search
    # results) are unaffected since they simply don't use these fields.
    chunk_count: int = 0
    is_embedded: bool = False
    source_file: str | None = None
    created_at: datetime

    # Whether the requesting user may delete it (uploader or admin).
    can_delete: bool = False

    model_config = {"from_attributes": True}


class SimilarCaseResult(BaseModel):
    """What SearchService.find_similar_cases actually returns — a
    similarity-ranked summary from vector search metadata, not a full
    LegalCase record (no id/judges/judgment_date are available there)."""

    case_id: str
    case_name: str
    court: str | None = None
    similarity_score: float


class LegalCaseRead(BaseModel):
    id: uuid.UUID
    case_id: str
    case_name: str
    case_number: str | None = None
    petitioner: str | None = None
    respondent: str | None = None
    parties: list[str] | None = None
    court: str | None = None
    bench: str | None = None
    judges: Bench = None
    judgment_date: date | None = None
    acts: list[str] | None = None
    sections: list[str] | None = None
    keywords: list[str] | None = None
    full_text: str | None = None
    summary: str | None = None
    headnotes: str | None = None
    decision_type: str | None = None
    outcome: str | None = None
    # Read from extra_metadata (see app/services/ai/case_metadata.py).
    constitutional_provisions: list[str] | None = Field(
        default=None, validation_alias=AliasPath("extra_metadata", "constitutional_provisions")
    )
    core_issue: str | None = Field(default=None, validation_alias=AliasPath("extra_metadata", "core_issue"))
    directions: list[str] | None = Field(
        default=None, validation_alias=AliasPath("extra_metadata", "directions", "items")
    )
    directions_kind: str | None = Field(
        default=None, validation_alias=AliasPath("extra_metadata", "directions", "kind")
    )
    text_length: int | None = None
    cited_cases: list[str] | None = None
    citation_count: int = 0
    chunk_count: int = 0
    is_embedded: bool = False
    source_file: str | None = None
    created_at: datetime

    # Whether the requesting user may delete it (uploader or admin).
    can_delete: bool = False

    model_config = {"from_attributes": True}


class SummaryRequest(BaseModel):
    case_id: str
    summary_type: str = Field(
        default="concise",
        pattern=r"^(concise|detailed|bullet)$",
    )
    max_length: int = Field(default=500, ge=100, le=3000)


class SummaryResponse(BaseModel):
    case_id: str
    case_name: str
    summary_type: str
    summary: str
    generated_at: datetime
