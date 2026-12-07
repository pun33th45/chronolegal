"""Redis-backed refresh-token rotation and shared rate limits.

These tests use fakeredis, an in-process implementation of the Redis
protocol (including Lua scripts, which the rate limiter relies on). One
FakeServer stands for one Redis instance: several clients on it behave like
several workers, and FakeServer.connected = False simulates an outage. No
real Redis and no credentials are involved."""

import asyncio
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import fakeredis
import pytest
import redis
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from jose import jwt
from pydantic import ValidationError
from slowapi.errors import RateLimitExceeded

from app.api.v1.endpoints import auth
from app.core import redis as redis_module
from app.core.config import Settings, settings
from app.core.database import get_db
from app.core.security import (
    RefreshTokenReused,
    consume_refresh_token,
    create_access_token,
    create_refresh_token,
    credential_stamp,
    decode_token,
    refresh_token_claims,
)
from app.core.redis import client_options
from app.core.redis import get_redis as real_get_redis  # before conftest patches it
from app.middleware import rate_limit
from app.middleware.rate_limit import build_limiter, storage_status, user_or_ip
from app.models.user import User

HASH = "$2b$12$hash-for-redis-tests"


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def server():
    return fakeredis.FakeServer()


@pytest.fixture
def session_redis(server, monkeypatch):
    """The app's async Redis client, on the fake server. A new client per
    call: TestClient runs each request on its own event loop, and an asyncio
    connection pool cannot cross loops (the app has one loop in production).
    Returns a synchronous client on the same server for inspection."""

    async def get_redis():
        return fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)

    monkeypatch.setattr(redis_module, "get_redis", get_redis)
    monkeypatch.setattr(redis_module, "_redis_down_until", 0.0)
    monkeypatch.setattr(redis_module, "_host_unresolvable", False)
    return fakeredis.FakeRedis(server=server, decode_responses=True)


