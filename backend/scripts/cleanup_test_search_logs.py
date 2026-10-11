"""Remove the search_logs rows created by latency measurements and smoke
tests on 2026-10-11 (not by real use).

A row is selected only if ALL of these hold:
* created between 17:15:00 and 17:41:00 UTC on 2026-10-11 (22:45-23:11 IST),
  the window in which the measurements and smoke tests ran;
* it belongs to the single account they ran as (the only user that existed;
  pass --user-id to name it explicitly);
* its query is one of the test queries those runs used.

DRY RUN BY DEFAULT — lists the matching rows and changes nothing. With
--apply it deletes exactly the listed rows, and refuses if the number found
differs from --expect (default 13), so a changed table is never cleaned up
blindly.

Run from backend/:
    .venv/Scripts/python.exe scripts/cleanup_test_search_logs.py            # preview
    .venv/Scripts/python.exe scripts/cleanup_test_search_logs.py --apply    # delete
"""

import argparse
import asyncio
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, func, select  # noqa: E402

from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models.search_log import SearchLog  # noqa: E402
from app.models.user import User  # noqa: E402

WINDOW_START = datetime(2026, 10, 11, 17, 15, 0, tzinfo=timezone.utc)
WINDOW_END = datetime(2026, 10, 11, 17, 41, 0, tzinfo=timezone.utc)
TEST_QUERIES = {
    "arrest guidelines custodial violence",
    "rights of an arrested person to inform a relative",
    "compensation for custodial death under Article 32",
    "duty of police to prepare an arrest memo",
    "medical examination of detainee every 48 hours",
    "handcuffing and torture in police custody",
}


async def main(apply: bool, expect: int, user_id: str | None) -> int:
    async with AsyncSessionLocal() as db:
        if user_id:
            uid = uuid.UUID(user_id)
        else:
            users = (await db.execute(select(User.id))).scalars().all()
            if len(users) != 1:
                print(f"{len(users)} users exist — pass --user-id to say which account ran the tests.")
                return 1
            uid = users[0]

        where = (
            SearchLog.user_id == uid,
            SearchLog.created_at >= WINDOW_START,
            SearchLog.created_at < WINDOW_END,
            SearchLog.query.in_(TEST_QUERIES),
        )
        rows = (await db.execute(select(SearchLog).where(*where).order_by(SearchLog.created_at))).scalars().all()
        total = (await db.execute(select(func.count(SearchLog.id)))).scalar_one()

        for r in rows:
            print(f"  {r.created_at.isoformat(timespec='seconds')}  {r.latency_ms or 0:>5} ms  {r.query}")
        print(f"\n{len(rows)} matching row(s) of {total} in search_logs (expected {expect}).")

        if not apply:
            print("Dry run — nothing deleted. Re-run with --apply to delete exactly these rows.")
            await db.rollback()
        elif len(rows) != expect:
            print(f"Refusing to delete: found {len(rows)}, expected {expect}. Check the list, then pass --expect.")
            await db.rollback()
            return 1
        else:
            ids = [r.id for r in rows]
            result = await db.execute(delete(SearchLog).where(SearchLog.id.in_(ids)))
            await db.commit()
            print(f"Deleted {result.rowcount} row(s).")
    await engine.dispose()
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--apply", action="store_true", help="delete the listed rows (default: preview only)")
    p.add_argument("--expect", type=int, default=13, help="number of rows that must match for --apply (default 13)")
    p.add_argument("--user-id", help="account the tests ran as (default: the only user)")
    a = p.parse_args()
    sys.exit(asyncio.run(main(a.apply, a.expect, a.user_id)))
