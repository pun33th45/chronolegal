"""POST /search/: the search_logs row is written after the response, in its
own session, and a failed write never fails the search. Fakes only."""

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.schemas.search import SearchResponse, SearchResult
from app.services.legal.search_log_service import SearchLogService

USER = SimpleNamespace(id=uuid.uuid4(), is_admin=False, is_active=True)


def _response():
    r = lambda rank, rel, sim: SearchResult(  # noqa: E731
        case_id="c", case_name="D.K. Basu", chunk_content="…", similarity_score=sim, relevance_score=rel, rank=rank
    )
    return SearchResponse(query="q", rewritten_query="q", results=[r(1, 0.97, 0.61), r(2, 0.40, 0.70)],
                          total_results=2, search_type="hybrid", latency_ms=0)


def test_search_logged_in_background_with_the_relevance_score():
    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    async def _db():
        yield None

    async def fake_search(self, **kw):
        return _response()

    logged = []

    async def fake_log(**fields):
        logged.append(fields)

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: USER
    try:
        with patch("app.api.v1.endpoints.search.SearchService.search", fake_search), patch.object(
            SearchLogService, "log_in_background", staticmethod(fake_log)
        ):
            res = TestClient(app).post("/api/v1/search/", json={"query": "arrest memo", "top_k": 2})
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    assert [r["relevance_score"] for r in res.json()["results"]] == [0.97, 0.40]
    assert len(logged) == 1
    assert logged[0]["user_id"] == USER.id and logged[0]["top_score"] == 0.97 and logged[0]["result_count"] == 2


@pytest.mark.asyncio
async def test_background_write_failure_is_logged_not_raised(monkeypatch):
    import app.core.database as database
    import app.services.legal.search_log_service as mod

    class Boom:
        async def __aenter__(self):
            raise ConnectionError("database unreachable")

        async def __aexit__(self, *a):
            return False

    errors = []
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: Boom())
    monkeypatch.setattr(mod.logger, "error", lambda msg: errors.append(msg))
    await SearchLogService.log_in_background(user_id=USER.id, query="q")  # must not raise
    assert len(errors) == 1 and "search_logs write failed" in errors[0]


@pytest.mark.asyncio
async def test_background_write_uses_its_own_session_and_commits(monkeypatch):
    import app.core.database as database

    class FakeSession:
        def __init__(self):
            self.added, self.committed = [], False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def add(self, obj):
            self.added.append(obj)

        async def flush(self):
            pass

        async def commit(self):
            self.committed = True

    s = FakeSession()
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: s)
    await SearchLogService.log_in_background(user_id=USER.id, query="arrest memo", top_score=0.97)
    assert s.committed and s.added[0].query == "arrest memo" and s.added[0].top_score == 0.97
