"""Sign-in rate limits keyed by account (audit P1-1).

Behind nginx + Tailscale Funnel every visitor reaches the backend from the
same apparent IP (the Docker bridge gateway), so the old per-IP login limit
(10/minute) was shared by everyone. Login is now limited per normalised
email, with a coarse per-IP ceiling; refresh per signed token subject.

The suite disables the shared limiter (tests/conftest.py); these tests switch
it on with low limits and restore it afterwards. The database is not used:
UserService is stubbed, so every attempt is a failed sign-in (401) and a
rate-limited one is 429."""

import uuid

import fakeredis
import pytest
import redis
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from slowapi.errors import RateLimitExceeded

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_refresh_token
from app.middleware import rate_limit
from app.middleware.rate_limit import (
    account_key_for,
    build_limiter,
    limiter,
    login_account,
    login_limits,
)
from app.services.legal.user_service import UserService


async def _no_db():
    yield None


@pytest.fixture
def client(monkeypatch):
    from app.main import app

    async def no_user(self, *a, **k):
        return None

    monkeypatch.setattr(UserService, "authenticate", no_user)
    monkeypatch.setattr(UserService, "get_by_id", no_user)
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_ACCOUNT", "3/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_IP", "8/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_REFRESH_ACCOUNT", "2/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_REFRESH_IP", "5/minute")
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    app.dependency_overrides[get_db] = _no_db
    limiter.reset()
    limiter.enabled = True
    try:
        yield TestClient(app, base_url="http://localhost:8000")
    finally:
        limiter.enabled = False
        limiter.reset()
        app.dependency_overrides.pop(get_db, None)


NGINX = {"X-Forwarded-For": "172.18.0.1"}  # every Funnel visitor, as nginx sees them


def _login(client, email, headers=NGINX):
    return client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "wrong-password"},
        headers=headers,
    ).status_code


def test_login_routes_have_account_and_ip_limits():
    for name in ("login", "login_form", "refresh_token"):
        key = f"app.api.v1.endpoints.auth.{name}"
        assert len(limiter._dynamic_route_limits[key]) == 2, name


def test_one_account_hitting_its_limit_does_not_block_another(client):
    """(a) + (b): same apparent IP, two accounts."""
    assert [_login(client, "alice@example.com") for _ in range(3)] == [401] * 3
    assert _login(client, "alice@example.com") == 429  # alice's limit reached
    assert [_login(client, "bob@example.com") for _ in range(3)] == [401] * 3
    assert _login(client, "bob@example.com") == 429


def test_case_and_whitespace_variants_share_one_bucket(client):
    variants = ["carol@example.com", "Carol@Example.com", "CAROL@EXAMPLE.COM"]
    assert [_login(client, v) for v in variants] == [401] * 3
    assert _login(client, "carol@example.COM") == 429
    assert account_key_for(" Carol@Example.com ") == account_key_for("carol@example.com")
    assert "carol" not in account_key_for("carol@example.com")  # hashed, no PII


def test_the_per_ip_ceiling_still_applies(client):
    """(c): many accounts from one IP stop at RATE_LIMIT_LOGIN_IP (8)."""
    codes = [_login(client, f"user{i}@example.com") for i in range(9)]
    assert codes == [401] * 8 + [429]
    # Another client IP (another proxy-appended address) is unaffected.
    assert _login(client, "user0@example.com", {"X-Forwarded-For": "203.0.113.9"}) == 401


def test_spoofed_forwarded_for_does_not_create_fresh_buckets(client):
    """(d): entries left of the trusted hop are client-supplied and ignored,
    for both the account limit and the IP ceiling."""

    def spoofed(i):
        return {"X-Forwarded-For": f"198.51.100.{i}, 192.0.2.{i}, 172.18.0.1"}

    same_account = [_login(client, "dave@example.com", spoofed(i)) for i in range(4)]
    assert same_account == [401, 401, 401, 429]
    many_accounts = [_login(client, f"e{i}@example.com", spoofed(i)) for i in range(6)]
    # The account limit is checked first, so the rejected 4th attempt above
    # did not use the IP allowance: 3 + 5 reach the ceiling of 8.
    assert many_accounts == [401] * 5 + [429]


def test_form_login_is_limited_per_account(client):
    def form(username):
        return client.post(
            "/api/v1/auth/login/form",
            data={"username": username, "password": "x"},
            headers=NGINX,
        ).status_code

    assert [form("frank@example.com") for _ in range(4)] == [401, 401, 401, 429]
    assert form("grace@example.com") == 401


def test_invalid_login_bodies_are_rejected_before_the_limit(client):
    r = client.post("/api/v1/auth/login", json={"email": 5}, headers=NGINX)
    assert r.status_code == 422
    assert account_key_for(None) == account_key_for("  ") == "acct:invalid"


def test_refresh_is_limited_per_user_not_per_ip(client):
    def refresh(token):
        return client.post(
            "/api/v1/auth/refresh", json={"refresh_token": token}, headers=NGINX
        ).status_code

    a = create_refresh_token(str(uuid.uuid4()))
    b = create_refresh_token(str(uuid.uuid4()))
    assert [refresh(a) for _ in range(3)] == [401, 401, 429]
    assert refresh(b) == 401  # another user on the same IP is not blocked
    # Invalid tokens share one bucket per IP (and are rejected anyway).
    assert [refresh("garbage") for _ in range(3)] == [401, 401, 429]


# -- Redis unavailable ---------------------------------------------------------


def test_account_limit_still_applies_when_redis_is_down(monkeypatch):
    """(e): the limits run through slowapi, so its Redis -> memory fallback
    covers the per-account key too."""
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_ACCOUNT", "2/minute")
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_IP", "100/minute")
    server = fakeredis.FakeServer()
    pool = redis.ConnectionPool(server=server, connection_class=fakeredis.FakeConnection)
    lim = build_limiter(
        storage_uri="redis://shared-test-redis:6379",
        storage_options={"connection_pool": pool},
        in_memory_fallback_enabled=True,
    )
    app = FastAPI()
    app.state.limiter = lim
    from app.main import rate_limit_handler

    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

    @app.post("/login", dependencies=[Depends(login_account)])
    @login_limits(lim)
    async def login(request: Request):
        return {"ok": True}

    c = TestClient(app)

    def post(email):
        return c.post("/login", json={"email": email, "password": "x"}).status_code

    assert post("h@example.com") == 200  # counted in Redis
    server.connected = False  # Redis outage
    assert post("h@example.com") == 200
    assert lim._storage_dead is True
    assert rate_limit.storage_status(lim) in ("memory", "memory (redis unreachable)")
    assert post("h@example.com") == 200
    assert post("h@example.com") == 429  # still limited from process memory
    assert post("i@example.com") == 200  # per account, not global
