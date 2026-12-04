from loguru import logger
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import LegalCase
from app.models.search_log import SearchLog
from app.models.user import User
from app.schemas.case import UNKNOWN_COURT
from app.schemas.analytics import (
    AdminStats,
    AnalyticsDashboard,
    AnalyticsInsights,
    CaseTrend,
    CourtDistribution,
    DecisionTypeStats,
    ResearchActivity,
    SystemStats,
    TopItem,
)
from app.services.ai.embedding_service import EmbeddingService
from app.services.legal import filter_cache
from app.services.legal.access import VISIBLE_SQL, visible_params, visible_to
from app.services.legal.analytics_insights import outcome_shares, provision_graph, top_provisions

# Corpus-derived part of /analytics/insights (everything computed from
# legal_cases). Cleared with the filter cache on any committed upload/delete;
# other processes' writes show up within the TTL.
CORPUS_CACHE_TTL_SECONDS = 300.0
# One entry per set of readable judgments (access.Scope.fingerprint).
_corpus_cache: dict[str, tuple[float, dict]] = {}


def _invalidate_corpus_cache() -> None:
    _corpus_cache.clear()


def scoped_sql(sql: str) -> str:
    """`sql` restricted to what one user may see. Every `FROM legal_cases`
    reads only the judgments the user may read (services/legal/access.py)
    and every `FROM search_logs` only the user's own searches, unless
    :all_searches is true (administrators). Bind scoped_params(...).
    NOT MATERIALIZED keeps each reference an ordinary filtered scan (no copy
    of full_text)."""
    ctes = []
    if "FROM legal_cases" in sql:
        ctes.append("visible_cases AS NOT MATERIALIZED (SELECT * FROM legal_cases WHERE " + VISIBLE_SQL + ")")
    if "FROM search_logs" in sql:
        ctes.append(
            "visible_searches AS NOT MATERIALIZED (SELECT * FROM search_logs "
            "WHERE CAST(:all_searches AS boolean) OR user_id = CAST(:scope_user_id AS uuid))"
        )
    body = sql.replace("FROM legal_cases", "FROM visible_cases").replace("FROM search_logs", "FROM visible_searches")
    return ("WITH " + ", ".join(ctes) + " " + body) if ctes else body


def scoped_params(user, is_admin: bool) -> dict:
    return {
        **visible_params(user),
        "all_searches": bool(is_admin),
        "scope_user_id": str(getattr(user, "id", user)),
    }


filter_cache.on_invalidate(_invalidate_corpus_cache)


