"""Additional benchmark suites (retrieval ablation, answer quality,
efficiency/robustness) — see app/services/benchmark_suites.py.

Same access rules as the main benchmark: viewing needs a signed-in user;
starting or cancelling a run, and adding human grades, need whoever may start
main benchmark runs (an administrator when BENCHMARK_RUNS_ADMIN_ONLY is set)."""

import asyncio
import secrets

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, PlainTextResponse
from loguru import logger
from pydantic import BaseModel, Field

from app.api.v1.endpoints.auth import get_current_admin
from app.api.v1.endpoints.benchmarks import can_run
from app.services import benchmark_runs as runs
from app.services import benchmark_suites as svc

router = APIRouter()


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except svc.SuiteError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    except runs.BenchmarkError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


class SuiteRunRequest(BaseModel):
    dataset_id: str = Field(min_length=1, max_length=100)
    rewrite: str = "off"
    trials: int | None = Field(default=None, ge=1, le=svc.MAX_TRIALS)
    configs: list[str] | None = Field(default=None, max_length=4)  # ablation
    judge: str = "none"  # answer_quality
    judge_model: str | None = Field(default=None, max_length=100)
    include_unsupported: bool = True


@router.get("/config")
async def suites_config(current_user=Depends(get_current_admin)):
    from benchmarks.suites.ablation import CONFIGS

    return {
        "can_run": can_run(current_user),
        "suites": [{"id": k, "description": v} for k, v in svc.SUITES.items()],
        "ablation_configs": [{"id": k, "label": c["label"], "stages": c["stages"]} for k, c in CONFIGS.items()],
        "judge_models": list(svc.JUDGE_MODELS),
        "max_trials": svc.MAX_TRIALS,
        "busy": svc.busy_reason(),
        "metric_definitions": svc.METRIC_DEFINITIONS,
    }


@router.get("/{suite}/runs")
async def list_suite_runs(suite: str, current_user=Depends(get_current_admin)):
    return _call(svc.list_runs, suite)


@router.post("/{suite}/runs", status_code=status.HTTP_202_ACCEPTED)
async def start_suite_run(suite: str, payload: SuiteRunRequest, current_user=Depends(get_current_admin)):
    if not can_run(current_user):
        raise HTTPException(status_code=403, detail="Only administrators can start benchmark runs.")
    _call(svc._check_suite, suite)
    reason = svc.busy_reason()
    if reason:
        raise HTTPException(status_code=409, detail=reason)
    req = {k: v for k, v in payload.model_dump().items() if v is not None}
    try:
        loaded = await asyncio.to_thread(_call, runs.load_corpus_cached, True)
        return _call(svc.start, suite, req, current_user.id, loaded=loaded)
    except HTTPException:
        raise
    except Exception:
        error_id = secrets.token_hex(4)
        logger.exception(f"Benchmark suite start failed (error id {error_id}, suite {suite!r})")
        raise HTTPException(status_code=500, detail=f"The benchmark could not be started because of a server error "
                                                    f"(error id {error_id}). The server log has the details.")


@router.post("/{suite}/runs/{run_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_suite_run(suite: str, run_id: str, current_user=Depends(get_current_admin)):
    if not can_run(current_user):
        raise HTTPException(status_code=403, detail="Only administrators can cancel benchmark runs.")
    return _call(svc.cancel, suite, run_id)


@router.get("/{suite}/runs/{run_id}")
async def get_suite_run(suite: str, run_id: str, current_user=Depends(get_current_admin)):
    run = _call(svc.get_run, suite, run_id)
    if run.get("state") == "completed":
        run["wins"] = svc.wins(suite, run)
    return run


@router.post("/answer_quality/runs/{run_id}/human-grades")
async def upload_human_grades(run_id: str, file: UploadFile = File(...), current_user=Depends(get_current_admin)):
    if not can_run(current_user):
        raise HTTPException(status_code=403, detail="Only administrators can add human grades.")
    content = await file.read(2_000_001)
    return _call(svc.save_human_grades, run_id, content)


@router.get("/{suite}/runs/{run_id}/files/{filename}")
async def download_suite_file(suite: str, run_id: str, filename: str, current_user=Depends(get_current_admin)):
    if filename == "report.md":
        text = _call(svc.build_report, suite, run_id)
        return PlainTextResponse(text, media_type="text/markdown",
                                 headers={"Content-Disposition": f'attachment; filename="{suite}-{run_id}-report.md"'})
    path = _call(svc.download_path, suite, run_id, filename)
    return FileResponse(path, media_type=svc.DOWNLOADS[filename], filename=f"{suite}-{run_id}-{filename}")
