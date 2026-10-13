# Backup and restore

ChronoLegal has two kinds of database backup. Use the matching restore path. Never restore over the live database while testing.

| Backup | Made by | Restore with |
|---|---|---|
| PostgreSQL archive (`*.dump`, `pg_dump -Fc`) | `scripts/backup/backup_supabase.sh` (Supabase) or `backup_db.sh` (Docker Postgres) | `scripts/backup/restore_db.sh <file> <new_db>` or `pg_restore` |
| CSV table snapshot (`backups/<name>/db/*.csv` + `MANIFEST.json`) | ad-hoc snapshots taken before data backfills | `scripts/backup/restore_csv_snapshot.py` |

The vector store is backed up separately, as a copy of the `chroma_data` directory (for example, `backups/<name>/chroma_data`).

## 1. Take a proper archive before a demo or a risky change

This step needs the PostgreSQL client tools (`pg_dump` and `pg_restore`, version 15 or newer for Supabase).

1. Set the connection string in your shell. Never put it in a file in the repository.
   - Use Supabase's **session pooler or direct connection** on port **5432**.
   - Do not use the transaction pooler on port 6543.
2. Run the backup script. It dumps the `public` schema only, and checks the archive with `pg_restore --list`.

```bash
export CHRONOLEGAL_BACKUP_DATABASE_URL='postgresql://USER:PASSWORD@HOST:5432/postgres'
scripts/backup/backup_supabase.sh
```

Also copy `backend/chroma_data`, preferably while the backend is stopped, so the copy is consistent.

## 2. Verify a backup by restoring it into a disposable database

Always restore into a **new, empty, local** database, never the production one.

**PostgreSQL archive:**
```bash
createdb chronolegal_restore_test
pg_restore --no-owner --dbname=postgresql://USER:PW@localhost:5432/chronolegal_restore_test backups/supabase/<file>.dump
```

**CSV snapshot:**
1. Validate the snapshot first. This needs no database.
2. Then restore into the empty test database.

```bash
backend/.venv/Scripts/python.exe scripts/backup/restore_csv_snapshot.py backups/<name> --dry-run
export CHRONOLEGAL_RESTORE_DATABASE_URL='postgresql://USER:PW@localhost:5432/chronolegal_restore_test'
backend/.venv/Scripts/python.exe scripts/backup/restore_csv_snapshot.py backups/<name>
```

`restore_csv_snapshot.py`:
1. Creates the schema with `alembic upgrade head`. The snapshot's revision must equal the repository head.
2. Loads each table with PostgreSQL's own `COPY … CSV HEADER`, parents first.
3. Checks every row count against the manifest.

It refuses to run against:
- Supabase or pooler hosts;
- the application's own `DATABASE_URL`;
- any database whose ChronoLegal tables already contain rows.

## Known limits

- **Old snapshots:** the CSV snapshots in `backups/` (11 Oct 2026) predate later uploads. They contain 1 user and 1–2 judgments, so they cannot recover the current data. Take a fresh archive (section 1).
- **Not verified:** at the time of writing, no restore has been verified on this machine. The PostgreSQL client tools and a disposable PostgreSQL server were not available.
- **Sensitive files:** CSV snapshots include `users.csv` (emails, password hashes). Keep `backups/` private. It is git-ignored.
