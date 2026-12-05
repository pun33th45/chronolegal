import hashlib

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.rate_limit import llm_limit
from app.core.redis import cache
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.schemas.case import SummaryRequest, SummaryResponse
from app.services.ai.summary_service import SummaryService
from app.services.legal.case_service import CaseService
from app.services.legal.access import readable_case

router = APIRouter()


@router.post("/", response_model=SummaryResponse)
@llm_limit()
async def generate_summary(
    payload: SummaryRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    # 404 unless this user may read the judgment, before any cache lookup:
    # the cached summary is then only ever served to its readers.
    case = await readable_case(db, payload.case_id, current_user, svc=CaseService(db))

    # The same summary of the same judgment text is reused rather than
    # generated again (one LLM call each time, subject to rate limits).
    text = case.full_text or case.headnotes or case.summary or ""
    key = (
        f"summary:v1:{payload.case_id}:{payload.summary_type}:{payload.max_length}:"
        f"{hashlib.sha256(text.encode()).hexdigest()[:16]}"
    )
    cached = await cache.get(key)
    if cached:
        return SummaryResponse(**cached)

    summary_svc = SummaryService()
    result = await summary_svc.generate(
        case=case,
        summary_type=payload.summary_type,
        max_length=payload.max_length,
    )
    if text.strip() and result.summary.strip():
        await cache.set(key, result.model_dump(mode="json"), ttl=SUMMARY_CACHE_TTL)
    return result


SUMMARY_CACHE_TTL = 7 * 24 * 3600
