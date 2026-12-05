"""The 60 s signed-in-user cache: TTL, size bound, invalidation, and that
get_current_user skips the users lookup on a hit. Fakes only."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import update

from app.core import user_cache
from app.models.user import User


def _user(**kw):
    base = dict(id=uuid.uuid4(), email="a@example.com", username="asha", full_name="Asha Mehta",
                hashed_password="$2b$secret", is_active=True, is_verified=True, is_admin=False,
                created_at=datetime(2026, 1, 1, tzinfo=timezone.utc), updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    base.update(kw)
    return User(**base)


class FakeSession:
    def __init__(self):
        self.merged = []

    async def merge(self, obj, load=True):
        assert load is False  # attached without a query
        self.merged.append(obj)
        return obj


@pytest.fixture(autouse=True)
def _clean():
    user_cache.clear()
    yield
    user_cache.clear()


@pytest.mark.asyncio
async def test_hit_returns_a_fresh_copy_without_the_password_hash():
    u = _user()
    user_cache.put(u)
    s = FakeSession()
    got = await user_cache.get_attached(str(u.id), s)
    assert got is not u and got.id == u.id and got.full_name == "Asha Mehta" and got.is_admin is False
    assert "hashed_password" not in got.__dict__  # loaded from the DB if ever needed
    assert s.merged == [got]


@pytest.mark.asyncio
async def test_entries_expire_after_the_ttl(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(user_cache.time, "monotonic", lambda: now[0])
    u = _user()
    user_cache.put(u)
    now[0] += user_cache.USER_CACHE_TTL_SECONDS - 1
    assert await user_cache.get_attached(str(u.id), FakeSession()) is not None
    now[0] += 2
    assert await user_cache.get_attached(str(u.id), FakeSession()) is None


@pytest.mark.asyncio
async def test_size_is_bounded_least_recently_used_first(monkeypatch):
    monkeypatch.setattr(user_cache, "USER_CACHE_MAX_ENTRIES", 2)
    a, b, c = _user(), _user(), _user()
    user_cache.put(a); user_cache.put(b)
    await user_cache.get_attached(str(a.id), FakeSession())  # a is now most recent
    user_cache.put(c)
    assert await user_cache.get_attached(str(b.id), FakeSession()) is None
    assert await user_cache.get_attached(str(a.id), FakeSession()) is not None
    assert await user_cache.get_attached(str(c.id), FakeSession()) is not None


@pytest.mark.asyncio
async def test_admin_status_change_drops_the_user():
    u, other = _user(), _user()
    user_cache.put(u); user_cache.put(other)
    # What SQLAlchemy hands the after_flush hook when is_admin was changed.
    user_cache._drop_flushed_users(SimpleNamespace(dirty={u}, deleted=set()), None)
    assert await user_cache.get_attached(str(u.id), FakeSession()) is None
    assert await user_cache.get_attached(str(other.id), FakeSession()) is not None


@pytest.mark.asyncio
async def test_bulk_update_of_users_clears_the_cache():
    from sqlalchemy import inspect

    u = _user()
    user_cache.put(u)
    state = SimpleNamespace(is_update=True, is_delete=False, bind_mapper=inspect(User), statement=update(User))
    user_cache._drop_on_bulk_user_write(state)
    assert await user_cache.get_attached(str(u.id), FakeSession()) is None


def test_hooks_are_registered_on_every_session():
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    assert event.contains(Session, "after_flush", user_cache._drop_flushed_users)
    assert event.contains(Session, "do_orm_execute", user_cache._drop_on_bulk_user_write)


@pytest.mark.asyncio
async def test_get_current_user_skips_the_lookup_on_a_hit(monkeypatch):
    from app.api.v1.endpoints import auth
    from app.core.security import create_access_token, credential_stamp

    u = _user()
    lookups = []

    async def fake_get_by_id(self, user_id):
        lookups.append(user_id)
        return u

    monkeypatch.setattr(auth.UserService, "get_by_id", fake_get_by_id)
    token = create_access_token(str(u.id), stamp=credential_stamp(u.hashed_password))
    s = FakeSession()
    first = await auth.get_current_user(token=token, db=s)
    second = await auth.get_current_user(token=token, db=s)
    assert lookups == [str(u.id)]  # one DB lookup for two requests
    assert first.id == second.id == u.id


@pytest.mark.asyncio
async def test_inactive_cached_user_is_still_rejected(monkeypatch):
    from fastapi import HTTPException

    from app.api.v1.endpoints import auth
    from app.core.security import create_access_token, credential_stamp

    u = _user(is_active=False)
    user_cache.put(u)
    with pytest.raises(HTTPException) as e:
        await auth.get_current_user(
            token=create_access_token(str(u.id), stamp=credential_stamp(u.hashed_password)), db=FakeSession()
        )
    assert e.value.status_code == 400
