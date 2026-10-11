"""Guarded CREATE/DROP DATABASE helpers for the migration and backup tests.

These tests build throwaway databases on the test server. Their admin
connection is derived only from the validated TEST_DATABASE_URL (never from
the application's DATABASE_URL), every derived name must match
^chronolegal_[a-z0-9_]*test[a-z0-9_]*$, and the server must pass the live
checks (sentinel present, not Supabase) before any DDL. Without the opt-in the
calling test is skipped, so invoking it directly is safe too.
"""

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine

from tests import _db_guard as db_guard


def test_server() -> URL:
    if not db_guard.database_tests_enabled():
        pytest.skip(
            "needs an isolated test database: set CHRONOLEGAL_TEST_DATABASE=1 "
            "and TEST_DATABASE_URL (see tests/_db_guard.py)"
        )
    return db_guard.validated_test_url()


test_server.__test__ = False  # a helper, not a test


def db_url(name: str) -> str:
    return db_guard.disposable_database_url(test_server(), name)


async def _admin_execute(db_name: str, statements: list[str]) -> None:
    base = test_server()
    await db_guard.assert_admin_ddl_allowed(base, db_name)
    admin_engine = create_async_engine(
        db_guard.admin_database_url(base), isolation_level="AUTOCOMMIT"
    )
    try:
        async with admin_engine.connect() as conn:
            await db_guard.assert_no_supabase_signature(conn)
            for statement in statements:
                await conn.execute(sa.text(statement))
    finally:
        await admin_engine.dispose()


async def create_disposable_db(db_name: str) -> None:
    await _admin_execute(
        db_name,
        [
            f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)',
            f'CREATE DATABASE "{db_name}"',
        ],
    )


async def drop_disposable_db(db_name: str) -> None:
    await _admin_execute(db_name, [f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'])
