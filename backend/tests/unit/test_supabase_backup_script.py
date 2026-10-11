"""Tests scripts/backup/backup_supabase.sh with a stub pg_dump/pg_restore —
no database, no network. Covers the refusal paths (missing, wrong-driver
and transaction-pooler URLs, missing pg_dump), the success path, failure
cleanup, and that the connection URL (with its password) is never printed.
"""

import os
import subprocess
from pathlib import Path

import pytest

_SCRIPT = (
    Path(__file__).resolve().parents[3] / "scripts" / "backup" / "backup_supabase.sh"
)
_PASSWORD = "Sup3r-Secret-Pw"
_GOOD_URL = (
    f"postgresql://postgres.ref:{_PASSWORD}@aws-0-x.pooler.supabase.com:5432/postgres"
)


@pytest.fixture(autouse=True)
def _skip_if_no_bash():
    try:
        subprocess.run(
            ["bash", "--version"], capture_output=True, timeout=5, check=True
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip("bash not available in this environment")


def _stub(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / name
    path.write_text("#!/usr/bin/env bash\n" + body + "\n")
    path.chmod(0o755)
    return path


def _run(tmp_path: Path, url, pg_dump_body: str = None, pg_restore_ok: bool = True):
    env = {
        k: v for k, v in os.environ.items() if k != "CHRONOLEGAL_BACKUP_DATABASE_URL"
    }
    env["BACKUP_DIR"] = str(tmp_path / "backups")
    if url is not None:
        env["CHRONOLEGAL_BACKUP_DATABASE_URL"] = url
    if pg_dump_body is not None:
        env["PG_DUMP"] = str(_stub(tmp_path, "pg_dump", pg_dump_body))
    else:
        env["PG_DUMP"] = str(tmp_path / "missing-pg_dump")
    env["PG_RESTORE"] = str(
        _stub(tmp_path, "pg_restore", "exit 0" if pg_restore_ok else "exit 1")
    )
    return subprocess.run(
        ["bash", str(_SCRIPT)], capture_output=True, text=True, timeout=30, env=env
    )


# Writes something to the --file=... argument, like pg_dump -Fc would.
_WRITES_DUMP = (
    'for a in "$@"; do case "$a" in'
    ' --file=*) printf "PGDMP" > "${a#--file=}";; esac; done'
)


def _files(tmp_path: Path):
    backups = tmp_path / "backups"
    return sorted(p.name for p in backups.iterdir()) if backups.exists() else []


def test_refuses_without_an_explicit_url(tmp_path):
    result = _run(tmp_path, None, _WRITES_DUMP)
    assert result.returncode == 2
    assert "CHRONOLEGAL_BACKUP_DATABASE_URL is not set" in result.stderr
    assert _files(tmp_path) == []


def test_refuses_the_apps_asyncpg_url(tmp_path):
    result = _run(
        tmp_path,
        _GOOD_URL.replace("postgresql://", "postgresql+asyncpg://"),
        _WRITES_DUMP,
    )
    assert result.returncode == 2
    assert _PASSWORD not in result.stdout + result.stderr


def test_refuses_the_transaction_pooler(tmp_path):
    result = _run(tmp_path, _GOOD_URL.replace(":5432/", ":6543/"), _WRITES_DUMP)
    assert result.returncode == 2
    assert "6543" in result.stderr


def test_reports_missing_pg_dump(tmp_path):
    result = _run(tmp_path, _GOOD_URL, None)
    assert result.returncode == 3
    assert "not found" in result.stderr


def test_success_writes_one_complete_dump_and_never_prints_the_url(tmp_path):
    result = _run(tmp_path, _GOOD_URL, _WRITES_DUMP)
    assert result.returncode == 0, result.stderr
    files = _files(tmp_path)
    assert len(files) == 1 and files[0].startswith("chronolegal_supabase_")
    assert files[0].endswith(".dump")
    output = result.stdout + result.stderr
    assert _PASSWORD not in output and "pooler.supabase.com" not in output


def test_pg_dump_failure_leaves_no_partial_file(tmp_path):
    result = _run(tmp_path, _GOOD_URL, _WRITES_DUMP + "\nexit 1")
    assert result.returncode == 1
    assert _files(tmp_path) == []


def test_unreadable_archive_is_discarded(tmp_path):
    result = _run(tmp_path, _GOOD_URL, _WRITES_DUMP, pg_restore_ok=False)
    assert result.returncode == 1
    assert _files(tmp_path) == []
