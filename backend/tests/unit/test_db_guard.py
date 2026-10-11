"""Tests for the fail-closed test-database guard (tests/_db_guard.py).

Pure validation plus fake connections: nothing here connects to PostgreSQL,
Redis or any other service, and nothing imports `app`. Runnable on its own
without loading any conftest:

    pytest --noconftest tests/unit/test_db_guard.py
"""

import pytest

from tests import _db_guard as guard

SECRET = "s3cr3t-Pa55word"
LOCAL_OK = f"postgresql+asyncpg://chronolegal:{SECRET}@localhost:5432/chronolegal_test"
POOLER = "pooler.supabase.com"


@pytest.fixture(autouse=True)
def _isolated_capture(monkeypatch):
    """No real .env is read and no captured state leaks between tests."""
    monkeypatch.setattr(guard, "_captured", None)
    monkeypatch.setattr(guard, "_dotenv_files", lambda: [])


def _validate(raw, app_urls=(), app_envs=()):
    return guard.validate_test_database_url(
        raw, application_urls=list(app_urls), app_env_values=list(app_envs)
    )


def _refused(fn, *args, **kwargs) -> str:
    with pytest.raises(guard.TestDatabaseRefused) as exc:
        fn(*args, **kwargs)
    message = str(exc.value)
    assert SECRET not in message  # credentials never surface
    assert "REFUSING DESTRUCTIVE TEST DATABASE SETUP" in message
    return message


# ── Opt-in ───────────────────────────────────────────────────────────────────


def test_missing_opt_in_disables_database_tests():
    assert guard.database_tests_enabled({}) is False
    assert guard.database_tests_enabled({guard.OPT_IN_VAR: "0"}) is False
    _refused(guard.validated_test_url, {guard.TEST_DB_VAR: LOCAL_OK})


@pytest.mark.parametrize("value", ["true", "yes", "1 ", "01", "on"])
def test_opt_in_must_be_exactly_one(value):
    _refused(guard.database_tests_enabled, {guard.OPT_IN_VAR: value})


def test_opt_in_one_enables():
    assert guard.database_tests_enabled({guard.OPT_IN_VAR: "1"}) is True


def test_missing_test_url_never_falls_back_to_database_url():
    env = {guard.OPT_IN_VAR: "1", "DATABASE_URL": LOCAL_OK}
    message = _refused(guard.validated_test_url, env)
    assert guard.TEST_DB_VAR in message


# ── URL rules ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw",
    [
        # Supabase direct connection
        f"postgresql+asyncpg://postgres:{SECRET}@db.abcdefghijk.supabase.co:5432/postgres_test",
        # Supabase session pooler
        f"postgresql+asyncpg://p.ab:{SECRET}@aws-0-ap-southeast-2.{POOLER}:5432/chronolegal_test",
        # Supabase transaction pooler
        f"postgresql+asyncpg://p.ab:{SECRET}@aws-0-ap-southeast-2.{POOLER}:6543/chronolegal_test",
        f"postgresql+asyncpg://u:{SECRET}@my-pooler.internal:5432/chronolegal_test",
    ],
)
def test_supabase_and_pooler_hosts_are_refused(raw):
    message = _refused(_validate, raw)
    assert "Supabase or pooler" in message


def test_pooler_port_is_refused_even_on_localhost():
    message = _refused(
        _validate, f"postgresql+asyncpg://u:{SECRET}@localhost:6543/chronolegal_test"
    )
    assert "6543" in message


@pytest.mark.parametrize(
    "app_url",
    [
        LOCAL_OK,
        # different driver, host alias and implicit default port
        f"postgresql://other:{SECRET}@127.0.0.1/chronolegal_test",
        f"postgresql+psycopg2://chronolegal:{SECRET}@[::1]:5432/chronolegal_test?sslmode=disable",
        f"postgresql+asyncpg://chronolegal:{SECRET}@LOCALHOST:5432/CHRONOLEGAL_TEST",
    ],
)
def test_test_url_equal_to_application_url_is_refused(app_url):
    message = _refused(_validate, LOCAL_OK, app_urls=[app_url])
    assert "application's own database" in message


