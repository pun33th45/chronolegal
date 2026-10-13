"""Recreates ChronoLegal's missing database tables (create-only; never drops
anything). Run from the backend folder:  .venv\\Scripts\\python.exe recreate_tables.py"""
import asyncio

from sqlalchemy import text

import app.models  # noqa: F401 -- registers every table
from app.core.database import Base, engine


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, checkfirst=True))
    async with engine.connect() as conn:
        rows = await conn.execute(text("select table_name from information_schema.tables where table_schema = 'public' order by 1"))
        print("Tables now present:", ", ".join(r[0] for r in rows))
    await engine.dispose()


asyncio.run(main())
