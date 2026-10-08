"""Upload remaining-time estimate: behaviour of the calibrated stage model.
Pure in-memory — no database, no models, no network."""

from unittest.mock import patch

import pytest

from app.services.ai import document_processor as dp
from app.services.ai.upload_estimator import UploadEstimator, UploadRun

BATCH = 32


class Clock:
    """Controllable stand-in for time.perf_counter."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    c = Clock()
    with patch("app.services.ai.upload_estimator.time.perf_counter", c):
        yield c


def _run_at(clock, stage, chunks=None, file_bytes=100_000, kind="txt"):
    run = UploadRun(kind=kind, file_bytes=file_bytes)
    run.enter("extracting")
    run.text_chars = file_bytes
    if stage != "extracting":
        run.chunks = chunks
        run.enter(stage)
    return run


def test_more_chunks_means_more_time(clock):
    est = UploadEstimator()
    small = est.remaining(_run_at(clock, "extracting_entities", chunks=50), BATCH)[0]
    large = est.remaining(_run_at(clock, "extracting_entities", chunks=1150), BATCH)[0]
    assert large > small * 5  # embedding dominates and scales with chunks


def test_initial_estimate_scales_with_file_size_and_is_low_confidence():
    est = UploadEstimator()
    s_small, conf = est.initial_estimate(5_000, "txt")
    s_large, _ = est.initial_estimate(500_000, "pdf")
    assert conf == "low"
    assert s_large > s_small


def test_live_embedding_throughput_drives_the_estimate(clock):
    est = UploadEstimator()
    run = _run_at(clock, "embedding", chunks=1000)
    clock.now += 8           # slow warm-up batch
    run.set_embedded(32)
    clock.now += 46.8        # then 468 chunks in 46.8 s -> 10 chunks/s on THIS machine
    run.set_embedded(500)
    remaining, conf = est.remaining(run, BATCH)
    indexing = est.models["indexing"].predict(1000)
    assert remaining == pytest.approx(50 + indexing, abs=1)  # warm-up excluded
    assert conf in ("medium", "high")


def test_first_batch_warmup_does_not_inflate_the_estimate(clock):
    est = UploadEstimator()
    run = _run_at(clock, "embedding", chunks=300)
    before = est.remaining(run, BATCH)[0]
    clock.now += 8           # warm-up batch, ~1.6x a normal batch
    run.set_embedded(32)
    after = est.remaining(run, BATCH)[0]
    assert after <= before   # finishing work must not make the estimate jump up


def test_estimate_never_negative_when_a_stage_overruns(clock):
    est = UploadEstimator()
    run = _run_at(clock, "indexing", chunks=10)
    clock.now += 10_000      # far past any prediction
    remaining, _ = est.remaining(run, BATCH)
    assert remaining == 0     # the UI then shows "Almost done…", never negative


def test_completed_stages_no_longer_count(clock):
    est = UploadEstimator()
    before = est.remaining(_run_at(clock, "extracting_entities", chunks=300), BATCH)[0]
    after = est.remaining(_run_at(clock, "indexing", chunks=300), BATCH)[0]
    assert after < before


def test_confidence_rises_as_the_real_size_becomes_known(clock):
    est = UploadEstimator()
    assert est.remaining(_run_at(clock, "extracting"), BATCH)[1] == "low"  # chunks unknown
    assert est.remaining(_run_at(clock, "extracting_entities", chunks=200), BATCH)[1] == "medium"


def test_recorded_runs_recalibrate_predictions(clock):
    est = UploadEstimator()
    base = est.models["embedding"].predict(400)
    for _ in range(25):       # a machine 4x faster than the bootstrap one
        r = _run_at(clock, "extracting_entities", chunks=400)
        r.durations = {"embedding": base / 4, "indexing": 3.0, "extracting_entities": 1.0}
        est.record(r)
    assert est.models["embedding"].predict(400) == pytest.approx(base / 4, rel=0.05)
    assert est.calibrated


async def test_status_has_no_estimate_once_finished():
    dp._upload_status["t-done"] = {"status": "done", "user_id": "u1", "filename": "x.txt"}
    dp._upload_runs.pop("t-done", None)
    s = await dp.DocumentProcessor().get_task_status("t-done", "u1")
    assert "estimated_seconds_remaining" not in s
    dp._upload_status.pop("t-done")


async def test_in_flight_status_carries_estimate_and_ownership_is_kept(clock):
    dp._upload_runs["t-live"] = _run_at(clock, "embedding", chunks=100)
    dp._upload_runs["t-live"].set_embedded(32)
    dp._upload_status["t-live"] = {"status": "embedding", "user_id": "u1", "filename": "x.txt", "chunks": 100}
    try:
        s = await dp.DocumentProcessor().get_task_status("t-live", "u1")
        assert s["embedded_chunks"] == 32 and s["estimated_seconds_remaining"] >= 0
        assert s["estimate_confidence"] in ("low", "medium", "high")
        assert await dp.DocumentProcessor().get_task_status("t-live", "someone-else") is None
    finally:
        dp._upload_runs.pop("t-live", None)
        dp._upload_status.pop("t-live", None)


def test_estimate_does_not_climb_between_batches(clock):
    est = UploadEstimator()
    run = _run_at(clock, "embedding", chunks=1000)
    clock.now += 8
    run.set_embedded(32)
    for n in (64, 96, 128):  # steady 3.2 s per 32-chunk batch
        clock.now += 3.2
        run.set_embedded(n)
    readings = []
    for _ in range(3):        # polls while the next batch is still running
        readings.append(est.remaining(run, BATCH)[0])
        clock.now += 1.0
    assert readings == sorted(readings, reverse=True)
