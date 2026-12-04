#!/usr/bin/env python
"""Restore (or verify) a CSV table snapshot of ChronoLegal's database.

The snapshots under backups/<name>/db/ hold one PostgreSQL CSV export per
table (`COPY ... TO ... CSV HEADER`) plus MANIFEST.json (alembic revision and
row count per table). restore_db.sh only restores pg_dump archives, so these
snapshots had no restore path; this is it.

Restore = on an EMPTY, non-production PostgreSQL database:
  1. `alembic upgrade head` creates the schema (the snapshot's revision must
     equal the repository's head);
  2. each table is loaded with PostgreSQL's own COPY ... FROM ... CSV HEADER
     (so NULL vs empty string, arrays, booleans and JSON keep their exact
     meaning), parents before children;
  3. row counts are compared with the manifest.

Safety:
  * the target comes only from CHRONOLEGAL_RESTORE_DATABASE_URL and is never
    printed;
  * Supabase / pooler hosts and the application's own DATABASE_URL are
    refused — this script never restores over production (for disaster
    recovery use a pg_dump archive with scripts/backup/restore_db.sh);
  * a target whose ChronoLegal tables already contain rows is refused.

  --dry-run needs no database: it validates the manifest, the schema revision,
  the CSV columns against the current models and every table's row count.

Usage (from the repository root, with the backend virtualenv):
  backend/.venv/Scripts/python.exe scripts/backup/restore_csv_snapshot.py backups/<name> --dry-run
  CHRONOLEGAL_RESTORE_DATABASE_URL=postgresql://user:pw@localhost:5432/chronolegal_restore_test \\
      backend/.venv/Scripts/python.exe scripts/backup/restore_csv_snapshot.py backups/<name>
"""

import argparse
import asyncio
import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
# Parents before children (foreign keys).
TABLE_ORDER = ["users", "legal_cases", "case_chunks", "conversations", "messages", "search_logs", "search_feedback"]
csv.field_size_limit(2**31 - 1)


class RestoreRefused(Exception):
    pass


def repo_head_revision() -> str:
    revs, downs = set(), set()
    for f in (BACKEND / "db_migrations" / "versions").glob("*.py"):
        text = f.read_text(encoding="utf-8")
        rev = re.search(r'^revision[^=]*=\s*"([^"]+)"', text, re.M)
        down = re.search(r'^down_revision[^=]*=\s*"([^"]+)"', text, re.M)
        if rev:
            revs.add(rev.group(1))
        if down:
            downs.add(down.group(1))
    heads = revs - downs
    if len(heads) != 1:
        raise RestoreRefused(f"cannot determine a single migration head (found {sorted(heads)})")
    return heads.pop()


def model_columns() -> dict[str, set[str]]:
    sys.path.insert(0, str(BACKEND))
    # Only the table definitions are needed here: no database is contacted
    # and no secret is used, so placeholders suffice when none are set.
    os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://restore:restore@db.invalid:5432/none")
    os.environ.setdefault("SECRET_KEY", "schema-validation-only-not-a-secret")
    from app.core.database import Base
    import app.models  # noqa: F401  (registers every table)

    return {name: {c.name for c in table.columns} for name, table in Base.metadata.tables.items()}


def check_snapshot(snapshot: Path) -> dict:
    """Validate a snapshot without touching any database. Returns the manifest."""
    db = snapshot / "db" if (snapshot / "db").is_dir() else snapshot
    manifest_path = db / "MANIFEST.json"
    if not manifest_path.exists():
        raise RestoreRefused(f"no MANIFEST.json in {db}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    head = repo_head_revision()
    if manifest.get("alembic_version") != head:
        raise RestoreRefused(f"snapshot is at revision {manifest.get('alembic_version')}, the repository head is {head}")
    columns = model_columns()
    problems = []
    for table in TABLE_ORDER:
        info = manifest.get("tables", {}).get(table)
        path = db / f"{table}.csv"
        if info is None or not path.exists():
            problems.append(f"{table}: missing from the snapshot")
            continue
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, [])
            rows = sum(1 for _ in reader)
        unknown = set(header) - columns.get(table, set())
        if unknown:
            problems.append(f"{table}: columns not in the current schema: {sorted(unknown)}")
        if rows != info.get("rows"):
            problems.append(f"{table}: {rows} rows in the CSV, manifest says {info.get('rows')}")
        print(f"  {table:16s} rows {rows:>6}  columns {len(header):>2}  ok" if not unknown and rows == info.get("rows") else f"  {table}: PROBLEM")
    if problems:
        raise RestoreRefused("snapshot failed validation: " + "; ".join(problems))
    return manifest


