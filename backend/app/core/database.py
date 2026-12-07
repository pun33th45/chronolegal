import asyncio
from collections.abc import AsyncGenerator

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session
from starlette.requests import HTTPConnection

from app.core.config import settings
from app.core.logging import logger

def ssl_connect_args(mode: str) -> dict:
    """asyncpg TLS settings for DATABASE_SSL.

    ""            asyncpg default (tries TLS, falls back, no certificate check) —
                  unchanged behaviour for existing deployments
    "require"     TLS required, certificate not verified
    "verify-full" TLS required, certificate and host name verified (Neon)"""
    if not mode:
        return {}
    if mode == "require":
        import ssl

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return {"ssl": ctx}
    if mode == "verify-full":
        import ssl

        return {"ssl": ssl.create_default_context()}
    raise ValueError(f"DATABASE_SSL must be '', 'require' or 'verify-full', not {mode!r}")


engine = create_async_engine(
    settings.DATABASE_URL,
    connect_args=ssl_connect_args(settings.DATABASE_SSL),
    pool_size=settings.DATABASE_POOL_SIZE,
    max_overflow=settings.DATABASE_MAX_OVERFLOW,
    # Supabase is ~0.45 s away per round trip from this backend. pool_pre_ping
    # adds a health-check round trip on every checkout (~1s per request
    # measured); instead, keep_pool_warm() pings idle connections in the
    # background so the pooler never drops them for inactivity, and they are
    # replaced after pool_recycle seconds. (Recycling every 300 s made a
    # request pay a 6-10 s reconnect every few minutes.)
    pool_pre_ping=False,
    pool_recycle=settings.DATABASE_POOL_RECYCLE,
    echo=settings.DEBUG,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    pass


async def warm_pool(count: int) -> int:
    """Check out `count` pooled connections at once (opening any that don't
    exist yet), run SELECT 1 on each and return them to the pool. Returns
    how many succeeded; never raises."""

    async def ping() -> None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    results = await asyncio.gather(*(ping() for _ in range(count)), return_exceptions=True)
    for r in results:
        if isinstance(r, BaseException):
            logger.warning(f"Database pool warm-up: {type(r).__name__}: {r}")
    return sum(1 for r in results if not isinstance(r, BaseException))


async def keep_pool_warm(interval: float) -> None:
    """Background task: every `interval` seconds, ping as many connections
    as are idle in the pool (at least DATABASE_POOL_WARM), so idle ones stay
    open and one that died is replaced here rather than during a request."""
    while True:
        await asyncio.sleep(interval)
        idle = engine.pool.checkedin()  # type: ignore[attr-defined]
        await warm_pool(min(max(settings.DATABASE_POOL_WARM, idle), settings.DATABASE_POOL_SIZE))


# Routes whose whole request — including get_current_user — only reads.
# They get an AUTOCOMMIT session: no BEGIN and no COMMIT round trip (~0.45 s
# each to Supabase), each statement its own transaction. Opt-in only: every
# entry was audited (handler + the services it calls make no writes), and
# tests/unit/test_read_only_routes.py fails if an entry stops matching a
# route or is added without updating the audited list there. A read-only
# session also refuses any ORM write (ReadOnlySessionError) rather than
# autocommitting it statement by statement.
READ_ONLY_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/v1/analytics/dashboard"),
        ("GET", "/api/v1/cases/"),
        ("GET", "/api/v1/cases/count"),
        ("GET", "/api/v1/cases/stats"),
        ("GET", "/api/v1/cases/{case_id}"),
        ("GET", "/api/v1/chat/conversations"),
        ("GET", "/api/v1/search/filters"),
        # The search_logs row is written by a background task in its own session.
        ("POST", "/api/v1/search/"),
    }
)


class ReadOnlySessionError(RuntimeError):
    pass


class _ReadOnlySession(Session):
    pass


@event.listens_for(_ReadOnlySession, "before_flush")
def _refuse_writes(session, flush_context, instances) -> None:
    if session.new or session.dirty or session.deleted:
        raise ReadOnlySessionError(
            "A route in READ_ONLY_ROUTES tried to write; remove it from the allowlist"
        )


ReadOnlySessionLocal = async_sessionmaker(
    bind=engine.execution_options(isolation_level="AUTOCOMMIT"),
    class_=AsyncSession,
    sync_session_class=_ReadOnlySession,
    expire_on_commit=False,
    autoflush=False,
)


def is_read_only_request(connection: HTTPConnection) -> bool:
    route = connection.scope.get("route")
    method = connection.scope.get("method")
    return route is not None and (method, getattr(route, "path", None)) in READ_ONLY_ROUTES


async def get_db(connection: HTTPConnection) -> AsyncGenerator[AsyncSession, None]:
    if is_read_only_request(connection):
        async with ReadOnlySessionLocal() as session:
            yield session
        return
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _alembic_upgrade() -> None:
    """Run alembic upgrade head synchronously (called from executor)."""
    cfg = AlembicConfig("alembic.ini")
    alembic_command.upgrade(cfg, "head")


# Arbitrary constant identifying this app's migration bootstrap for
# pg_advisory_lock. Every uvicorn worker process runs its own independent
# lifespan startup (production runs --workers 4, and Uvicorn's Multiprocess
# supervisor forks all of them back-to-back with no readiness barrier
# between them — see uvicorn.supervisors.multiprocess.init_processes()), so
# without this lock, all workers race `alembic upgrade head` against the
# same possibly-fresh database at once. The migrations' CREATE TABLE/CREATE
# INDEX DDL has no IF NOT EXISTS guard, so the losing workers hit a real
# Postgres DuplicateTable/DuplicateObject error and crash on startup. A
# session-level advisory lock serializes them: one worker performs the
# upgrade while the rest wait, then find the database already at head and
# no-op.
_MIGRATION_LOCK_KEY = 847_291_003


async def run_migrations() -> None:
    """Apply all pending Alembic migrations (replaces create_all_tables)."""
    lock_engine = engine.execution_options(isolation_level="AUTOCOMMIT")
    async with lock_engine.connect() as conn:
        await conn.execute(
            text("SELECT pg_advisory_lock(:key)"), {"key": _MIGRATION_LOCK_KEY}
        )
        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, _alembic_upgrade)
        finally:
            await conn.execute(
                text("SELECT pg_advisory_unlock(:key)"), {"key": _MIGRATION_LOCK_KEY}
            )
    logger.info("Alembic migrations applied")


async def create_all_tables() -> None:
    """Legacy helper retained for tests and scripts that bypass Alembic."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables created (create_all fallback)")


async def drop_all_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    logger.warning("All database tables dropped")
