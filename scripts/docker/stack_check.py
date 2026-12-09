"""ChronoLegal stack check: READ-ONLY. Run inside the backend container:

    docker compose -p chronolegal -f docker-compose.deploy.yml exec -T -u appuser backend python - < scripts/docker/stack_check.py

Checks the database (connection, migration revision, judgment count), Redis
and the vector index. It writes nothing, and never prints connection strings,
passwords or keys. Exit code = number of failed checks.
"""

import asyncio
import sqlite3
import sys

sys.path.insert(0, "/app")

EXPECTED_REVISION = "0003"
fails = 0


def ok(msg):
    print(f"  [ OK ] {msg}")


def bad(msg):
    global fails
    fails += 1
    print(f"  [FAIL] {msg}")


async def database():
    from sqlalchemy import text

    from app.core.database import engine

    try:
        async with engine.connect() as conn:
            rev = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalar()
            cases = (await conn.execute(text("SELECT count(*) FROM legal_cases"))).scalar()
        if rev == EXPECTED_REVISION:
            ok(f"database reachable; migration {rev} (matches the code); {cases} judgments")
        else:
            bad(f"database migration is {rev}, code expects {EXPECTED_REVISION}")
    except Exception as exc:  # message only: no connection details
        bad(f"database not reachable ({type(exc).__name__})")
    finally:
        await engine.dispose()


async def redis():
    from app.core.redis import cache

    if await cache.ping_strict():
        ok("redis answers (session store and rate limits)")
    else:
        bad("redis did not answer")


def vector_index():
    from app.core.config import settings

    path = f"{settings.CHROMA_PERSIST_DIRECTORY}/chroma.sqlite3"
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        n = con.execute("SELECT count(*) FROM embeddings").fetchone()[0]
        con.close()
        if n > 0:
            ok(f"vector index present: {n} passages ({path})")
        else:
            bad(f"vector index is empty ({path})")
    except Exception as exc:
        bad(f"vector index not readable at {path} ({type(exc).__name__}: {exc})")


async def main():
    print("Inside the backend container:")
    await database()
    await redis()
    vector_index()


asyncio.run(main())
sys.exit(fails)
