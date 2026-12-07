"""status.json writes survive a concurrent reader on Windows.

os.replace fails with PermissionError (WinError 5) while another handle has
the target open — e.g. the Benchmarks page polling a running run. A live run
failed this way on 26 Oct 2026 (run 20261026T130430Z-7597d8)."""

import json
from pathlib import Path

import pytest

from app.services import benchmark_runs as svc


def test_rename_is_retried_while_the_file_is_briefly_locked(tmp_path, monkeypatch):
    real_replace = Path.replace
    calls = {"n": 0}

    def flaky(self, target):
        calls["n"] += 1
        if calls["n"] <= 3:
            raise PermissionError(5, "Access is denied")
        return real_replace(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    monkeypatch.setattr(svc.time, "sleep", lambda s: None)
    target = tmp_path / "status.json"
    svc._write_json(target, {"state": "running"})
    assert json.loads(target.read_text(encoding="utf-8")) == {"state": "running"}
    assert calls["n"] == 4
    assert not list(tmp_path.glob("*.tmp"))  # no temp file left behind


def test_a_lock_that_never_clears_still_fails_and_cleans_up(tmp_path, monkeypatch):
    def locked(self, target):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(Path, "replace", locked)
    monkeypatch.setattr(svc.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        svc._write_json(tmp_path / "status.json", {"state": "running"})
    assert not list(tmp_path.glob("*.tmp"))
