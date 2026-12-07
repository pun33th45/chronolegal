"""A password change ends every earlier session (master plan A1, A4).

Tokens carry a credential stamp ("cs"), an HMAC of the user's password hash.
get_current_user, /auth/refresh and the websocket reject a token whose stamp
is not the user's current one, so a new password invalidates every access and
refresh token issued before it. Fakes only; no database or Redis.
"""

import uuid
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import websocket as ws_mod
from app.api.v1.endpoints import auth
from app.core import user_cache
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    create_refresh_token,
    credential_stamp,
    decode_token,
    hash_password,
)
from app.models.user import User

OLD_HASH = "$2b$12$old-hash-for-tests"
NEW_HASH = "$2b$12$new-hash-for-tests"


def _user(hashed=OLD_HASH, active=True):
    return User(
        id=uuid.uuid4(),
        email="asha@example.com",
        username="asha",
        full_name="Asha",
        hashed_password=hashed,
        is_active=active,
        is_verified=True,
        is_admin=False,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _access(user, hashed=None):
    return create_access_token(
        str(user.id), stamp=credential_stamp(hashed or user.hashed_password)
    )


class FakeSession:
    commits = 0

    async def merge(self, obj, load=True):
        return obj

    async def commit(self):
        FakeSession.commits += 1


@pytest.fixture(autouse=True)
def _clean_cache():
    user_cache.clear()
    yield
    user_cache.clear()


def _serve(monkeypatch, user):
    """UserService.get_by_id returns the current state of `user`."""

    async def get_by_id(self, user_id):
        return user if str(user_id) == str(user.id) else None

    monkeypatch.setattr(auth.UserService, "get_by_id", get_by_id)


# ── The stamp itself ─────────────────────────────────────────────────────────


def test_stamp_changes_with_the_password_and_reveals_nothing_about_the_hash():
    assert credential_stamp(OLD_HASH) == credential_stamp(OLD_HASH)
    assert credential_stamp(OLD_HASH) != credential_stamp(NEW_HASH)
    assert (
        OLD_HASH not in credential_stamp(OLD_HASH)
        and len(credential_stamp(OLD_HASH)) == 32
    )
    # Re-hashing the same password yields a new salt, hence a new stamp.
    assert credential_stamp(hash_password("Same-pass-1")) != credential_stamp(
        hash_password("Same-pass-1")
    )


def test_issued_tokens_carry_the_current_stamp():
    u = _user()
    tokens = auth._issue_tokens(u)
    for t in (tokens.access_token, tokens.refresh_token):
        assert decode_token(t)["cs"] == credential_stamp(OLD_HASH)


# ── Access tokens (get_current_user) ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_access_token_works_until_the_password_changes(monkeypatch):
    u = _user()
    _serve(monkeypatch, u)
    token = _access(u)
    assert (await auth.get_current_user(token=token, db=FakeSession())).id == u.id

    u.hashed_password = NEW_HASH  # the password was changed
    user_cache.clear()  # what the bulk-UPDATE hook does in the same process
    with pytest.raises(HTTPException) as e:
        await auth.get_current_user(token=token, db=FakeSession())
    assert e.value.status_code == 401
    assert (await auth.get_current_user(token=_access(u), db=FakeSession())).id == u.id


@pytest.mark.asyncio
async def test_cached_user_is_checked_against_the_cached_stamp(monkeypatch):
    u = _user()
    _serve(monkeypatch, u)
    user_cache.put(u)  # stamp of OLD_HASH is cached
    stale = create_access_token(str(u.id), stamp=credential_stamp(NEW_HASH))
    with pytest.raises(HTTPException) as e:
        await auth.get_current_user(token=stale, db=FakeSession())
    assert e.value.status_code == 401


@pytest.mark.asyncio
async def test_token_without_a_stamp_is_rejected(monkeypatch):
    """Tokens issued before stamps existed: the user signs in once more."""
    u = _user()
    _serve(monkeypatch, u)
    with pytest.raises(HTTPException) as e:
        await auth.get_current_user(
            token=create_access_token(str(u.id)), db=FakeSession()
        )
    assert e.value.status_code == 401


# ── Endpoints: change-password and refresh ───────────────────────────────────


@pytest.fixture
def client(monkeypatch):
    from app.main import app

    async def fake_db():
        yield FakeSession()

    app.dependency_overrides[get_db] = fake_db
    yield TestClient(app, base_url="http://localhost:8000")
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def no_redis(monkeypatch):
    """Refresh-token denylist: nothing revoked, and rotation succeeds."""
    from app.core import redis as redis_mod

    async def exists_strict(key):
        return False

    async def set_(key, value, ttl=None):
        return True

    monkeypatch.setattr(redis_mod.cache, "exists_strict", exists_strict)
    monkeypatch.setattr(redis_mod.cache, "set", set_)


def test_change_password_ends_other_sessions_and_keeps_this_one(
    client, monkeypatch, no_redis
):
    u = _user()
    _serve(monkeypatch, u)
    old_access = _access(u)
    old_refresh = create_refresh_token(str(u.id), stamp=credential_stamp(OLD_HASH))

    async def change_password(self, user_id, current, new):
        assert current == "Old-pass-1" and new == "New-pass-12"
        u.hashed_password = NEW_HASH
        user_cache.clear()
        return NEW_HASH

    monkeypatch.setattr(auth.UserService, "change_password", change_password)
    r = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "Old-pass-1", "new_password": "New-pass-12"},
        headers={"Authorization": f"Bearer {old_access}"},
    )
    assert r.status_code == 200, r.text
    fresh = r.json()
    assert decode_token(fresh["access_token"])["cs"] == credential_stamp(NEW_HASH)

    def me(token):
        return client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

    assert me(old_access).status_code == 401  # every earlier session is over
    assert me(fresh["access_token"]).status_code == 200  # this one continues

    assert (
        client.post(
            "/api/v1/auth/refresh", json={"refresh_token": old_refresh}
        ).status_code
        == 401
    )
    r = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": fresh["refresh_token"]}
    )
    assert r.status_code == 200, r.text


