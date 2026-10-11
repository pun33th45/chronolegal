#!/usr/bin/env bash
# Backs up ChronoLegal's application data from a remote PostgreSQL such as
# Supabase, with the host's own pg_dump (no Docker). The free Supabase plan
# keeps no restorable backups, so run this regularly.
#
# What it dumps: the `public` schema only — ChronoLegal's tables and
# alembic_version. Supabase's own schemas (auth, storage, …) are not
# ChronoLegal data and are left out. Custom format (-Fc), restorable with
# pg_restore (see docs/deployment.md, "Backing up a Supabase database").
#
# Read-only: pg_dump never modifies the source database, and this script
# never restores anything.
#
# Required environment (never hardcoded, never printed):
#   CHRONOLEGAL_BACKUP_DATABASE_URL
#       libpq URL: postgresql://USER:PASSWORD@HOST:5432/postgres
#       Use Supabase's direct connection or SESSION pooler (port 5432).
#       Not the app's "postgresql+asyncpg://" URL and not the transaction
#       pooler (port 6543), which pg_dump cannot use.
#
# Optional:
#   BACKUP_DIR  (default: <repo>/backups/supabase)
#   PG_DUMP     (default: pg_dump) — must be >= the server's major version
#   PG_RESTORE  (default: pg_restore) — used to check the archive is readable
#
# Usage: scripts/backup/backup_supabase.sh
# Exit status: 0 on success; non-zero if no complete backup was written.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

URL="${CHRONOLEGAL_BACKUP_DATABASE_URL:-}"
if [ -z "$URL" ]; then
  echo "ERROR: CHRONOLEGAL_BACKUP_DATABASE_URL is not set — refusing to guess a database" >&2
  exit 2
fi
case "$URL" in
  postgresql://* | postgres://*) ;;
  *)
    echo "ERROR: CHRONOLEGAL_BACKUP_DATABASE_URL must be a libpq URL starting with postgresql:// (not postgresql+asyncpg://)" >&2
    exit 2
    ;;
esac
case "$URL" in
  *:6543/* | *:6543)
    echo "ERROR: port 6543 is Supabase's transaction pooler, which pg_dump cannot use — use the session pooler (5432)" >&2
    exit 2
    ;;
esac

PG_DUMP="${PG_DUMP:-pg_dump}"
PG_RESTORE="${PG_RESTORE:-pg_restore}"
if ! command -v "$PG_DUMP" >/dev/null 2>&1; then
  echo "ERROR: $PG_DUMP not found — install the PostgreSQL client tools (same or newer major version as the server)" >&2
  exit 3
fi

BACKUP_DIR="${BACKUP_DIR:-$REPO_ROOT/backups/supabase}"
umask 077
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR" 2>/dev/null || true

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST="$BACKUP_DIR/chronolegal_supabase_${TIMESTAMP}.dump"
TMP_DEST="${DEST}.partial"
trap 'rm -f "$TMP_DEST"' EXIT

echo "Backing up the public schema to $DEST ..."
# The URL goes to pg_dump as an argument only; it is never echoed.
if ! "$PG_DUMP" --dbname="$URL" --format=custom --schema=public \
    --no-owner --no-privileges --file="$TMP_DEST"; then
  echo "ERROR: pg_dump failed — no backup was written" >&2
  exit 1
fi
if [ ! -s "$TMP_DEST" ]; then
  echo "ERROR: pg_dump produced an empty file — no backup was written" >&2
  exit 1
fi
if command -v "$PG_RESTORE" >/dev/null 2>&1; then
  if ! "$PG_RESTORE" --list "$TMP_DEST" >/dev/null; then
    echo "ERROR: the dump is not a readable pg_restore archive — no backup was written" >&2
    exit 1
  fi
else
  echo "WARNING: $PG_RESTORE not found — archive readability not checked" >&2
fi

mv "$TMP_DEST" "$DEST"
trap - EXIT
chmod 600 "$DEST" 2>/dev/null || true
echo "Backup complete: $DEST ($(wc -c < "$DEST" | tr -d ' ') bytes)"
