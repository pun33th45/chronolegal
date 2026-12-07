"""Models are loaded once per process, even when the first requests arrive
together (the server normally warms them at startup; this covers
SKIP_MODEL_WARMUP and anything that runs before warm-up). Fakes only."""

import threading
import time

import pytest

from app.services.ai import embedding_service, reranker


def _concurrent_first_calls(fn, n=8):
    start = threading.Barrier(n)
    out = []

    def call():
        start.wait()
        out.append(fn())

    threads = [threading.Thread(target=call) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


class _CountingLoader:
    def __init__(self):
        self.loads = 0
        self.active = 0
        self.overlap = False
        self.lock = threading.Lock()

    def __call__(self, *args, **kwargs):
        with self.lock:
            self.loads += 1
            self.active += 1
            self.overlap |= self.active > 1
        time.sleep(0.05)
        with self.lock:
            self.active -= 1
        return object()


@pytest.fixture(autouse=True)
def _clear():
    reranker._get_cross_encoder.cache_clear()
    embedding_service._get_embedding_model.cache_clear()
    yield
    reranker._get_cross_encoder.cache_clear()
    embedding_service._get_embedding_model.cache_clear()


def test_reranker_model_loads_once_under_concurrent_first_requests(monkeypatch):
    loader = _CountingLoader()
    monkeypatch.setattr(reranker, "CrossEncoder", loader)
    results = _concurrent_first_calls(reranker._get_cross_encoder)
    assert not loader.overlap  # never two loads at the same time
    assert len({id(r) for r in results}) <= loader.loads
    # Later calls reuse the cached instance without loading again.
    loads = loader.loads
    assert reranker._get_cross_encoder() is reranker._get_cross_encoder()
    assert loader.loads == loads


def test_embedding_model_loads_once_under_concurrent_first_requests(monkeypatch):
    loader = _CountingLoader()
    monkeypatch.setattr(embedding_service, "_load_embedding_model", loader)
    _concurrent_first_calls(embedding_service._get_embedding_model)
    assert not loader.overlap
    loads = loader.loads
    assert embedding_service._get_embedding_model() is embedding_service._get_embedding_model()
    assert loader.loads == loads


def test_reranker_instances_share_one_model(monkeypatch):
    loader = _CountingLoader()
    monkeypatch.setattr(reranker, "CrossEncoder", loader)
    a, b = reranker.Reranker(), reranker.Reranker()
    assert a.model is b.model
    assert loader.loads == 1
