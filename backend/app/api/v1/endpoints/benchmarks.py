"""Retrieval benchmarks (BM25, dense-only and the hybrid pipeline) — see
app/services/benchmark_runs.py. Viewing needs a signed-in user; starting a
run also needs an admin when BENCHMARK_RUNS_ADMIN_ONLY is set.

Reading the whole corpus from the vector store takes ~1 s, so it runs in a
worker thread and never stalls other requests (research, chat) on the
event loop."""

import asyncio
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.api.v1.endpoints.auth import get_current_admin
from app.core.config import settings
from app.services import benchmark_runs as svc

router = APIRouter()


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except svc.BenchmarkError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


async def _corpus(force: bool = False):
    """(corpus, collection), loaded off the event loop."""
    return await asyncio.to_thread(_call, svc.load_corpus_cached, force)


def can_run(user) -> bool:
    return bool(getattr(user, "is_admin", False)) or not settings.BENCHMARK_RUNS_ADMIN_ONLY


class RunRequest(BaseModel):
    # With a preset ("quick" / "extended"), the server fixes dataset, questions,
    # systems, trials and rewrite; the other fields are ignored.
    preset: str | None = Field(default=None, max_length=20)
    dataset_id: str = Field(default="", max_length=100)
    experiment: str = "end_to_end"
    systems: list[str] = Field(default_factory=lambda: ["bm25", "hybrid"], max_length=3)
    rewrite: str = "off"
    replay_run_id: str | None = Field(default=None, max_length=200)
    # Retrievals per question per system; latency statistics cover all of them.
    trials: int = Field(default=svc.DEFAULT_TRIALS, ge=1, le=svc.MAX_TRIALS)


@router.get("/config")
async def benchmark_config(current_user=Depends(get_current_admin)):
    """What the runner supports, and whether this user may start runs."""
    from benchmarks.retrieval.systems import EXPERIMENTS

    return {
        "can_run": can_run(current_user),
        "experiments": [{"id": k, "description": v} for k, v in EXPERIMENTS.items()],
        "systems": ["bm25", "dense", "hybrid"],
        "presets": svc.presets_info(),
        "rewrite_options": list(svc.REWRITE_MODES),
        "cutoffs": [5, 10],
        "mrr_cutoff": 10,
        "active_run_id": svc.active_run_id(),
        # Cancelling is real (the run's task is cancelled), for whoever may start runs.
        "can_cancel": can_run(current_user),
        "states": ["queued", "running", "finalizing", "completed", "failed", "cancelled", "interrupted"],
    }


@router.get("/corpus")
async def benchmark_corpus(current_user=Depends(get_current_admin)):
    corpus, _ = await _corpus()
    return svc.corpus_summary(corpus)


@router.get("/datasets")
async def list_datasets(current_user=Depends(get_current_admin)):
    corpus, _ = await _corpus()
    return svc.list_datasets(corpus)


@router.get("/runs")
async def list_runs(current_user=Depends(get_current_admin)):
    # File reads, polled every 1.5 s during a run: kept off the event loop so
    # they never delay the run being measured.
    return await asyncio.to_thread(svc.list_runs)


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
async def start_run(payload: RunRequest, current_user=Depends(get_current_admin)):
    if not can_run(current_user):
        raise HTTPException(status_code=403, detail="Only administrators can start benchmark runs.")
    if svc.active_run_id():  # cheap check before reloading the corpus
        raise HTTPException(status_code=409, detail="A benchmark is already running. Wait for it to finish.")
    if not payload.preset and not payload.dataset_id:
        raise HTTPException(status_code=422, detail="Choose a preset or a dataset.")
    try:
        loaded = await _corpus(force=True)
        return _call(svc.start_run, payload.model_dump(), current_user.id, loaded=loaded)
    except HTTPException:
        raise  # validation, conflict and access errors carry their own reason
    except Exception:
        # Anything else is a server fault: log the traceback under an id the
        # user can quote, and return that id rather than internal details.
        error_id = secrets.token_hex(4)
        logger.exception(f"Benchmark start failed (error id {error_id}, dataset {payload.dataset_id!r})")
        raise HTTPException(
            status_code=500,
            detail=f"The benchmark could not be started because of a server error (error id {error_id}). "
                   "The run did not start; the server log has the details.",
        )


@router.post("/runs/{run_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
async def cancel_run(run_id: str, current_user=Depends(get_current_admin)):
    if not can_run(current_user):
        raise HTTPException(status_code=403, detail="Only administrators can cancel benchmark runs.")
    return _call(svc.cancel_run, run_id)


@router.get("/runs/{run_id}")
async def get_run(run_id: str, current_user=Depends(get_current_admin)):
    return await asyncio.to_thread(_call, svc.get_run, run_id)


@router.get("/runs/{run_id}/questions")
async def run_questions(run_id: str, current_user=Depends(get_current_admin)):
    corpus, _ = await _corpus()
    return await asyncio.to_thread(_call, svc.run_questions, run_id, corpus)


@router.get("/runs/{run_id}/files/{filename}")
async def download(run_id: str, filename: str, current_user=Depends(get_current_admin)):
    if filename == "report.md":
        text = _call(svc.build_report, run_id)
        return PlainTextResponse(text, media_type="text/markdown",
                                 headers={"Content-Disposition": f'attachment; filename="benchmark-{run_id}-report.md"'})
    path = _call(svc.download_path, run_id, filename)
    return FileResponse(path, media_type=svc.DOWNLOADS[filename], filename=f"benchmark-{run_id}-{filename}")
