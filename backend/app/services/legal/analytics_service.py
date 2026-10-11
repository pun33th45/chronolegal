from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import LegalCase
from app.models.search_log import SearchLog
from app.models.user import User
from app.schemas.case import UNKNOWN_COURT
from app.schemas.analytics import (
    AdminStats,
    AnalyticsDashboard,
    CaseTrend,
    CourtDistribution,
    DecisionTypeStats,
    TopItem,
)
from app.services.ai.embedding_service import EmbeddingService


class AnalyticsService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_dashboard(self) -> AnalyticsDashboard:
        """Every dashboard figure in ONE SQL statement on the request's own
        connection. Supabase is ~0.45 s away per round trip from this backend
        and the queries themselves take ~2 ms, so round trips are the whole
        cost. The previous version ran 6 list queries on 6 extra pooled
        connections in parallel, and each new connection to the pooler costs
        6-10 s to open (and uses one of its 15 client slots)."""
        import asyncio

        embedder = EmbeddingService()
        d, total_embeddings = await asyncio.gather(
            self._dashboard_queries(), embedder.get_collection_count()
        )
        total = d["total_cases"]

        def pct(n: int) -> float:
            return round(n / total * 100, 2) if total else 0

        return AnalyticsDashboard(
            total_cases=total,
            total_embeddings=total_embeddings,
            total_users=d["total_users"],
            total_searches=d["total_searches"],
            top_acts=[TopItem(name=n, count=c) for n, c in d["top_acts"]],
            top_courts=[CourtDistribution(court=n, count=c, percentage=pct(c)) for n, c in d["top_courts"]],
            top_judges=[TopItem(name=n, count=c) for n, c in d["top_judges"]],
            top_keywords=[TopItem(name=n, count=c) for n, c in d["top_keywords"]],
            # The corpus is historical (landmark judgments from the 1970s
            # on), so the dashboard timeline covers every recorded year.
            case_trends=[CaseTrend(year=y, count=c) for y, c in d["case_trends"]],
            decision_types=[
                DecisionTypeStats(decision_type=n, count=c, percentage=pct(c)) for n, c in d["decision_types"]
            ],
            cases_without_court=d["cases_without_court"],
            cases_without_date=d["cases_without_date"],
            avg_text_length=float(d["avg_text_length"] or 0),
            avg_search_latency_ms=float(d["avg_latency"] or 0),
            storage_used_mb=0.0,
        )

    # Same filters and ordering as get_top_acts/get_top_courts/... below
    # (kept for their own endpoints); lists come back as [[name, count], ...].
    _DASHBOARD_SQL = """
        SELECT
          (SELECT COUNT(*) FROM legal_cases) AS total_cases,
          (SELECT COUNT(*) FROM users) AS total_users,
          (SELECT COUNT(*) FROM search_logs) AS total_searches,
          (SELECT COUNT(*) FROM legal_cases
             WHERE court IS NULL OR court = :unknown_court) AS cases_without_court,
          (SELECT COUNT(*) FROM legal_cases WHERE judgment_date IS NULL) AS cases_without_date,
          (SELECT AVG(text_length) FROM legal_cases WHERE text_length IS NOT NULL) AS avg_text_length,
          (SELECT AVG(latency_ms) FROM search_logs WHERE latency_ms IS NOT NULL) AS avg_latency,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT unnest(acts) AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE acts IS NOT NULL GROUP BY v ORDER BY cnt DESC, v LIMIT 10) t) AS top_acts,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT court AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE court IS NOT NULL AND court <> :unknown_court
                   GROUP BY v ORDER BY cnt DESC, v LIMIT 10) t) AS top_courts,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT unnest(judges) AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE judges IS NOT NULL GROUP BY v ORDER BY cnt DESC, v LIMIT 10) t) AS top_judges,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT unnest(keywords) AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE keywords IS NOT NULL GROUP BY v ORDER BY cnt DESC, v LIMIT 20) t) AS top_keywords,
          (SELECT COALESCE(json_agg(json_build_array(y, cnt) ORDER BY y), '[]')
             FROM (SELECT EXTRACT(YEAR FROM judgment_date)::int AS y, COUNT(*) AS cnt FROM legal_cases
                   WHERE judgment_date IS NOT NULL GROUP BY y) t) AS case_trends,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT decision_type AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE decision_type IS NOT NULL GROUP BY v) t) AS decision_types
    """
    _DASHBOARD_LISTS = ("top_acts", "top_courts", "top_judges", "top_keywords", "case_trends", "decision_types")

    async def _dashboard_queries(self) -> dict:
        """All dashboard figures in one round trip, as a plain dict."""
        import json

        row = (
            await self.db.execute(text(self._DASHBOARD_SQL), {"unknown_court": UNKNOWN_COURT})
        ).mappings().one()
        d = dict(row)
        for key in self._DASHBOARD_LISTS:
            if isinstance(d[key], str):  # asyncpg returns json as text
                d[key] = json.loads(d[key])
        return d

    async def get_top_acts(self, limit: int = 20) -> list[TopItem]:
        result = await self.db.execute(
            text(
                """
                SELECT unnest(acts) AS act, COUNT(*) AS cnt
                FROM legal_cases
                WHERE acts IS NOT NULL
                GROUP BY act
                ORDER BY cnt DESC
                LIMIT :limit
            """
            ),
            {"limit": limit},
        )
        return [TopItem(name=row.act, count=row.cnt) for row in result.all()]

    async def get_top_courts(self, limit: int = 20) -> list[CourtDistribution]:
        total = await self._count(LegalCase)
        result = await self.db.execute(
            select(LegalCase.court, func.count(LegalCase.id).label("cnt"))
            .where(LegalCase.court.isnot(None), LegalCase.court != UNKNOWN_COURT)
            .group_by(LegalCase.court)
            .order_by(func.count(LegalCase.id).desc())
            .limit(limit)
        )
        rows = result.all()
        return [
            CourtDistribution(
                court=row.court,
                count=row.cnt,
                percentage=round(row.cnt / total * 100, 2) if total else 0,
            )
            for row in rows
        ]

    async def get_top_judges(self, limit: int = 20) -> list[TopItem]:
        result = await self.db.execute(
            text(
                """
                SELECT unnest(judges) AS judge, COUNT(*) AS cnt
                FROM legal_cases
                WHERE judges IS NOT NULL
                GROUP BY judge
                ORDER BY cnt DESC
                LIMIT :limit
            """
            ),
            {"limit": limit},
        )
        return [TopItem(name=row.judge, count=row.cnt) for row in result.all()]

    async def get_top_keywords(self, limit: int = 20) -> list[TopItem]:
        result = await self.db.execute(
            text(
                """
                SELECT unnest(keywords) AS kw, COUNT(*) AS cnt
                FROM legal_cases
                WHERE keywords IS NOT NULL
                GROUP BY kw
                ORDER BY cnt DESC
                LIMIT :limit
            """
            ),
            {"limit": limit},
        )
        return [TopItem(name=row.kw, count=row.cnt) for row in result.all()]

    async def get_case_trends(self, years: int | None = 20) -> list[CaseTrend]:
        """Judgments per year; `years=None` covers all recorded years."""
        result = await self.db.execute(
            text(
                """
                SELECT EXTRACT(YEAR FROM judgment_date)::int AS year, COUNT(*) AS cnt
                FROM legal_cases
                WHERE judgment_date IS NOT NULL
                  AND (CAST(:years AS int) IS NULL
                       OR EXTRACT(YEAR FROM judgment_date) >= EXTRACT(YEAR FROM NOW()) - :years)
                GROUP BY year
                ORDER BY year
            """
            ),
            {"years": years},
        )
        return [CaseTrend(year=row.year, count=row.cnt) for row in result.all()]

    async def get_decision_type_stats(self) -> list[DecisionTypeStats]:
        total = await self._count(LegalCase)
        result = await self.db.execute(
            select(LegalCase.decision_type, func.count(LegalCase.id).label("cnt"))
            .where(LegalCase.decision_type.isnot(None))
            .group_by(LegalCase.decision_type)
            .order_by(func.count(LegalCase.id).desc())
        )
        return [
            DecisionTypeStats(
                decision_type=row.decision_type,
                count=row.cnt,
                percentage=round(row.cnt / total * 100, 2) if total else 0,
            )
            for row in result.all()
        ]

    async def get_admin_stats(self) -> AdminStats:
        total_cases = await self._count(LegalCase)
        embedded_result = await self.db.execute(
            select(func.count(LegalCase.id)).where(
                LegalCase.is_embedded
                == True  # noqa: E712 -- SQLAlchemy column, not a bool
            )
        )
        embedded = embedded_result.scalar_one() or 0

        from app.models.case import CaseChunk

        total_chunks = await self._count(CaseChunk)
        total_users = await self._count(User)
        total_searches = await self._count(SearchLog)

        embedder = EmbeddingService()
        chroma_count = await embedder.get_collection_count()

        avg_latency_result = await self.db.execute(
            select(func.avg(SearchLog.latency_ms)).where(
                SearchLog.latency_ms.isnot(None)
            )
        )
        avg_latency = float(avg_latency_result.scalar_one() or 0)

        return AdminStats(
            total_cases=total_cases,
            embedded_cases=embedded,
            pending_embedding=total_cases - embedded,
            total_chunks=total_chunks,
            chroma_collection_count=chroma_count,
            total_users=total_users,
            active_users_today=0,
            total_searches_today=total_searches,
            avg_latency_ms=avg_latency,
            cache_hit_rate=0.0,
            storage_used_mb=0.0,
        )

    async def _count(self, model) -> int:
        result = await self.db.execute(select(func.count(model.id)))
        return result.scalar_one() or 0

    async def _count_where(self, condition) -> int:
        result = await self.db.execute(select(func.count(LegalCase.id)).where(condition))
        return result.scalar_one() or 0