def _user(hashed=HASH):
    return User(
        id=uuid.uuid4(),
        email="ravi@example.com",
        username="ravi",
        full_name="Ravi",
        hashed_password=hashed,
        is_active=True,
        is_verified=True,
        is_admin=False,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


class _Db:
    async def merge(self, obj, load=True):
        return obj

    async def commit(self):
        return None


@pytest.fixture
def user(monkeypatch):
    u = _user()

    async def get_by_id(self, user_id):
        return u if str(user_id) == str(u.id) else None

    monkeypatch.setattr(auth.UserService, "get_by_id", get_by_id)
    return u


@pytest.fixture
def client(session_redis):
    from app.main import app

    async def fake_db():
        yield _Db()

    app.dependency_overrides[get_db] = fake_db
    yield TestClient(app, base_url="http://localhost:8000")
    app.dependency_overrides.pop(get_db, None)


def _refresh_token(u):
    return create_refresh_token(str(u.id), stamp=credential_stamp(u.hashed_password))


def _refresh(client, token):
    return client.post("/api/v1/auth/refresh", json={"refresh_token": token})


# ── Refresh-token rotation ──────────────────────────────────────────────────


def test_refresh_succeeds_and_records_the_used_token(client, user, session_redis):
    token = _refresh_token(user)
    r = _refresh(client, token)
    assert r.status_code == 200, r.text
    body = r.json()
    new = decode_token(body["refresh_token"])
    assert new["jti"] != decode_token(token)["jti"]
    assert new["cs"] == credential_stamp(HASH)
    key = f"chronolegal:rt_deny:{decode_token(token)['jti']}"
    ttl = session_redis.ttl(key)
    lifetime = settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 86_400
    assert 0 < ttl <= lifetime + 60  # kept only as long as the token lives
    assert _refresh(client, body["refresh_token"]).status_code == 200


def test_rotated_token_cannot_be_used_again(client, user):
    token = _refresh_token(user)
    assert _refresh(client, token).status_code == 200
    again = _refresh(client, token)
    assert again.status_code == 401
    assert again.json()["detail"] == "Invalid or revoked refresh token"


def test_expired_refresh_token_is_rejected(client, user):
    expired = jwt.encode(
        {
            "sub": str(user.id),
            "type": "refresh",
            "jti": str(uuid.uuid4()),
            "cs": credential_stamp(HASH),
            "exp": datetime.now(timezone.utc) - timedelta(seconds=5),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert _refresh(client, expired).status_code == 401


def test_logged_out_token_is_revoked(client, user):
    token = _refresh_token(user)
    assert (
        client.post("/api/v1/auth/logout", json={"refresh_token": token}).status_code
        == 204
    )
    assert _refresh(client, token).status_code == 401


def test_token_without_jti_is_rejected(client, user):
    token = jwt.encode(
        {
            "sub": str(user.id),
            "type": "refresh",
            "cs": credential_stamp(HASH),
            "exp": datetime.now(timezone.utc) + timedelta(days=1),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    assert _refresh(client, token).status_code == 401


def test_refresh_after_password_change_is_rejected(client, user):
    token = _refresh_token(user)
    user.hashed_password = "$2b$12$a-new-hash"  # the password changed
    assert _refresh(client, token).status_code == 401


@pytest.mark.asyncio
async def test_concurrent_use_of_one_token_succeeds_once(session_redis):
    claims = refresh_token_claims(_refresh_token(_user()))
    results = await asyncio.gather(
        *(consume_refresh_token(claims) for _ in range(10)), return_exceptions=True
    )
    assert sum(r is None for r in results) == 1
    assert all(isinstance(r, RefreshTokenReused) for r in results if r is not None)


def test_redis_outage_refuses_refresh_without_using_the_token(client, user, server):
    token = _refresh_token(user)
    server.connected = False
    r = _refresh(client, token)
    assert r.status_code == 503
    assert r.headers["Retry-After"] == "30"
    assert "access_token" not in r.text
    # Logout cannot revoke either, and says so instead of pretending.
    out = client.post("/api/v1/auth/logout", json={"refresh_token": token})
    assert out.status_code == 503

    server.connected = True  # Redis is back
    r = _refresh(client, token)
    assert r.status_code == 200, r.text  # the token was not consumed
    assert redis_module._redis_down_until == 0.0  # the cache uses Redis again


def test_recovery_does_not_wait_for_the_cache_breaker(client, user, server):
    """A failure opens the cache's 5-minute breaker; refresh must not be
    blocked for that long once Redis answers again."""
    server.connected = False
    assert _refresh(client, _refresh_token(user)).status_code == 503
    assert redis_module._redis_down_until > 0  # breaker open
    server.connected = True
    assert _refresh(client, _refresh_token(user)).status_code == 200


# ── Health check ────────────────────────────────────────────────────────────


def test_redis_health_reports_without_secrets(client, server):
    ok = client.get("/health/redis")
    assert ok.status_code == 200
    assert ok.json() == {"session_store": "ok", "rate_limit_storage": "memory"}
    server.connected = False
    down = client.get("/health/redis")
    assert down.status_code == 503
    assert down.json()["session_store"] == "unavailable"
    assert "redis://" not in down.text and "password" not in down.text.lower()


# ── Shared rate limits ──────────────────────────────────────────────────────


def _worker(server, limit="3/minute"):
    """One simulated worker: its own limiter and app, sharing `server`."""
    pool = redis.ConnectionPool(
        server=server, connection_class=fakeredis.FakeConnection
    )
    lim = build_limiter(
        storage_uri="redis://shared-test-redis:6379",
        storage_options={"connection_pool": pool},
        in_memory_fallback_enabled=True,
    )
    app = FastAPI()
    app.state.limiter = lim

    from app.main import rate_limit_handler

    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

    @app.post("/expensive")
    @lim.limit(lambda: limit, key_func=user_or_ip)
    async def expensive(request: Request):
        return {"ok": True}

    return lim, TestClient(app)


def _bearer(uid):
    return {"Authorization": f"Bearer {create_access_token(uid)}"}


def test_counters_are_shared_between_workers(server):
    _, a = _worker(server)
    _, b = _worker(server)
    alice, bob = _bearer(str(uuid.uuid4())), _bearer(str(uuid.uuid4()))
    codes = [
        a.post("/expensive", headers=alice).status_code,
        b.post("/expensive", headers=alice).status_code,
        a.post("/expensive", headers=alice).status_code,
        b.post("/expensive", headers=alice).status_code,
    ]
    assert codes == [200, 200, 200, 429]
    over = a.post("/expensive", headers=alice)
    assert over.json() == {"detail": "Rate limit exceeded. Please slow down."}
    assert b.post("/expensive", headers=bob).status_code == 200  # per user


def test_concurrent_requests_cannot_exceed_the_limit(server):
    workers = [_worker(server, limit="5/minute")[1] for _ in range(2)]
    headers = _bearer(str(uuid.uuid4()))

    def call(i):
        return workers[i % 2].post("/expensive", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(call, range(30)))
    assert codes.count(200) == 5
    assert codes.count(429) == 25


def test_redis_outage_keeps_limits_per_process_then_recovers(
    server, monkeypatch, caplog
):
    monkeypatch.setattr(settings, "RATE_LIMIT_STORAGE", "redis")
    lim, a = _worker(server)
    headers = _bearer(str(uuid.uuid4()))
    other_user = _bearer(str(uuid.uuid4()))
    assert a.post("/expensive", headers=headers).status_code == 200

    server.connected = False
    with caplog.at_level(logging.WARNING, logger="slowapi"):
        codes = [a.post("/expensive", headers=headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]  # enforced from memory, never unlimited
    assert "falling back to in-memory storage" in caplog.text  # visible in logs
    assert a.post("/expensive", headers=other_user).status_code == 200  # per user
    assert storage_status(lim) == "memory (redis unreachable)"

    server.connected = True
    monkeypatch.setattr(lim, "_Limiter__should_check_backend", lambda: True)
    # Counting resumes from Redis (1 hit before the outage), not from this
    # process's memory (4 hits, which would answer 429 at once).
    codes = [a.post("/expensive", headers=headers).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert storage_status(lim) == "redis"


def test_forged_forwarded_header_cannot_escape_a_shared_limit(server, monkeypatch):
    """Proxy-trust regression on the Redis path (anonymous clients)."""
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)
    _, a = _worker(server)
    _, b = _worker(server)
    codes = [
        (a if i % 2 else b)
        .post("/expensive", headers={"X-Forwarded-For": f"192.0.2.{i}, 203.0.113.9"})
        .status_code
        for i in range(4)
    ]
    assert codes == [200, 200, 200, 429]


def test_redis_storage_uses_tls_and_timeouts_without_connecting(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_STORAGE", "redis")
    monkeypatch.setattr(
        settings,
        "REDIS_URL",
        "rediss://:not-a-real-password@redis.example.invalid:6379",
    )
    lim = build_limiter()
    pool = lim._storage.storage.connection_pool
    assert pool.connection_class is redis.SSLConnection
    kwargs = pool.connection_kwargs
    assert kwargs["socket_timeout"] == settings.REDIS_SOCKET_TIMEOUT_SECONDS
    assert kwargs["socket_connect_timeout"] == settings.REDIS_CONNECT_TIMEOUT_SECONDS
    assert kwargs.get("ssl_cert_reqs", "required") == "required"
    assert lim._in_memory_fallback_enabled is True


def test_memory_storage_is_the_default():
    assert rate_limit.settings.RATE_LIMIT_STORAGE in ("memory", "redis")
    assert Settings(SECRET_KEY="dev-only-test-key").RATE_LIMIT_STORAGE == "memory"


# ── Production configuration ────────────────────────────────────────────────

_PROD = dict(
    APP_ENV="production",
    DEBUG=False,
    SECRET_KEY="test-only-non-default-secret-abc123",
    JWT_SECRET_KEY="test-only-non-default-jwt-secret-xyz789",
    POSTGRES_PASSWORD="test-only-non-default-postgres-pw",
    REDIS_PASSWORD="test-only-non-default-redis-pw",
    REDIS_REQUIRE_TLS=True,
)


@pytest.mark.parametrize(
    "url",
    [
        "redis://:pw@redis.example.invalid:6379",
        "rediss://:pw@redis.example.invalid:6379?ssl_cert_reqs=none",
        # redis-py lets URL options override the code's hostname check
        "rediss://:pw@redis.example.invalid:6379?ssl_check_hostname=false",
    ],
)
def test_production_refuses_redis_without_verified_tls(url):
    with pytest.raises(ValidationError, match="REDIS_REQUIRE_TLS") as exc:
        Settings(**_PROD, REDIS_URL=url)
    assert "pw@" not in str(exc.value)  # the URL is never echoed


def test_production_accepts_a_tls_redis_url():
    s = Settings(**_PROD, REDIS_URL="rediss://:pw@redis.example.invalid:6379")
    assert s.REDIS_URL.startswith("rediss://")


# ── Review fixes (Dec 2026) ─────────────────────────────────────────────────


def test_tls_checks_the_host_name_in_both_clients(monkeypatch):
    """redis-py 5 verifies the certificate but not, by default, that it was
    issued for the host: any publicly trusted certificate would do."""
    url = "rediss://:not-a-real-password@redis.example.invalid:6379"
    assert client_options(url)["ssl_check_hostname"] is True
    assert client_options(url)["ssl_cert_reqs"] == "required"
    assert "ssl_check_hostname" not in client_options("redis://redis:6379/0")

    monkeypatch.setattr(settings, "REDIS_URL", url)
    monkeypatch.setattr(redis_module, "_redis_client", None)
    client = asyncio.run(real_get_redis())  # builds the pool; does not connect
    assert client.connection_pool.connection_kwargs["ssl_check_hostname"] is True

    monkeypatch.setattr(settings, "RATE_LIMIT_STORAGE", "redis")
    lim_kwargs = build_limiter()._storage.storage.connection_pool.connection_kwargs
    assert lim_kwargs["ssl_check_hostname"] is True


def _llm_worker(monkeypatch, limit="2/minute"):
    """Routes decorated by the real llm_limit(), on a fresh in-memory
    limiter: one with a path parameter, one without."""
    lim = build_limiter()
    monkeypatch.setattr(rate_limit, "limiter", lim)
    monkeypatch.setattr(settings, "RATE_LIMIT_LLM", limit)
    app = FastAPI()
    app.state.limiter = lim

    from app.main import rate_limit_handler

    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

    @app.get("/timeline/{case_id}")
    @rate_limit.llm_limit()
    async def timeline(case_id: str, request: Request):
        return {"ok": True}

    @app.post("/summary")
    @rate_limit.llm_limit()
    async def summary(request: Request):
        return {"ok": True}

    return TestClient(app)


def test_changing_the_case_id_does_not_reset_the_llm_limit(monkeypatch):
    """With URL-based keys every case id had its own allowance."""
    client = _llm_worker(monkeypatch)
    headers = _bearer(str(uuid.uuid4()))
    codes = [
        client.get(f"/timeline/{uuid.uuid4()}", headers=headers).status_code
        for _ in range(3)
    ]
    assert codes == [200, 200, 429]


def test_llm_routes_share_one_budget_per_user(monkeypatch):
    client = _llm_worker(monkeypatch)
    alice, bob = _bearer(str(uuid.uuid4())), _bearer(str(uuid.uuid4()))
    assert client.get("/timeline/a", headers=alice).status_code == 200
    assert client.post("/summary", headers=alice).status_code == 200
    assert client.post("/summary", headers=alice).status_code == 429
    assert client.get("/timeline/a", headers=bob).status_code == 200


def test_every_llm_route_of_the_app_uses_the_shared_budget():
    from app.main import app  # noqa: F401  (registers every route)

    lim = rate_limit.limiter
    assert lim._key_style == "endpoint"
    llm_routes = {
        "chat",
        "chat_stream",
        "generate_summary",
        "compare_cases",
        "get_case_timeline",
        "extract",
        "extract_entities",
    }
    scopes = {
        name.rsplit(".", 1)[-1]: [g._LimitGroup__scope for g in groups]
        for name, groups in lim._dynamic_route_limits.items()
    }
    for route in llm_routes:
        assert scopes[route] == ["llm"], route


def test_no_rate_limit_middleware_and_nothing_it_would_enforce():
    """SlowAPIMiddleware only applies default/application limits (none are
    set) and, while Redis is down, pinged it synchronously on the loop."""
    from slowapi.middleware import SlowAPIMiddleware

    from app.main import app

    assert not any(m.cls is SlowAPIMiddleware for m in app.user_middleware)
    assert rate_limit.limiter._default_limits == []
    assert rate_limit.limiter._application_limits == []


@pytest.mark.asyncio
async def test_a_slow_redis_does_not_block_other_requests(server):
    """slowapi's Redis client is synchronous. The limit check must run off
    the event loop, or every other request and stream waits for Redis."""
    import httpx

    lim, _ = _worker(server)
    app = FastAPI()
    app.state.limiter = lim

    @app.post("/expensive")
    @lim.limit("5/minute", key_func=user_or_ip)
    async def expensive(request: Request):
        return {"ok": True}

    real_incr = lim._storage.incr

    def slow_incr(*args, **kwargs):
        time.sleep(0.5)  # Redis answering slowly
        return real_incr(*args, **kwargs)

    lim._storage.incr = slow_incr
    gaps, done = [], asyncio.Event()

    async def ticker():
        last = time.perf_counter()
        while not done.is_set():
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        tick = asyncio.create_task(ticker())
        r = await c.post("/expensive", headers=_bearer(str(uuid.uuid4())))
        done.set()
        await tick
    assert r.status_code == 200
    assert max(gaps) < 0.25, f"event loop blocked for {max(gaps):.2f}s"
