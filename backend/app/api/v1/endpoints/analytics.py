from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.schemas.analytics import (
    AnalyticsDashboard,
    AnalyticsInsights,
    CaseTrend,
    CourtDistribution,
    DecisionTypeStats,
    TopItem,
)
from app.services.legal.access import retrieval_scope
from app.services.legal.analytics_service import AnalyticsService

router = APIRouter()


@router.get("/dashboard", response_model=AnalyticsDashboard)
async def get_analytics_dashboard(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = AnalyticsService(db)
    dashboard = await svc.get_dashboard(current_user)
    if not current_user.is_admin:
        dashboard.total_users = None  # a System figure: admins only
    return dashboard


@router.get("/insights", response_model=AnalyticsInsights)
async def get_analytics_insights(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Everything the Analytics page shows, in one request. `system`
    (indexed chunks, users, rewrite timeouts) is filled for admins only."""
    svc = AnalyticsService(db)
    scope = await retrieval_scope(db, current_user)
    return await svc.get_insights(current_user, is_admin=bool(current_user.is_admin), scope_key=scope.fingerprint)


@router.get("/top-acts", response_model=list[TopItem])
async def get_top_acts(
    limit: int = Query(default=20, ge=1, le=200),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = AnalyticsService(db)
    return await svc.get_top_acts(current_user, limit=limit)


@router.get("/top-courts", response_model=list[CourtDistribution])
async def get_top_courts(
    limit: int = Query(default=20, ge=1, le=200),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = AnalyticsService(db)
    return await svc.get_top_courts(current_user, limit=limit)


@router.get("/case-trends", response_model=list[CaseTrend])
async def get_case_trends(
    years: int = Query(default=20, ge=1, le=200),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = AnalyticsService(db)
    return await svc.get_case_trends(current_user, years=years)


@router.get("/decision-types", response_model=list[DecisionTypeStats])
async def get_decision_type_stats(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    svc = AnalyticsService(db)
    return await svc.get_decision_type_stats(current_user)
