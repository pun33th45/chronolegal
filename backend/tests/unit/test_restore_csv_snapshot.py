"""scripts/backup/restore_csv_snapshot.py: snapshot validation and target
refusals. A synthetic snapshot in tmp_path; no database is contacted."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "backup" / "restore_csv_snapshot.py"
spec = importlib.util.spec_from_file_location("restore_csv_snapshot", SCRIPT)
restore = importlib.util.module_from_spec(spec)
spec.loader.exec_module(restore)

HEADERS = {
    "users": "id,email,username,hashed_password,is_active,is_verified,is_admin,created_at,updated_at",
    "legal_cases": "id,case_id,case_name,is_embedded,chunk_count,citation_count,created_at,updated_at",
    "case_chunks": "id,case_id,chunk_index,content,created_at,updated_at",
    "conversations": "id,user_id,title,is_archived,message_count,created_at,updated_at",
    "messages": "id,conversation_id,role,content,created_at,updated_at",
    "search_logs": "id,query,created_at,updated_at",
    "search_feedback": "id,created_at,updated_at",
}


def _snapshot(tmp_path, rows=None, revision=None, extra_column=None):
    db = tmp_path / "snap" / "db"
    db.mkdir(parents=True)
    tables = {}
    for table, header in HEADERS.items():
        n = (rows or {}).get(table, 0)
        cols = header + (f",{extra_column}" if extra_column and table == "users" else "")
        body = "".join(f"row{i}" + "," * cols.count(",") + "\n" for i in range(n))
        (db / f"{table}.csv").write_text(cols + "\n" + body, encoding="utf-8")
        tables[table] = {"rows": n}
    manifest = {"alembic_version": revision or restore.repo_head_revision(), "tables": tables}
    (db / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path / "snap"


def test_valid_snapshot_passes_dry_run(tmp_path):
    snap = _snapshot(tmp_path, rows={"users": 1, "legal_cases": 2})
    assert restore.check_snapshot(snap)["tables"]["legal_cases"]["rows"] == 2


def test_row_count_mismatch_is_refused(tmp_path):
    snap = _snapshot(tmp_path, rows={"users": 1})
    manifest = json.loads((snap / "db" / "MANIFEST.json").read_text())
    manifest["tables"]["users"]["rows"] = 5
    (snap / "db" / "MANIFEST.json").write_text(json.dumps(manifest))
    with pytest.raises(restore.RestoreRefused, match="users: 1 rows in the CSV, manifest says 5"):
        restore.check_snapshot(snap)


def test_column_unknown_to_the_current_schema_is_refused(tmp_path):
    with pytest.raises(restore.RestoreRefused, match="not in the current schema"):
        restore.check_snapshot(_snapshot(tmp_path, extra_column="password_plain"))


def test_snapshot_from_another_schema_revision_is_refused(tmp_path):
    with pytest.raises(restore.RestoreRefused, match="revision 0001"):
        restore.check_snapshot(_snapshot(tmp_path, revision="0001"))


def test_missing_table_is_refused(tmp_path):
    snap = _snapshot(tmp_path)
    (snap / "db" / "messages.csv").unlink()
    with pytest.raises(restore.RestoreRefused, match="messages: missing"):
        restore.check_snapshot(snap)


@pytest.mark.parametrize("url, reason", [
    ("postgresql://u:p@aws-0-ap-southeast-2.pooler.supabase.com:5432/postgres", "Supabase/pooler"),
    ("postgresql://u:p@db.abcdefgh.supabase.co:5432/postgres", "Supabase/pooler"),
    ("postgresql://u:p@localhost:6543/chronolegal_test", "Supabase/pooler"),
    ("postgresql://u:p@localhost:5432", "must be postgresql://"),
    ("mysql://u:p@localhost/x", "must be postgresql://"),
])
def test_unsafe_targets_are_refused(url, reason):
    with pytest.raises(restore.RestoreRefused, match=reason):
        restore.check_target(url)


def test_the_applications_own_database_is_refused(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://app:pw@localhost:5432/chronolegal")
    with pytest.raises(restore.RestoreRefused, match="application's own DATABASE_URL"):
        restore.check_target("postgresql://other:pw@localhost:5432/chronolegal")
    restore.check_target("postgresql://other:pw@localhost:5432/chronolegal_restore_test")  # a different database: allowed
