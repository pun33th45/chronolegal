"""Fail-closed guard for tests that touch a real database.

A previous test run executed `Base.metadata.drop_all()` against the
application's Supabase database and wiped every ChronoLegal table. This
module makes that impossible during ordinary test runs:

* Database tests run only with an explicit opt-in
  (``CHRONOLEGAL_TEST_DATABASE=1``) and a separate ``TEST_DATABASE_URL``.
  ``DATABASE_URL`` is never used as a fallback.
* The test URL must be a local, disposable PostgreSQL database (allowlisted
  host, "test" in the name, not Supabase or a pooler, not the application's
  own database, not production).
* Immediately before any DDL the live server is checked read-only: right
  database, no Supabase signature, and a ``public.chronolegal_test_sentinel``
  table that only a deliberately prepared test database has.

It deliberately imports nothing from ``app`` and opens no connection at
import time, so it can be unit-tested with ``pytest --noconftest``. Error
messages name the rule that failed and never echo URLs or credentials.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy.engine import URL, make_url

OPT_IN_VAR = "CHRONOLEGAL_TEST_DATABASE"
TEST_DB_VAR = "TEST_DATABASE_URL"
TEST_REDIS_VAR = "TEST_REDIS_URL"
SENTINEL_TABLE = "public.chronolegal_test_sentinel"

# Unroutable by definition (RFC 2606 ".invalid"): anything that still reaches
# for the application database or Redis fails to resolve instead of
# connecting to a real server.
REFUSED_DATABASE_URL = (
    "postgresql+asyncpg://refused:refused@refused-no-test-database.invalid:1/"
    "refused_no_test_database"
)
REFUSED_REDIS_URL = "redis://refused-no-test-redis.invalid:1/0"

ALLOWED_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "postgres"})
ALLOWED_REDIS_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "redis"})
_LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
_REFUSED_PORTS = frozenset({6543})  # Supabase transaction pooler
_REFUSED_DB_NAMES = frozenset({"postgres", "chronolegal"})
DISPOSABLE_DB_NAME = re.compile(r"^chronolegal_[a-z0-9_]*test[a-z0-9_]*$")

_BANNER = "REFUSING DESTRUCTIVE TEST DATABASE SETUP. No tables were modified."


class TestDatabaseRefused(RuntimeError):
    """Raised when a database test target is not unmistakably disposable."""

    __test__ = False  # not a pytest test class

    def __init__(self, rule: str):
        super().__init__(f"{_BANNER} {rule}")
        self.rule = rule


# --------------------------------------------------------------------------
# Opt-in
# --------------------------------------------------------------------------


def database_tests_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """True only for an explicit ``CHRONOLEGAL_TEST_DATABASE=1``.

    Unset, empty or "0" means off. Any other value is ambiguous ("true",
    "yes", "1 ") and refused rather than guessed at.
    """
    env = os.environ if environ is None else environ
    value = env.get(OPT_IN_VAR, "")
    if value in ("", "0"):
        return False
    if value == "1":
        return True
    raise TestDatabaseRefused(
        f'{OPT_IN_VAR} must be exactly "1" to enable database tests (or unset/"0" to disable them).'
    )


# --------------------------------------------------------------------------
# URL validation
# --------------------------------------------------------------------------


def _parse(raw: str | None, what: str) -> URL:
    if not raw or not raw.strip():
        raise TestDatabaseRefused(f"{what} is not set.")
    try:
        return make_url(raw.strip())
    except Exception:
        # The parser's own message can contain the URL; never surface it.
        raise TestDatabaseRefused(
            f"{what} could not be parsed as a database URL."
        ) from None


def _host(url: URL) -> str:
    return (url.host or "").strip("[]").lower()


def _looks_like_supabase(host: str) -> bool:
    return (
        host.endswith(".supabase.co")
        or host.endswith(".supabase.com")
        or "supabase" in host
        or "pooler" in host
    )


def validate_host_and_name(url: URL) -> None:
    """Host must be allowlisted and the database name must be disposable."""
    host = _host(url)
    if _looks_like_supabase(host):
        raise TestDatabaseRefused(
            "The test database host is a Supabase or pooler host."
        )
    if host not in ALLOWED_HOSTS:
        raise TestDatabaseRefused(
            "The test database host is not on the allowlist (localhost, 127.0.0.1, ::1, postgres)."
        )
    if url.port in _REFUSED_PORTS:
        raise TestDatabaseRefused(
            "The test database port is a Supabase pooler port (6543)."
        )
    name = (url.database or "").lower()
    if not name:
        raise TestDatabaseRefused("The test database URL has no database name.")
    if name in _REFUSED_DB_NAMES or name.startswith("template"):
        raise TestDatabaseRefused(
            "The test database name is a reserved or application database name."
        )
    if "test" not in name:
        raise TestDatabaseRefused('The test database name must contain "test".')


def _identity(url: URL) -> tuple[str, str, int, str, str]:
    """Components that decide which database a URL actually reaches.

    Driver variants (postgresql, +asyncpg, +psycopg2) reach the same server;
    loopback aliases are the same host; the default port is 5432; the
    password and query options don't change the target.
    """
    host = _host(url)
    if host in _LOOPBACK:
        host = "loopback"
    return (
        url.get_backend_name(),
        host,
        url.port or 5432,
        (url.database or "").lower(),
        (url.username or "").lower(),
    )


def same_database(a: URL, b: URL) -> bool:
    return _identity(a)[:4] == _identity(b)[:4]


def validate_test_database_url(
    raw: str | None,
    *,
    application_urls: list[str],
    app_env_values: list[str],
) -> URL:
    """Validate ``TEST_DATABASE_URL``. Returns the parsed URL or raises."""
    if any(v.strip().lower() == "production" for v in app_env_values if v):
        raise TestDatabaseRefused(
            "APP_ENV is production; database tests are never run in production."
        )
    url = _parse(raw, TEST_DB_VAR)
    if url.drivername != "postgresql+asyncpg":
        raise TestDatabaseRefused(
            f'{TEST_DB_VAR} must use the "postgresql+asyncpg" driver.'
        )
    validate_host_and_name(url)
    for app_raw in application_urls:
        try:
            app_url = make_url(app_raw.strip())
        except Exception:
            continue  # an unparseable application URL can't equal a valid test URL
        if same_database(url, app_url):
            raise TestDatabaseRefused(
                f"{TEST_DB_VAR} points at the application's own database."
            )
    return url


def validate_test_redis_url(raw: str | None) -> str:
    """A test Redis must be local (or the CI/compose service) and never Supabase-hosted."""
    url = _parse(raw, TEST_REDIS_VAR)
    if url.get_backend_name() not in ("redis", "rediss"):
        raise TestDatabaseRefused(f"{TEST_REDIS_VAR} must be a redis:// URL.")
    if _host(url) not in ALLOWED_REDIS_HOSTS:
        raise TestDatabaseRefused(
            f"{TEST_REDIS_VAR} host is not on the allowlist (localhost, 127.0.0.1, ::1, redis)."
        )
    return raw.strip()


def disposable_database_url(base: URL, name: str) -> str:
    """URL for a per-test disposable database on the validated test server."""
    if not DISPOSABLE_DB_NAME.match(name):
        raise TestDatabaseRefused(
            "A disposable database name does not match ^chronolegal_[a-z0-9_]*test[a-z0-9_]*$."
        )
    return base.set(database=name).render_as_string(hide_password=False)


def admin_database_url(base: URL) -> str:
    """The maintenance database on the validated test server (for CREATE/DROP DATABASE)."""
    return base.set(database="postgres").render_as_string(hide_password=False)


# --------------------------------------------------------------------------
# Process environment (called by tests/conftest.py before importing `app`)
# --------------------------------------------------------------------------

_captured: dict[str, list[str]] | None = None


def _dotenv_files() -> list[Path]:
    backend = Path(__file__).resolve().parents[1]
    files = {backend / ".env", Path.cwd() / ".env"}
    return [f for f in files if f.is_file()]


def capture_application_config(
    environ: Mapping[str, str] | None = None
) -> dict[str, list[str]]:
    """Record the application's own DATABASE_URL / APP_ENV values (process env
    and .env files) before anything overwrites them, so the "not the
    application database" and "not production" rules compare against the
    real configuration. Values stay in memory and are never logged."""
    global _captured
    if _captured is not None:
        return _captured
    env = os.environ if environ is None else environ
    urls: list[str] = []
    app_envs: list[str] = []
    if env.get("DATABASE_URL"):
        urls.append(env["DATABASE_URL"])
    if env.get("APP_ENV"):
        app_envs.append(env["APP_ENV"])
    try:
        from dotenv import dotenv_values
    except ImportError:  # pragma: no cover - python-dotenv is a runtime dependency
        dotenv_values = None
    if dotenv_values is not None:
        for path in _dotenv_files():
            values = dotenv_values(path)
            if values.get("DATABASE_URL"):
                urls.append(values["DATABASE_URL"])
            if values.get("APP_ENV"):
                app_envs.append(values["APP_ENV"])
    _captured = {"database_urls": urls, "app_envs": app_envs}
    return _captured


def validated_test_url(environ: Mapping[str, str] | None = None) -> URL:
    """The validated test database URL. Requires the opt-in; never falls back."""
    env = os.environ if environ is None else environ
    if not database_tests_enabled(env):
        raise TestDatabaseRefused(f"{OPT_IN_VAR}=1 is required for database tests.")
    captured = capture_application_config(env)
    return validate_test_database_url(
        env.get(TEST_DB_VAR),
        application_urls=captured["database_urls"],
        app_env_values=captured["app_envs"],
    )


def configure_test_environment(environ: MutableMapping[str, str] | None = None) -> bool:
    """Point the test process at safe targets before the application is imported.

    Process environment variables take priority over ``.env`` in
    pydantic-settings and in Alembic's ``load_dotenv()`` (override=False), so
    setting them here wins over a production ``.env``.

    Returns True when database tests are enabled. Raises
    ``TestDatabaseRefused`` for an opt-in with an unsafe configuration.
    """
    env = os.environ if environ is None else environ
    capture_application_config(env)
    if not database_tests_enabled(env):
        env["DATABASE_URL"] = REFUSED_DATABASE_URL
        env["REDIS_URL"] = REFUSED_REDIS_URL
        return False
    url = validated_test_url(env)
    env["DATABASE_URL"] = url.render_as_string(hide_password=False)
    redis_raw = env.get(TEST_REDIS_VAR)
    env["REDIS_URL"] = (
        validate_test_redis_url(redis_raw) if redis_raw else REFUSED_REDIS_URL
    )
    return True


# --------------------------------------------------------------------------
# Live-target checks (read-only), immediately before DDL
# --------------------------------------------------------------------------


class _ScalarConnection(Protocol):
    async def scalar(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        """AsyncConnection.scalar()."""


_SUPABASE_SIGNATURE_SQL = (
    "SELECT to_regnamespace('auth') IS NOT NULL"
    " OR to_regnamespace('storage') IS NOT NULL"
    " OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'supabase_admin')"
)


async def assert_no_supabase_signature(conn: _ScalarConnection) -> None:
    from sqlalchemy import text

    if await conn.scalar(text(_SUPABASE_SIGNATURE_SQL)):
        raise TestDatabaseRefused(
            "The connected server looks like Supabase (auth/storage schema or supabase_admin role)."
        )


async def assert_live_target_is_test_db(
    conn: _ScalarConnection, expected_database: str
) -> None:
    """Read-only checks on the open connection. Never creates anything."""
    from sqlalchemy import text

    current = await conn.scalar(text("SELECT current_database()"))
    if current != expected_database:
        raise TestDatabaseRefused(
            "The connected database is not the validated test database."
        )
    await assert_no_supabase_signature(conn)
    if not await conn.scalar(
        text(f"SELECT to_regclass('{SENTINEL_TABLE}') IS NOT NULL")
    ):
        raise TestDatabaseRefused(
            f"The test database has no {SENTINEL_TABLE} table. Create it once on your "
            "disposable local test database to mark it as safe to wipe."
        )


async def assert_admin_ddl_allowed(base: URL, database_name: str) -> None:
    """Before CREATE/DROP DATABASE: the derived name must be disposable and the
    validated test database (on the same server) must pass the live checks."""
    if not DISPOSABLE_DB_NAME.match(database_name):
        raise TestDatabaseRefused(
            "A disposable database name does not match ^chronolegal_[a-z0-9_]*test[a-z0-9_]*$."
        )
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(base.render_as_string(hide_password=False))
    try:
        async with engine.connect() as conn:
            await assert_live_target_is_test_db(conn, base.database or "")
    finally:
        await engine.dispose()
