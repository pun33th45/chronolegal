import time

from fastapi import APIRouter, BackgroundTasks, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.schemas.search import SearchRequest, SearchResponse
from app.services.ai.search_service import SearchService
from app.services.legal.access import retrieval_scope
from app.services.legal.search_log_service import SearchLogService

router = APIRouter()


@router.post("/", response_model=SearchResponse)
async def semantic_search(
    payload: SearchRequest,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    start = time.perf_counter()
    svc = SearchService()
    results = await svc.search(
        query=payload.query,
        filters=payload.filters,
        top_k=payload.top_k,
        search_type=payload.search_type,
        scope=await retrieval_scope(db, current_user),
    )
    latency_ms = int((time.perf_counter() - start) * 1000)

    # Logged after the response is sent, in its own session (failures are
    # logged, never surfaced): the request itself then makes no writes.
    top = results.results[0] if results.results else None
    background_tasks.add_task(
        SearchLogService.log_in_background,
        user_id=current_user.id,
        query=payload.query,
        rewritten_query=results.rewritten_query,
        result_count=results.total_results,
        top_score=(top.relevance_score if top.relevance_score is not None else top.similarity_score) if top else None,
        latency_ms=latency_ms,
        search_type=payload.search_type,
    )

    results.latency_ms = latency_ms
    return results


@router.get("/suggestions")
async def search_suggestions(
    q: str = Query(min_length=2),
    limit: int = Query(default=5, le=10),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = SearchService()
    return await svc.get_suggestions(q, limit=limit, scope=await retrieval_scope(db, current_user))


@router.get("/filters")
async def get_available_filters(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services.legal.case_service import CaseService

    from app.services.legal import filter_cache

    # Options come only from judgments this user can read; cached per
    # readable set.
    key = (await retrieval_scope(db, current_user)).fingerprint
    cached = filter_cache.get(key)
    if cached is not None:
        return cached
    options = await CaseService(db).get_filter_options(visible_for=current_user)
    filter_cache.put(options, key)
    return options
