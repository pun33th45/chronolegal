"""Guards the opt-in allowlist of read-only routes (AUTOCOMMIT sessions, no
BEGIN/COMMIT round trips). Fakes only — no database.

Adding a route to READ_ONLY_ROUTES means auditing its handler AND every
service it calls for writes, then adding it to AUDITED below with a note."""

from types import SimpleNamespace

import pytest

from app.core import database
from app.core.database import READ_ONLY_ROUTES, ReadOnlySessionError, ReadOnlySessionLocal, is_read_only_request

AUDITED = {
    ("GET", "/api/v1/analytics/dashboard"): "one SELECT (AnalyticsService._dashboard_queries)",
    ("GET", "/api/v1/cases/"): "CaseService.list_cases: SELECT",
    ("GET", "/api/v1/cases/count"): "CaseService.count_cases: SELECT",
    ("GET", "/api/v1/cases/stats"): "CaseService.get_stats: SELECT",
    ("GET", "/api/v1/cases/{case_id}"): "CaseService.get_by_case_id: SELECT",
    ("GET", "/api/v1/chat/conversations"): "ConversationService.list_for_user: SELECT",
    ("GET", "/api/v1/search/filters"): "CaseService.get_filter_options: SELECT",
    ("POST", "/api/v1/search/"): "no DB in request; search_logs written by a background task in its own session",
}
# Known writers that must never be listed (GET routes that write included).
NEVER = {
    ("GET", "/api/v1/auth/google/callback"),
    ("POST", "/api/v1/documents/upload"),
    ("POST", "/api/v1/chat/"),
}


def _routes():
    from app.main import app

    return {(m, r.path) for r in app.routes if hasattr(r, "methods") for m in r.methods}


def test_allowlist_is_exactly_the_audited_set():
    assert set(READ_ONLY_ROUTES) == set(AUDITED)


def test_every_entry_matches_a_real_route():
    missing = set(READ_ONLY_ROUTES) - _routes()
    assert not missing, f"allowlisted but no such route: {missing}"


def test_known_writers_are_never_allowlisted():
    assert not (set(READ_ONLY_ROUTES) & NEVER)
    assert all(m in ("GET", "POST") for m, _ in READ_ONLY_ROUTES)


def _conn(method, path):
    return SimpleNamespace(scope={"method": method, "route": SimpleNamespace(path=path)})


def test_only_listed_method_and_path_get_a_read_only_session():
    assert is_read_only_request(_conn("GET", "/api/v1/cases/stats"))
    assert not is_read_only_request(_conn("DELETE", "/api/v1/cases/{case_id}"))  # same path, writing method
    assert not is_read_only_request(_conn("GET", "/api/v1/auth/google/callback"))
    assert not is_read_only_request(SimpleNamespace(scope={"method": "GET"}))  # no matched route


@pytest.mark.asyncio
async def test_get_db_session_kinds():
    ro = database.get_db(_conn("GET", "/api/v1/cases/stats"))
    s = await ro.__anext__()
    assert isinstance(s.sync_session, database._ReadOnlySession)
    await ro.aclose()

    rw = database.get_db(_conn("POST", "/api/v1/documents/upload"))
    s = await rw.__anext__()
    assert not isinstance(s.sync_session, database._ReadOnlySession)
    await rw.aclose()


@pytest.mark.asyncio
async def test_read_only_session_refuses_orm_writes():
    from app.models.search_log import SearchLog

    async with ReadOnlySessionLocal() as s:
        s.add(SearchLog(query="should never be written"))
        with pytest.raises(ReadOnlySessionError):
            await s.flush()
