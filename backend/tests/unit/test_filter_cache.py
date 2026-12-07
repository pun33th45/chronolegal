"""GET /search/filters cache: served from memory, cleared once a change to
legal_cases is COMMITTED (upload, delete), kept on rollback. Fakes only —
the session events are driven through a real Session with no database."""

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.case import LegalCase
from app.services.legal import filter_cache

OPTIONS = {"courts": ["Supreme Court of India"], "judges": ["A.S. Anand"], "acts": [], "decision_types": []}


@pytest.fixture(autouse=True)
def _clean():
    filter_cache.invalidate()
    yield
    filter_cache.invalidate()


def _flush_and_end(change: str, end: str):
    """Fire the after_flush hook as SQLAlchemy would for an upload (new) or a
    delete (deleted) of a LegalCase, then commit or roll back."""
    s = Session()
    case = LegalCase(case_id="upload_x", case_name="X v. Y")
    fake = SimpleNamespace(new={case} if change == "new" else set(), dirty=set(),
                           deleted={case} if change == "deleted" else set(), info=s.info)
    filter_cache._note_case_changes(fake, None)
    (filter_cache._invalidate_after_commit if end == "commit" else filter_cache._forget_rolled_back_changes)(s)


@pytest.mark.parametrize("change", ["new", "deleted"])  # upload, delete
def test_committed_case_change_invalidates(change):
    filter_cache.put(OPTIONS)
    _flush_and_end(change, "commit")
    assert filter_cache.get() is None


def test_rolled_back_change_keeps_the_cache():
    filter_cache.put(OPTIONS)
    _flush_and_end("deleted", "rollback")
    assert filter_cache.get() == OPTIONS


def test_flush_alone_does_not_invalidate():
    filter_cache.put(OPTIONS)
    s = Session()
    filter_cache._note_case_changes(SimpleNamespace(new={LegalCase(case_id="a", case_name="a")}, dirty=set(),
                                                    deleted=set(), info=s.info), None)
    assert filter_cache.get() == OPTIONS  # not until the commit


def test_hooks_are_registered():
    from sqlalchemy import event

    assert event.contains(Session, "after_flush", filter_cache._note_case_changes)
    assert event.contains(Session, "after_commit", filter_cache._invalidate_after_commit)
    assert event.contains(Session, "after_rollback", filter_cache._forget_rolled_back_changes)


def test_expires_after_ttl(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(filter_cache.time, "monotonic", lambda: now[0])
    filter_cache.put(OPTIONS)
    now[0] += filter_cache.FILTER_CACHE_TTL_SECONDS + 1
    assert filter_cache.get() is None


def test_cached_lists_cannot_be_mutated_by_callers():
    filter_cache.put(OPTIONS)
    filter_cache.get()["courts"].append("tampered")
    assert filter_cache.get()["courts"] == ["Supreme Court of India"]


def test_endpoint_queries_once_then_serves_from_cache_until_invalidated():
    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    calls = []

    class FakeCaseService:
        def __init__(self, db):
            pass

        async def get_filter_options(self, visible_for=None):
            calls.append(1)
            return OPTIONS

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=uuid.uuid4(), is_admin=False)
    try:
        with patch("app.services.legal.case_service.CaseService", FakeCaseService):
            c = TestClient(app)
            assert c.get("/api/v1/search/filters").json() == OPTIONS
            assert c.get("/api/v1/search/filters").json() == OPTIONS
            assert len(calls) == 1
            _flush_and_end("new", "commit")  # an upload committed
            assert c.get("/api/v1/search/filters").json() == OPTIONS
            assert len(calls) == 2
    finally:
        app.dependency_overrides.clear()
