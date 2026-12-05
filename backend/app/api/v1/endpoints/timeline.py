import hashlib

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.middleware.rate_limit import llm_limit
from app.core.redis import cache
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.schemas.case import TimelineEvent
from app.services.ai.timeline_service import TimelineService
from app.services.legal.case_service import CaseService
from app.services.legal.access import readable_case

router = APIRouter()


@router.get("/{case_id}", response_model=list[TimelineEvent])
@llm_limit()
async def get_case_timeline(
    case_id: str,
    response: Response,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    # 404 unless this user may read the judgment, before any cache lookup.
    case = await readable_case(db, case_id, current_user, svc=CaseService(db))

    # A complete timeline is reused for the same judgment text: generating one
    # takes several LLM calls, each of which can hit the provider's rate limit.
    key = timeline_cache_key(case_id, case)
    cached = await cache.get(key)
    if cached:
        return [TimelineEvent(**e) for e in cached]

    timeline_svc = TimelineService()
    events = await timeline_svc.generate(case)
    # Some chunks failed (e.g. the LLM rate limit outlasted the retries): the
    # events are still returned, but flagged as partial rather than presented
    # as the whole judgment's timeline. Header value: "<failed>/<total>".
    # A partial timeline is never cached, so "Try again" really retries.
    if timeline_svc.failed_chunks:
        response.headers["X-Timeline-Incomplete"] = f"{timeline_svc.failed_chunks}/{timeline_svc.total_chunks}"
    elif events:
        await cache.set(key, [e.model_dump() for e in events], ttl=TIMELINE_CACHE_TTL)
    return events


TIMELINE_CACHE_TTL = 7 * 24 * 3600


def timeline_cache_key(case_id: str, case) -> str:
    text = case.full_text or case.summary or ""
    return f"timeline:v1:{case_id}:{hashlib.sha256(text.encode()).hexdigest()[:16]}"