def test_old_stamp_cached_during_the_change_is_dropped(client, monkeypatch, no_redis):
    """A request that re-caches the user between the UPDATE and its commit
    (so it still reads the old hash) must not keep old sessions alive."""
    u = _user()
    _serve(monkeypatch, u)
    old_access = _access(u)
    FakeSession.commits = 0

    async def change_password(self, user_id, current, new):
        stale = _user()
        stale.id = u.id  # the row as a concurrent request read it
        u.hashed_password = NEW_HASH
        user_cache.clear()  # the bulk-update hook
        user_cache.put(stale)  # concurrent re-cache before the commit
        return NEW_HASH

    monkeypatch.setattr(auth.UserService, "change_password", change_password)
    r = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "Old-pass-1", "new_password": "New-pass-12"},
        headers={"Authorization": f"Bearer {old_access}"},
    )
    assert r.status_code == 200, r.text
    assert FakeSession.commits >= 1  # committed before the tokens are returned
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {old_access}"}
        ).status_code
        == 401
    )


def test_wrong_current_password_changes_nothing(client, monkeypatch):
    from app.core.exceptions import ValidationError

    u = _user()
    _serve(monkeypatch, u)
    token = _access(u)

    async def change_password(self, user_id, current, new):
        raise ValidationError("Current password is incorrect")

    monkeypatch.setattr(auth.UserService, "change_password", change_password)
    r = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong", "new_password": "New-pass-12"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code in (400, 422)
    assert "access_token" not in r.text
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
        ).status_code
        == 200
    )


def test_refresh_token_without_a_stamp_is_rejected(client, monkeypatch, no_redis):
    u = _user()
    _serve(monkeypatch, u)
    r = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": create_refresh_token(str(u.id))}
    )
    assert r.status_code == 401


# ── Websocket ────────────────────────────────────────────────────────────────


class _Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["valid", "inactive", "stale", "unknown", "garbage"])
async def test_websocket_applies_the_same_rules(monkeypatch, case):
    u = _user(active=case != "inactive")

    async def get_by_id(self, user_id):
        return None if case == "unknown" else u

    monkeypatch.setattr(ws_mod, "AsyncSessionLocal", _Session)
    monkeypatch.setattr(ws_mod.UserService, "get_by_id", get_by_id)
    token = {
        "valid": _access(u),
        "inactive": _access(u),
        "stale": _access(u, hashed=NEW_HASH),
        "unknown": _access(u),
        "garbage": "not-a-jwt",
    }[case]
    got = await ws_mod._ws_user_id(token)
    assert got == (str(u.id) if case == "valid" else None)


@pytest.mark.asyncio
async def test_open_websocket_ends_when_the_session_is_revoked(monkeypatch):
    """The token is re-checked before each question: a password change
    after the socket opened stops it from being answered."""
    import json

    from fastapi import WebSocketDisconnect

    uid = str(uuid.uuid4())
    checks = []

    async def ws_user_id(token):
        checks.append(token)
        return uid if len(checks) == 1 else None  # revoked after connecting

    class Socket:
        def __init__(self):
            self.inbox = [json.dumps({"type": "chat", "message": "Why?"})]
            self.sent, self.closed = [], None

        async def accept(self):
            return None

        async def receive_text(self):
            if self.inbox:
                return self.inbox.pop(0)
            raise WebSocketDisconnect()

        async def send_text(self, data):
            self.sent.append(json.loads(data))

        async def close(self, code=1000, reason=None):
            self.closed = code

    class NoAnswer:
        def __init__(self, *a, **kw):
            raise AssertionError("a revoked session must not reach the model")

    monkeypatch.setattr(ws_mod, "_ws_user_id", ws_user_id)
    monkeypatch.setattr(ws_mod, "ConversationService", NoAnswer)
    sock = Socket()
    await ws_mod.ws_chat(sock, token="t")
    assert len(checks) == 2
    assert sock.closed == 4001
    assert sock.sent == [{"type": "error", "error": "Session expired"}]
    assert uid not in ws_mod.manager._connections