def test_different_application_database_is_allowed():
    url = _validate(
        LOCAL_OK,
        app_urls=[f"postgresql+asyncpg://u:{SECRET}@localhost:5432/chronolegal"],
    )
    assert url.database == "chronolegal_test"


def test_production_is_refused():
    message = _refused(_validate, LOCAL_OK, app_envs=["production"])
    assert "production" in message


@pytest.mark.parametrize(
    "name", ["postgres", "chronolegal", "template1", "template0_test", "appdb", "prod"]
)
def test_unsafe_database_names_are_refused(name):
    _refused(_validate, f"postgresql+asyncpg://u:{SECRET}@localhost:5432/{name}")


def test_missing_database_name_is_refused():
    _refused(_validate, f"postgresql+asyncpg://u:{SECRET}@localhost:5432")


@pytest.mark.parametrize(
    "host", ["10.0.0.5", "db.example.com", "staging-db", "0.0.0.0"]
)
def test_unapproved_hosts_are_refused(host):
    message = _refused(
        _validate, f"postgresql+asyncpg://u:{SECRET}@{host}:5432/chronolegal_test"
    )
    assert "allowlist" in message


@pytest.mark.parametrize(
    "raw",
    [
        f"postgresql://u:{SECRET}@localhost:5432/chronolegal_test",
        f"postgresql+psycopg2://u:{SECRET}@localhost:5432/chronolegal_test",
        f"sqlite+aiosqlite:///{SECRET}_test.db",
    ],
)
def test_non_asyncpg_drivers_are_refused(raw):
    _refused(_validate, raw)


@pytest.mark.parametrize(
    "raw", ["", "   ", "not a url", f"postgresql+asyncpg://u:{SECRET}@[bad"]
)
def test_malformed_urls_are_refused_without_leaking(raw):
    _refused(_validate, raw)


@pytest.mark.parametrize(
    "host",
    ["localhost", "127.0.0.1", "[::1]", "postgres"],
)
def test_valid_local_test_urls_are_accepted(host):
    url = _validate(f"postgresql+asyncpg://u:{SECRET}@{host}:5432/chronolegal_test")
    assert url.database == "chronolegal_test"


# ── Process environment ──────────────────────────────────────────────────────


def test_default_environment_points_everything_at_refused_targets():
    env = {
        "DATABASE_URL": LOCAL_OK,
        guard.TEST_DB_VAR: LOCAL_OK,
        "REDIS_URL": "redis://real-redis:6379/0",
    }
    enabled = guard.configure_test_environment(env)
    assert enabled is False  # TEST_DATABASE_URL alone is not an opt-in
    assert env["DATABASE_URL"] == guard.REFUSED_DATABASE_URL
    assert env["REDIS_URL"] == guard.REFUSED_REDIS_URL
    assert ".invalid" in env["DATABASE_URL"] and ".invalid" in env["REDIS_URL"]


def test_opt_in_with_valid_url_uses_only_the_test_database():
    app_url = f"postgresql+asyncpg://u:{SECRET}@localhost:5432/chronolegal"
    env = {guard.OPT_IN_VAR: "1", guard.TEST_DB_VAR: LOCAL_OK, "DATABASE_URL": app_url}
    assert guard.configure_test_environment(env) is True
    assert guard.same_database(
        guard.make_url(env["DATABASE_URL"]), guard.make_url(LOCAL_OK)
    )
    assert env["REDIS_URL"] == guard.REFUSED_REDIS_URL  # no TEST_REDIS_URL given


def test_opt_in_compares_against_the_original_application_url():
    """DATABASE_URL is rewritten to the test URL; the comparison must still
    use the application's original value captured beforehand."""
    env = {guard.OPT_IN_VAR: "1", guard.TEST_DB_VAR: LOCAL_OK, "DATABASE_URL": LOCAL_OK}
    _refused(guard.configure_test_environment, env)


