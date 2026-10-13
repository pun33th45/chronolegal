"""POST /benchmarks/runs error handling: a server fault is logged under an
error id and reported with that id (never internal details); validation and
conflict errors keep their own actionable reason. Fakes only — no database,
no vector store."""

import re
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from loguru import logger

from app.api.v1.endpoints import benchmarks as ep
from app.core.config import settings
from app.services import benchmark_runs as svc

CORPUS = SimpleNamespace(ids=[], documents=[], metadatas=[])
USER = SimpleNamespace(id="u1", is_admin=True)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BENCHMARK_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "BENCHMARK_RUNS_ADMIN_ONLY", False)
    monkeypatch.setattr(svc, "load_corpus_cached", lambda force=False: (CORPUS, object()))
    svc._active.clear()
    yield
    svc._active.clear()


@pytest.mark.asyncio
async def test_server_fault_is_logged_with_an_id_and_reported_safely(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret internal path C:/x/y")

    monkeypatch.setattr(svc, "start_run", boom)
    logged: list[str] = []
    sink = logger.add(lambda m: logged.append(str(m)), level="ERROR")
    try:
        with pytest.raises(HTTPException) as err:
            await ep.start_run(ep.RunRequest(dataset_id="demo_set"), current_user=USER)
    finally:
        logger.remove(sink)
    assert err.value.status_code == 500
    error_id = re.search(r"error id ([0-9a-f]{8})", err.value.detail).group(1)
    assert "secret internal path" not in err.value.detail  # no internals in the response
    assert any(error_id in line and "RuntimeError" in line for line in logged)  # traceback logged under the id


@pytest.mark.asyncio
async def test_validation_error_keeps_its_reason():
    with pytest.raises(HTTPException) as err:
        await ep.start_run(ep.RunRequest(dataset_id="no_such_dataset"), current_user=USER)
    assert 400 <= err.value.status_code < 500
    assert "error id" not in err.value.detail and err.value.detail


@pytest.mark.asyncio
async def test_conflict_is_passed_through(monkeypatch):
    monkeypatch.setattr(svc, "active_run_id", lambda: "run-1")
    with pytest.raises(HTTPException) as err:
        await ep.start_run(ep.RunRequest(dataset_id="demo_set"), current_user=USER)
    assert err.value.status_code == 409 and "already running" in err.value.detail
