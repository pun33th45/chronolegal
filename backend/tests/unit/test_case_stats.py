"""GET /cases/stats: the dashboard's corpus overview in one query.
Fakes only — no database."""

import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.services.legal.case_service import CaseService

USER = SimpleNamespace(id=uuid.uuid4(), is_admin=False, is_active=True)
STATS = {
    "total_judgments": 7,
    "courts": 1,
    "earliest_judgment_date": date(1978, 1, 25),
    "latest_judgment_date": date(2020, 12, 2),
    "last_indexed_at": datetime(2026, 10, 11, 6, 37, tzinfo=timezone.utc),
    "total_passages": 980,
}


def _client(stats=STATS, signed_in=True):
    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    class FakeCaseService:
        def __init__(self, db):
            pass

        async def get_stats(self, visible_for=None):
            return stats

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    if signed_in:
        app.dependency_overrides[get_current_user] = lambda: USER
    return app, patch("app.api.v1.endpoints.cases.CaseService", FakeCaseService)


def test_stats_endpoint_returns_the_overview():
    app, patcher = _client()
    try:
        with patcher:
            body = TestClient(app).get("/api/v1/cases/stats").json()
    finally:
        app.dependency_overrides.clear()
    assert (
        body["total_judgments"] == 7
        and body["courts"] == 1
        and body["total_passages"] == 980
    )
    assert body["earliest_judgment_date"] == "1978-01-25"
    assert body["latest_judgment_date"] == "2020-12-02"
    assert body["last_indexed_at"].startswith("2026-10-11T06:37")


def test_stats_route_is_not_shadowed_by_case_id():
    """/cases/stats must not be treated as a case called "stats"."""
    app, patcher = _client()
    try:
        with patcher:
            response = TestClient(app).get("/api/v1/cases/stats")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200 and "total_judgments" in response.json()


def test_stats_requires_sign_in():
    app, patcher = _client(signed_in=False)
    try:
        with patcher:
            assert TestClient(app).get("/api/v1/cases/stats").status_code == 401
    finally:
        app.dependency_overrides.clear()


async def test_stats_is_one_query_and_excludes_the_upload_placeholder_court():
    seen = {}

    class FakeDB:
        async def execute(self, statement):
            seen["sql"] = str(
                statement.compile(
                    dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
                )
            )
            return SimpleNamespace(
                one=lambda: (2, 1, date(1983, 8, 1), date(1996, 12, 18), None, None)
            )

    stats = await CaseService(FakeDB()).get_stats()
    sql = seen["sql"].lower()
    assert "count(distinct(legal_cases.court)) filter (where" in sql
    assert sql.count("select") == 1  # one query
    assert "'uploaded document'" in sql
    assert "full_text" not in sql
    assert (
        stats["total_judgments"] == 2
        and stats["courts"] == 1
        and stats["total_passages"] == 0
    )
