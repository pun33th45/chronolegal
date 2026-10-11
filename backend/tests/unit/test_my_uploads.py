"""`mine=true` on the case list/count: only the signed-in user's uploads.
No real database — the service is replaced and the SQL filter compiled."""

import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

USER = SimpleNamespace(id=uuid.uuid4(), is_admin=False, is_active=True)


@pytest.fixture
def calls():
    seen = []

    class FakeCaseService:
        def __init__(self, db):
            pass

        async def list_cases(self, **kw):
            seen.append(("list", kw))
            return []

        async def count_cases(self, **kw):
            seen.append(("count", kw))
            return 0

    from app.api.v1.endpoints.auth import get_current_user
    from app.core.database import get_db
    from app.main import app

    async def _db():
        yield None

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: USER
    with patch("app.api.v1.endpoints.cases.CaseService", FakeCaseService):
        yield SimpleNamespace(client=TestClient(app), seen=seen)
    app.dependency_overrides.clear()


def test_mine_filters_list_and_count_to_the_signed_in_user(calls):
    calls.client.get("/api/v1/cases/?mine=true")
    calls.client.get("/api/v1/cases/count?mine=true")
    assert [kw["uploaded_by"] for _, kw in calls.seen] == [USER.id, USER.id]


def test_without_mine_the_whole_corpus_is_listed(calls):
    calls.client.get("/api/v1/cases/")
    calls.client.get("/api/v1/cases/count")
    assert [kw["uploaded_by"] for _, kw in calls.seen] == [None, None]


def test_owner_cannot_be_chosen_by_the_request(calls):
    other = uuid.uuid4()
    calls.client.get(f"/api/v1/cases/?mine=true&uploaded_by={other}&user_id={other}")
    assert calls.seen[0][1]["uploaded_by"] == USER.id


def test_filter_is_an_escaped_prefix_on_the_upload_id():
    from app.services.legal.case_service import CaseService

    uid = uuid.UUID("12345678-1234-5678-1234-567812345678")
    sql = CaseService._uploaded_by(uid).compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )
    text = str(sql)
    # "_" is a LIKE wildcard; it must be escaped so only this user's ids match.
    assert "LIKE 'upload/_12345678-1234-5678-1234-567812345678/_' || '%" in text
    assert "ESCAPE '/'" in text
