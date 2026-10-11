# ── Test-database safety: MUST run before anything imports `app` ────────────
# Importing app.core.config reads .env and app.core.database builds the engine
# from DATABASE_URL, so the process environment is made safe first. Without an
# explicit CHRONOLEGAL_TEST_DATABASE=1 + validated TEST_DATABASE_URL, the
# application database and Redis URLs point at unroutable ".invalid" hosts, so
# no test can reach a real database or Redis. See tests/_db_guard.py.
# isort: off
from pathlib import Path

import pytest

from tests import _db_guard as db_guard

try:
    DATABASE_TESTS_ENABLED = db_guard.configure_test_environment()
except db_guard.TestDatabaseRefused as refusal:
    pytest.exit(str(refusal), returncode=4)

from typing import AsyncGenerator  # noqa: E402

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)  # noqa: E402

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402

# isort: on

_TESTS_DIR = Path(__file__).resolve().parent
# Modules that CREATE/DROP whole databases on the test server.
_ADMIN_DB_MODULES = {
    "test_migration_schema.py",
    "test_migration_concurrency.py",
    "test_backup_restore.py",
}
_SKIP_REASON = (
    "needs an isolated test database: set CHRONOLEGAL_TEST_DATABASE=1 and "
    "TEST_DATABASE_URL (see tests/_db_guard.py)"
)


def pytest_collection_modifyitems(config, items):
    """Mark database-backed tests and, without the opt-in, skip them visibly.

    tests/api and tests/integration need a real PostgreSQL. Skipping is the
    first layer only: the fixtures and admin helpers below enforce the guard
    again, so invoking a test directly is still safe."""
    skip = pytest.mark.skip(reason=_SKIP_REASON)
    for item in items:
        try:
            area = Path(str(item.fspath)).resolve().relative_to(_TESTS_DIR).parts[0]
        except ValueError:
            continue
        if area not in ("api", "integration"):
            continue
        item.add_marker(pytest.mark.db)
        if area == "integration":
            item.add_marker(pytest.mark.integration)
        if Path(str(item.fspath)).name in _ADMIN_DB_MODULES:
            item.add_marker(pytest.mark.admin_db)
        if not DATABASE_TESTS_ENABLED:
            item.add_marker(skip)


# Auth-endpoint rate limiting (5-20/minute per IP) is real production
# behavior we want covered by tests, not bypassed by mocking it away — but
# many independent test functions each call /auth/login via auth_headers
# below, all sharing one client "IP" through the ASGI test transport, so
# the limit would otherwise trip within the first handful of tests in a
# session and cascade into unrelated 401s. Disabling the shared Limiter
# singleton for the test process (not touching the app's route
# decorators/wiring at all) is slowapi's documented way to exempt tests
# from limits that are still fully exercised by real traffic.
app.state.limiter.enabled = False

# Real PostgreSQL, same dialect as production — but only the separate,
# validated TEST_DATABASE_URL, never the application's DATABASE_URL (CI
# provides TEST_DATABASE_URL pointing at its disposable postgres service).
# LegalCase relies on genuine PostgreSQL ARRAY behavior (unnest, ANY), which
# has no SQLite equivalent, so the test database must be PostgreSQL too.
#
# The engine is created fresh per test (see db_engine below), not once at
# module scope: pytest-asyncio 0.24 gives each test function its own event
# loop by default, and an asyncpg connection pool cannot be reused across
# different event loops ("attached to a different loop" / "another
# operation is in progress"). A single module-level engine bound to
# whichever loop first used it would break as soon as a later test ran on
# a different loop.


@pytest_asyncio.fixture
async def db_engine():
    """Fresh engine + schema per test, bound to that test's own event loop.
    create_all/drop_all use checkfirst, so the DDL cost is small.

    Guarded independently of collection-time skipping: the URL is
    re-validated here, and the live target is checked read-only (right
    database, not Supabase, sentinel table present) inside the same
    transaction immediately before create_all and again before drop_all."""
    if not DATABASE_TESTS_ENABLED:
        pytest.skip(_SKIP_REASON)
    url = db_guard.validated_test_url()
    expected = url.database or ""
    engine = create_async_engine(url.render_as_string(hide_password=False), echo=False)
    try:
        async with engine.begin() as conn:
            await db_guard.assert_live_target_is_test_db(conn, expected)
            await conn.run_sync(Base.metadata.create_all)
        yield engine
        async with engine.begin() as conn:
            await db_guard.assert_live_target_is_test_db(conn, expected)
            await conn.run_sync(Base.metadata.drop_all)
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db(db_engine) -> AsyncGenerator[AsyncSession, None]:
    session_maker = async_sessionmaker(
        bind=db_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_maker() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def client(db_engine) -> AsyncGenerator[AsyncClient, None]:
    session_maker = async_sessionmaker(
        bind=db_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_maker() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as c:
        yield c
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def auth_headers(client: AsyncClient) -> dict:
    """Register a test user and return Authorization headers."""
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "test@chronolegal.dev",
            "username": "testuser",
            "full_name": "Test User",
            "password": "TestPass123",
        },
    )
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "test@chronolegal.dev", "password": "TestPass123"},
    )
    token = resp.json().get("access_token", "")
    return {"Authorization": f"Bearer {token}"}