class AnalyticsService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_dashboard(self, user) -> AnalyticsDashboard:
        """Every dashboard figure in ONE SQL statement on the request's own
        connection. Supabase is ~0.45 s away per round trip from this backend
        and the queries themselves take ~2 ms, so round trips are the whole
        cost. The previous version ran 6 list queries on 6 extra pooled
        connections in parallel, and each new connection to the pooler costs
        6-10 s to open (and uses one of its 15 client slots)."""
        import asyncio

        embedder = EmbeddingService()
        d, total_embeddings = await asyncio.gather(
            self._dashboard_queries(user), embedder.get_collection_count()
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

    async def _dashboard_queries(self, user) -> dict:
        """All dashboard figures in one round trip, as a plain dict, over the
        judgments this user may read and (non-admins) their own searches."""
        import json

        is_admin = bool(getattr(user, "is_admin", False))
        row = (
            await self.db.execute(
                text(scoped_sql(self._DASHBOARD_SQL)),
                {"unknown_court": UNKNOWN_COURT, **scoped_params(user, is_admin)},
            )
        ).mappings().one()
        d = dict(row)
        for key in self._DASHBOARD_LISTS:
            if isinstance(d[key], str):  # asyncpg returns json as text
                d[key] = json.loads(d[key])
        return d

    # ─── /analytics/insights ────────────────────────────────────────────────

    # Search activity, the user's own frequent queries and the user count:
    # sent on every request (cheap, and changes with every search).
    _ACTIVITY_SQL = """
          (SELECT COUNT(*) FROM search_logs) AS total_searches,
          (SELECT AVG(latency_ms) FROM search_logs WHERE latency_ms IS NOT NULL) AS avg_latency,
          (SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)
             FROM search_logs WHERE latency_ms IS NOT NULL) AS p95_latency,
          (SELECT COALESCE(json_agg(json_build_array(d, cnt, lat) ORDER BY d), '[]')
             FROM (SELECT to_char((created_at AT TIME ZONE 'Asia/Kolkata')::date, 'YYYY-MM-DD') AS d,
                          COUNT(*) AS cnt, AVG(latency_ms) AS lat
                   FROM search_logs WHERE created_at >= NOW() - INTERVAL '365 days'
                   GROUP BY d) t) AS searches_by_day,
          (SELECT COALESCE(json_agg(json_build_array(q, cnt) ORDER BY cnt DESC, q), '[]')
             FROM (SELECT lower(btrim(query)) AS q, COUNT(*) AS cnt FROM search_logs
                   WHERE user_id = CAST(:user_id AS uuid) AND btrim(query) <> ''
                   GROUP BY q ORDER BY cnt DESC, q LIMIT 8) t) AS my_top_queries,
          (SELECT COUNT(*) FROM users) AS total_users
    """
    # Everything derived from legal_cases; cached between requests.
    _CORPUS_SQL = """
          (SELECT COUNT(*) FROM legal_cases) AS total_cases,
          (SELECT COUNT(*) FROM legal_cases
             WHERE court IS NULL OR court = :unknown_court) AS cases_without_court,
          (SELECT COUNT(*) FROM legal_cases WHERE judgment_date IS NULL) AS cases_without_date,
          (SELECT COUNT(DISTINCT court) FROM legal_cases
             WHERE court IS NOT NULL AND court <> :unknown_court) AS courts_count,
          (SELECT COUNT(DISTINCT v) FROM (SELECT unnest(acts) AS v FROM legal_cases) t) AS statutes_referenced,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT unnest(acts) AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE acts IS NOT NULL GROUP BY v ORDER BY cnt DESC, v LIMIT 10) t) AS top_acts,
          (SELECT COALESCE(json_agg(json_build_array(v, cnt) ORDER BY cnt DESC, v), '[]')
             FROM (SELECT court AS v, COUNT(*) AS cnt FROM legal_cases
                   WHERE court IS NOT NULL AND court <> :unknown_court
                   GROUP BY v ORDER BY cnt DESC, v LIMIT 10) t) AS top_courts,
          (SELECT COALESCE(json_agg(json_build_array(y, cnt) ORDER BY y), '[]')
             FROM (SELECT EXTRACT(YEAR FROM judgment_date)::int AS y, COUNT(*) AS cnt FROM legal_cases
                   WHERE judgment_date IS NOT NULL GROUP BY y) t) AS case_trends,
          (SELECT COALESCE(json_agg(json_build_array(
                    id::text, case_name, decision_type, outcome, sections,
                    extra_metadata->'constitutional_provisions',
                    COALESCE(jsonb_typeof(extra_metadata->'directions') = 'object', false))), '[]')
             FROM legal_cases) AS case_refs
    """
    _CORPUS_LISTS = ("top_acts", "top_courts", "case_trends", "case_refs")

    _ACTIVITY_LISTS = ("searches_by_day", "my_top_queries")
    _CORPUS_SECTIONS = ("summary", "timeline", "courts", "statutes", "outcomes", "concepts", "provision_graph")

    async def get_insights(self, user, is_admin: bool, scope_key: str) -> AnalyticsInsights:
        """The whole Analytics page, normally in ONE SQL statement (~0.45 s per
        round trip to Supabase); the corpus block is left out while cached.

        Sections fail independently: if the combined statement fails, the
        activity and corpus blocks are retried separately, and every section
        is built under its own guard. A failed section is logged, left None
        and named in `errors`, so the rest of the page still loads."""
        import asyncio
        import time

        errors: list[str] = []
        # Only judgments this user may read; search figures are the user's
        # own unless they are an administrator. The corpus block is cached
        # per readable set (scope_key, access.Scope.fingerprint).
        params = {"user_id": str(getattr(user, "id", user)), "unknown_court": UNKNOWN_COURT,
                  **scoped_params(user, is_admin)}
        hit = _corpus_cache.get(scope_key)
        corpus = hit[1] if hit and time.monotonic() < hit[0] else None

        async def chunk_count() -> int | None:
            # Indexed chunks are a System (admin) figure only.
            if not is_admin:
                return 0
            try:
                return await EmbeddingService().get_collection_count()
            except Exception:
                logger.exception("Analytics insights: indexed chunk count failed")
                return None

        async def queries() -> tuple[dict | None, dict | None]:
            lists = self._ACTIVITY_LISTS + (() if corpus else self._CORPUS_LISTS)
            sql = scoped_sql("SELECT" + self._ACTIVITY_SQL + ("" if corpus else "," + self._CORPUS_SQL))
            row = await self._select(sql, params, lists, "combined")
            if row is not None:
                return row, (None if corpus else row)
            # The combined statement failed: run each block alone so only the
            # broken one is lost.
            activity = await self._select(scoped_sql("SELECT" + self._ACTIVITY_SQL), params, self._ACTIVITY_LISTS, "activity")
            raw = None if corpus else await self._select(
                scoped_sql("SELECT" + self._CORPUS_SQL), params, self._CORPUS_LISTS, "corpus"
            )
            return activity, raw

        (activity, raw_corpus), indexed_chunks = await asyncio.gather(queries(), chunk_count())

        if corpus is None:
            if raw_corpus is None:
                errors.extend(self._CORPUS_SECTIONS)
                corpus = {}
            else:
                corpus, failed = self._build_corpus(raw_corpus)
                errors.extend(failed)
                if not failed:  # never cache a partial corpus
                    _corpus_cache[scope_key] = (time.monotonic() + CORPUS_CACHE_TTL_SECONDS, corpus)

        research = None
        if activity is None:
            errors.append("research")
        else:
            research = self._guard("research", errors, lambda: ResearchActivity(**self._build_research(activity)))

        system = None
        if is_admin:
            if activity is None or indexed_chunks is None:
                errors.append("system")
            else:
                system = self._guard("system", errors, lambda: SystemStats(**self._build_system(activity, indexed_chunks)))

        return AnalyticsInsights(**corpus, research=research, system=system, errors=errors)

    async def _select(self, sql: str, params: dict, lists: tuple[str, ...], name: str) -> dict | None:
        """One statement; None on failure. A failed statement aborts the
        transaction, so it is rolled back before the next one runs. This
        request only reads, so the rollback loses nothing — and unlike a
        SAVEPOINT it costs no extra round trips when the statement succeeds."""
        import json

        try:
            row = dict((await self.db.execute(text(sql), params)).mappings().one())
            for key in lists:
                if isinstance(row[key], str):  # asyncpg returns json as text
                    row[key] = json.loads(row[key])
            return row
        except Exception:
            logger.exception("Analytics insights: {} query failed", name)
            try:
                await self.db.rollback()
            except Exception:
                logger.exception("Analytics insights: rollback after the {} query failed", name)
            return None

    @staticmethod
    def _guard(section: str, errors: list[str], build):
        """Run one section's builder; on failure log it, record the section
        and return None."""
        try:
            return build()
        except Exception:
            logger.exception("Analytics insights: building section '{}' failed", section)
            errors.append(section)
            return None

    @staticmethod
    def _build_research(d: dict) -> dict:
        return {
            "total_searches": d["total_searches"],
            "avg_latency_ms": float(d["avg_latency"]) if d["avg_latency"] is not None else None,
            "p95_latency_ms": float(d["p95_latency"]) if d["p95_latency"] is not None else None,
            "by_day": [
                {"day": day, "count": c, "avg_latency_ms": float(lat) if lat is not None else None}
                for day, c, lat in d["searches_by_day"]
            ],
            "my_top_queries": [{"name": q, "count": c} for q, c in d["my_top_queries"]],
        }

    @staticmethod
    def _build_system(d: dict, indexed_chunks: int) -> dict:
        from app.services.ai.search_service import REWRITE_STATS

        n, t = REWRITE_STATS["searches"], REWRITE_STATS["timeouts"]
        return {
            "indexed_chunks": indexed_chunks,
            "total_users": d["total_users"],
            "rewrite_searches": n,
            "rewrite_timeouts": t,
            "rewrite_timeout_rate": round(t / n, 4) if n else None,
        }

    @classmethod
    def _build_corpus(cls, d: dict) -> tuple[dict, list[str]]:
        """Corpus sections, each built independently. Returns the fields that
        could be built and the keys of the sections that failed."""
        out: dict = {}
        failed: list[str] = []

        def part(section: str, build) -> None:
            # Validate the section on its own, so one bad value can't fail
            # the whole response when AnalyticsInsights is built.
            def validated() -> dict:
                value = build()
                AnalyticsInsights(**value)
                return value

            value = cls._guard(section, failed, validated)
            if value is not None:
                out.update(value)

        def summary() -> dict:
            years = [y for y, _ in d["case_trends"]]
            return {
                "total_cases": d["total_cases"],
                "courts_count": d["courts_count"],
                "year_from": min(years) if years else None,
                "year_to": max(years) if years else None,
                "statutes_referenced": d["statutes_referenced"],
                "cases_without_court": d["cases_without_court"],
                "cases_without_date": d["cases_without_date"],
            }

        def courts() -> dict:
            total = d["total_cases"] or 0
            return {"top_courts": [
                {"court": n, "count": c, "percentage": round(c / total * 100, 1) if total else 0}
                for n, c in d["top_courts"]
            ]}

        part("summary", summary)
        part("timeline", lambda: {"case_trends": [{"year": y, "count": c} for y, c in d["case_trends"]]})
        part("courts", courts)
        part("statutes", lambda: {"top_acts": [{"name": n, "count": c} for n, c in d["top_acts"]]})

        refs_failed: list[str] = []
        cases = cls._guard("case_refs", refs_failed, lambda: [
            {
                "id": cid, "name": name, "decision_type": dt, "outcome": oc,
                "sections": secs or [], "articles": arts if isinstance(arts, list) else [],
                "has_directions": bool(has_dir),
            }
            for cid, name, dt, oc, secs, arts, has_dir in d["case_refs"]
        ])
        if cases is None:
            failed.extend(("outcomes", "concepts", "provision_graph"))
        else:
            part("outcomes", lambda: {"outcomes": outcome_shares(cases)})
            part("concepts", lambda: top_provisions(cases))
            part("provision_graph", lambda: {"provision_graph": provision_graph(cases)})
        return out, failed

    async def get_top_acts(self, user, limit: int = 20) -> list[TopItem]:
        result = await self.db.execute(
            text(
                f"""
                SELECT unnest(acts) AS act, COUNT(*) AS cnt
                FROM legal_cases
                WHERE acts IS NOT NULL AND {VISIBLE_SQL}
                GROUP BY act
                ORDER BY cnt DESC
                LIMIT :limit
            """
            ),
            {"limit": limit, **visible_params(user)},
        )
        return [TopItem(name=row.act, count=row.cnt) for row in result.all()]

    async def get_top_courts(self, user, limit: int = 20) -> list[CourtDistribution]:
        total = await self._count_where(visible_to(user))
        result = await self.db.execute(
            select(LegalCase.court, func.count(LegalCase.id).label("cnt"))
            .where(LegalCase.court.isnot(None), LegalCase.court != UNKNOWN_COURT, visible_to(user))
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

    async def get_case_trends(self, user, years: int | None = 20) -> list[CaseTrend]:
        """Judgments per year; `years=None` covers all recorded years."""
        result = await self.db.execute(
            text(
                f"""
                SELECT EXTRACT(YEAR FROM judgment_date)::int AS year, COUNT(*) AS cnt
                FROM legal_cases
                WHERE judgment_date IS NOT NULL AND {VISIBLE_SQL}
                  AND (CAST(:years AS int) IS NULL
                       OR EXTRACT(YEAR FROM judgment_date) >= EXTRACT(YEAR FROM NOW()) - :years)
                GROUP BY year
                ORDER BY year
            """
            ),
            {"years": years, **visible_params(user)},
        )
        return [CaseTrend(year=row.year, count=row.cnt) for row in result.all()]

    async def get_decision_type_stats(self, user) -> list[DecisionTypeStats]:
        total = await self._count_where(visible_to(user))
        result = await self.db.execute(
            select(LegalCase.decision_type, func.count(LegalCase.id).label("cnt"))
            .where(LegalCase.decision_type.isnot(None), visible_to(user))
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