def test_opt_in_refuses_production_from_env():
    env = {guard.OPT_IN_VAR: "1", guard.TEST_DB_VAR: LOCAL_OK, "APP_ENV": "production"}
    _refused(guard.configure_test_environment, env)


def test_production_in_dotenv_is_refused(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text("APP_ENV=production\n", encoding="utf-8")
    monkeypatch.setattr(guard, "_dotenv_files", lambda: [dotenv])
    _refused(
        guard.configure_test_environment,
        {guard.OPT_IN_VAR: "1", guard.TEST_DB_VAR: LOCAL_OK},
    )


def test_application_url_in_dotenv_is_compared(tmp_path, monkeypatch):
    dotenv = tmp_path / ".env"
    dotenv.write_text(f"DATABASE_URL={LOCAL_OK}\n", encoding="utf-8")
    monkeypatch.setattr(guard, "_dotenv_files", lambda: [dotenv])
    _refused(
        guard.configure_test_environment,
        {guard.OPT_IN_VAR: "1", guard.TEST_DB_VAR: LOCAL_OK},
    )


def test_test_redis_url_must_be_local():
    env = {
        guard.OPT_IN_VAR: "1",
        guard.TEST_DB_VAR: LOCAL_OK,
        guard.TEST_REDIS_VAR: "redis://localhost:6379/0",
    }
    guard.configure_test_environment(env)
    assert env["REDIS_URL"] == "redis://localhost:6379/0"

    for remote in (
        "redis://cache.example.com:6379/0",
        f"rediss://default:{SECRET}@x.upstash.io:6379",
    ):
        _refused(guard.validate_test_redis_url, remote)


# ── Derived databases ────────────────────────────────────────────────────────


def test_disposable_database_names_must_match_the_strict_pattern():
    base = _validate(LOCAL_OK)
    url = guard.disposable_database_url(base, "chronolegal_migration_test_fresh")
    assert guard.make_url(url).database == "chronolegal_migration_test_fresh"
    assert guard.make_url(guard.admin_database_url(base)).database == "postgres"
    for bad in (
        "postgres",
        "chronolegal",
        "chronolegal_prod",
        "other_test",
        'chronolegal_test"; DROP',
    ):
        _refused(guard.disposable_database_url, base, bad)


async def test_admin_ddl_refuses_bad_names_before_connecting():
    base = _validate(LOCAL_OK)
    with pytest.raises(guard.TestDatabaseRefused):
        await guard.assert_admin_ddl_allowed(base, "postgres")


# ── Live-target checks (fake connection, no database) ────────────────────────


class FakeConnection:
    def __init__(self, current="chronolegal_test", supabase=False, sentinel=True):
        self.answers = {
            "current_database": current,
            "supabase_admin": supabase,
            "to_regclass": sentinel,
        }
        self.statements: list[str] = []

    async def scalar(self, statement, *args, **kwargs):
        sql = str(statement)
        self.statements.append(sql)
        for marker, value in self.answers.items():
            if marker in sql:
                return value
        raise AssertionError(f"unexpected query: {sql}")


async def test_live_database_name_mismatch_is_refused():
    with pytest.raises(
        guard.TestDatabaseRefused, match="not the validated test database"
    ):
        await guard.assert_live_target_is_test_db(
            FakeConnection(current="postgres"), "chronolegal_test"
        )


async def test_live_supabase_signature_is_refused():
    with pytest.raises(guard.TestDatabaseRefused, match="looks like Supabase"):
        await guard.assert_live_target_is_test_db(
            FakeConnection(supabase=True), "chronolegal_test"
        )


async def test_missing_sentinel_is_refused():
    with pytest.raises(guard.TestDatabaseRefused, match="chronolegal_test_sentinel"):
        await guard.assert_live_target_is_test_db(
            FakeConnection(sentinel=False), "chronolegal_test"
        )


async def test_valid_live_target_passes_with_read_only_queries():
    conn = FakeConnection()
    await guard.assert_live_target_is_test_db(conn, "chronolegal_test")
    assert len(conn.statements) == 3
    assert all(s.lstrip().upper().startswith("SELECT") for s in conn.statements)
