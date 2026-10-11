"""Startup demo-data bootstrap is off unless DEMO_DATA_SEEDING_ENABLED is set.

With CHROMA_MODE=embedded, startup used to seed the sample judgments into any
empty legal_cases table and re-embed every case whenever the vector
collection was empty. On a real database that inserts demo data or rewrites
rows, so it now requires an explicit opt-in. Fakes only: no database, Redis,
Chroma or model is touched.
"""

from unittest.mock import AsyncMock

import pytest

import app.core.database as database_module
import app.main as main_module
import app.services.ai.embedding_service as embedding_module
from app.core.config import Settings, settings


class _FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value


class _FakeSession:
    def __init__(self, case_count: int):
        self.case_count = case_count
        self.executed: list[str] = []
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        self.executed.append(str(statement))
        return _FakeResult(self.case_count)

    async def commit(self):
        self.commits += 1


def _forbidden_session_factory():
    raise AssertionError("the demo bootstrap must not open a database session")


class _ForbiddenEmbeddingService:
    def __init__(self, *args, **kwargs):
        raise AssertionError("the demo bootstrap must not touch the vector store")


# ── The setting ──────────────────────────────────────────────────────────────


def test_setting_is_disabled_when_unset(monkeypatch):
    monkeypatch.delenv("DEMO_DATA_SEEDING_ENABLED", raising=False)
    assert (
        Settings(_env_file=None, SECRET_KEY="unit-test").DEMO_DATA_SEEDING_ENABLED
        is False
    )


@pytest.mark.parametrize("value", ["false", "False", "0", "no"])
def test_setting_is_disabled_when_explicitly_false(monkeypatch, value):
    monkeypatch.setenv("DEMO_DATA_SEEDING_ENABLED", value)
    assert (
        Settings(_env_file=None, SECRET_KEY="unit-test").DEMO_DATA_SEEDING_ENABLED
        is False
    )


@pytest.mark.parametrize("value", ["true", "True", "1"])
def test_setting_is_enabled_only_when_explicitly_true(monkeypatch, value):
    monkeypatch.setenv("DEMO_DATA_SEEDING_ENABLED", value)
    assert (
        Settings(_env_file=None, SECRET_KEY="unit-test").DEMO_DATA_SEEDING_ENABLED
        is True
    )


# ── The bootstrap function ───────────────────────────────────────────────────


async def test_disabled_bootstrap_touches_neither_database_nor_vectors(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_DATA_SEEDING_ENABLED", False)
    monkeypatch.setattr(
        embedding_module, "EmbeddingService", _ForbiddenEmbeddingService
    )
    await main_module._ensure_demo_data_ready(
        session_factory=_forbidden_session_factory
    )


async def test_disabled_bootstrap_ignores_the_default_session_factory(monkeypatch):
    """No session_factory argument: the app's own AsyncSessionLocal must not be used."""
    monkeypatch.setattr(settings, "DEMO_DATA_SEEDING_ENABLED", False)
    monkeypatch.setattr(
        database_module, "AsyncSessionLocal", _forbidden_session_factory
    )
    monkeypatch.setattr(
        embedding_module, "EmbeddingService", _ForbiddenEmbeddingService
    )
    await main_module._ensure_demo_data_ready()


async def test_enabled_bootstrap_seeds_an_empty_table(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_DATA_SEEDING_ENABLED", True)
    session = _FakeSession(case_count=0)

    class _PopulatedVectors:
        async def get_collection_count(self):
            return 5  # vectors exist, so no re-embedding

    monkeypatch.setattr(embedding_module, "EmbeddingService", _PopulatedVectors)
    await main_module._ensure_demo_data_ready(session_factory=lambda: session)

    assert any("INSERT INTO legal_cases" in sql for sql in session.executed)
    assert session.commits == 1
    assert not any(
        sql.lstrip().upper().startswith("UPDATE") for sql in session.executed
    )


async def test_enabled_bootstrap_does_not_reseed_existing_cases(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_DATA_SEEDING_ENABLED", True)
    session = _FakeSession(case_count=3)

    class _PopulatedVectors:
        async def get_collection_count(self):
            return 5

    monkeypatch.setattr(embedding_module, "EmbeddingService", _PopulatedVectors)
    await main_module._ensure_demo_data_ready(session_factory=lambda: session)

    assert not any("INSERT INTO legal_cases" in sql for sql in session.executed)
    assert session.commits == 0


# ── Startup (lifespan) ───────────────────────────────────────────────────────


@pytest.fixture
def quiet_startup(monkeypatch):
    """Lifespan with migrations, Redis and model warmup replaced by fakes."""

    class _FakeRedis:
        async def ping(self):
            return True

    async def fake_get_redis():
        return _FakeRedis()

    monkeypatch.setattr(main_module, "run_migrations", AsyncMock())
    monkeypatch.setattr(main_module, "warm_pool", AsyncMock(return_value=0))
    monkeypatch.setattr(settings, "DATABASE_KEEPALIVE_SECONDS", 0)
    monkeypatch.setattr(main_module, "get_redis", fake_get_redis)
    monkeypatch.setattr(main_module, "redis_host_resolves", AsyncMock(return_value=True))
    monkeypatch.setattr(main_module, "close_redis", AsyncMock())
    monkeypatch.setattr(settings, "SKIP_MODEL_WARMUP", True)
    monkeypatch.setattr(settings, "CHROMA_MODE", "embedded")


async def test_embedded_startup_does_not_seed_when_disabled(monkeypatch, quiet_startup):
    monkeypatch.setattr(settings, "DEMO_DATA_SEEDING_ENABLED", False)
    monkeypatch.setattr(
        database_module, "AsyncSessionLocal", _forbidden_session_factory
    )
    monkeypatch.setattr(
        embedding_module, "EmbeddingService", _ForbiddenEmbeddingService
    )
    warnings: list[str] = []
    monkeypatch.setattr(
        main_module.logger, "warning", lambda msg, *a, **k: warnings.append(msg)
    )

    async with main_module.lifespan(main_module.app):
        pass

    # The bootstrap's own failures are swallowed as "non-fatal" warnings, so
    # also check that it did not try (and fail) to reach the database.
    assert not any("Demo data bootstrap failed" in w for w in warnings)
    main_module.run_migrations.assert_awaited_once()


async def test_embedded_startup_runs_the_bootstrap_when_enabled(
    monkeypatch, quiet_startup
):
    monkeypatch.setattr(settings, "DEMO_DATA_SEEDING_ENABLED", True)
    calls = []

    async def fake_bootstrap(session_factory=None):
        calls.append(session_factory)

    monkeypatch.setattr(main_module, "_ensure_demo_data_ready", fake_bootstrap)
    async with main_module.lifespan(main_module.app):
        pass
    assert calls == [None]