def check_target(url: str) -> None:
    parsed = urlparse(url.replace("+asyncpg", ""))
    host = (parsed.hostname or "").lower()
    if not parsed.scheme.startswith("postgres") or not host or not parsed.path.strip("/"):
        raise RestoreRefused("CHRONOLEGAL_RESTORE_DATABASE_URL must be postgresql://user:pw@host:port/dbname")
    if "supabase" in host or "pooler" in host or parsed.port == 6543:
        raise RestoreRefused("the target is a Supabase/pooler host — this script never restores over production")
    app_url = os.environ.get("DATABASE_URL", "")
    if app_url:
        app = urlparse(app_url.replace("+asyncpg", ""))
        if (app.hostname or "").lower() == host and app.path == parsed.path and app.port == parsed.port:
            raise RestoreRefused("the target is the application's own DATABASE_URL")


def _tls() -> dict:
    """TLS for hosted targets: DATABASE_SSL ("" / "require" / "verify-full"), the
    same setting the app and alembic use (alembic inherits it from this process)."""
    from app.core.database import ssl_connect_args

    return ssl_connect_args(os.environ.get("DATABASE_SSL", ""))


async def restore(snapshot: Path, url: str) -> None:
    import asyncpg

    db = snapshot / "db" if (snapshot / "db").is_dir() else snapshot
    manifest = json.loads((db / "MANIFEST.json").read_text(encoding="utf-8"))
    plain = url.replace("postgresql+asyncpg://", "postgresql://")

    conn = await asyncpg.connect(plain, **_tls())
    try:
        for table in TABLE_ORDER:
            exists = await conn.fetchval("SELECT to_regclass($1)", f"public.{table}")
            if exists and await conn.fetchval(f'SELECT EXISTS (SELECT 1 FROM public."{table}")'):
                raise RestoreRefused(f"target table {table} already contains rows — restore only into an empty database")
    finally:
        await conn.close()

    print("Creating the schema with alembic upgrade head ...")
    env = {**os.environ, "DATABASE_URL": plain.replace("postgresql://", "postgresql+asyncpg://", 1)}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True)

    conn = await asyncpg.connect(plain, **_tls())
    try:
        async with conn.transaction():
            for table in TABLE_ORDER:
                path = db / f"{table}.csv"
                with path.open(encoding="utf-8", newline="") as fh:
                    header = next(csv.reader(fh))
                await conn.copy_to_table(table, source=str(path), columns=header, format="csv", header=True)
        mismatches = []
        for table in TABLE_ORDER:
            n = await conn.fetchval(f'SELECT count(*) FROM public."{table}"')
            expected = manifest["tables"][table]["rows"]
            print(f"  {table:16s} restored {n:>6} / expected {expected:>6}")
            if n != expected:
                mismatches.append(table)
        rev = await conn.fetchval("SELECT version_num FROM alembic_version")
        print(f"  alembic_version  {rev}")
        if mismatches:
            raise RestoreRefused(f"row counts differ for {mismatches}")
    finally:
        await conn.close()
    print("Restore complete and verified against the manifest.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("snapshot", type=Path, help="backups/<name> (or its db/ folder)")
    ap.add_argument("--dry-run", action="store_true", help="validate the snapshot only; no database is contacted")
    args = ap.parse_args()
    try:
        print(f"Validating {args.snapshot} ...")
        check_snapshot(args.snapshot)
        if args.dry_run:
            print("Dry run: snapshot is complete and matches the current schema. No database was contacted.")
            return 0
        url = os.environ.get("CHRONOLEGAL_RESTORE_DATABASE_URL", "")
        if not url:
            raise RestoreRefused("CHRONOLEGAL_RESTORE_DATABASE_URL is not set — refusing to guess a target")
        check_target(url)
        asyncio.run(restore(args.snapshot, url))
        return 0
    except RestoreRefused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
