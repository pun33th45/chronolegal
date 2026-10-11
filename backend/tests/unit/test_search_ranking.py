"""Search results: ordered by the score the UI shows (relevance_score), and
the LLM rewrite never holds a search up for long. Fakes only — no models,
database or network."""

import asyncio
import time

import pytest

import app.services.ai.search_service as ss
from app.core.config import settings
from app.services.ai.search_service import SearchService


def _raw(ids, dists):
    return {
        "ids": [ids],
        "documents": [[f"passage {i}" for i in ids]],
        "metadatas": [[{"case_id": "case_1", "case_name": "D.K. Basu", "chunk_index": n} for n, _ in enumerate(ids)]],
        "distances": [dists],
    }


class FakeEmbedder:
    def __init__(self, delay=0.0, events=None):
        self.calls, self.delay, self.events = [], delay, events if events is not None else []

    async def similarity_search(self, query, n_results=20, where=None):
        self.events.append(("retrieve start", query))
        self.calls.append(query)
        await asyncio.sleep(self.delay)
        # Vector order: a (closest), b, c, d
        return _raw(["a", "b", "c", "d"], [0.10, 0.20, 0.30, 0.40])


class FakeReranker:
    """Scores the reverse of the vector order, so the two orders disagree."""

    async def rerank(self, query, documents, top_k=None):
        scores = {"passage a": 0.05, "passage b": 0.30, "passage c": 0.62, "passage d": 0.97}
        ranked = sorted(((i, scores[d]) for i, d in enumerate(documents)), key=lambda x: x[1], reverse=True)
        return ranked[:top_k] if top_k else ranked


def _service(embedder):
    svc = SearchService()
    svc._embedder, svc._reranker = embedder, FakeReranker()
    return svc


@pytest.mark.asyncio
async def test_results_are_ordered_by_the_displayed_relevance_score(monkeypatch):
    async def same(q, case_name=None):
        return q

    monkeypatch.setattr(ss, "rewrite_query", same)
    res = await _service(FakeEmbedder()).search("arrest memo", top_k=4)

    shown = [r.relevance_score for r in res.results]
    assert shown == sorted(shown, reverse=True) == [0.97, 0.62, 0.30, 0.05]
    assert [r.rank for r in res.results] == [1, 2, 3, 4]
    # The vector score runs the other way — it is not what orders results.
    assert [r.similarity_score for r in res.results] == [0.6, 0.7, 0.8, 0.9]


@pytest.mark.asyncio
async def test_rewrite_timeout_falls_back_to_the_original_query(monkeypatch):
    async def slow_rewrite(q, case_name=None):
        await asyncio.sleep(5)
        return q + " expanded"

    monkeypatch.setattr(ss, "rewrite_query", slow_rewrite)
    monkeypatch.setattr(settings, "QUERY_REWRITE_TIMEOUT_SECONDS", 0.05)
    emb = FakeEmbedder()
    t = time.perf_counter()
    res = await _service(emb).search("arrest memo", top_k=4)

    assert time.perf_counter() - t < 1.0
    assert res.rewritten_query == "arrest memo"
    assert emb.calls == ["arrest memo"]  # original query only
    assert len(res.results) == 4


@pytest.mark.asyncio
async def test_rewrite_that_fails_also_falls_back(monkeypatch):
    async def broken(q, case_name=None):
        raise RuntimeError("LLM down")

    monkeypatch.setattr(ss, "rewrite_query", broken)
    emb = FakeEmbedder()
    res = await _service(emb).search("arrest memo", top_k=2)
    assert res.rewritten_query == "arrest memo" and emb.calls == ["arrest memo"]


@pytest.mark.asyncio
async def test_original_retrieval_runs_while_the_rewrite_is_in_flight(monkeypatch):
    events = []

    async def rewrite(q, case_name=None):
        events.append(("rewrite start", q))
        await asyncio.sleep(0.05)
        events.append(("rewrite done", q))
        return q + " expanded"

    monkeypatch.setattr(ss, "rewrite_query", rewrite)
    emb = FakeEmbedder(events=events)
    res = await _service(emb).search("arrest memo", top_k=4)

    assert events.index(("retrieve start", "arrest memo")) < events.index(("rewrite done", "arrest memo"))
    assert emb.calls == ["arrest memo", "arrest memo expanded"]
    assert res.rewritten_query == "arrest memo expanded"


@pytest.mark.asyncio
async def test_rewrite_timeouts_are_counted_and_logged_with_the_rate(monkeypatch):
    async def slow_rewrite(q, case_name=None):
        await asyncio.sleep(5)
        return q

    async def fast_rewrite(q, case_name=None):
        return q

    monkeypatch.setattr(settings, "QUERY_REWRITE_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(ss, "REWRITE_STATS", {"searches": 0, "timeouts": 0, "errors": 0})
    warnings = []
    monkeypatch.setattr(ss.logger, "warning", lambda msg: warnings.append(msg))

    monkeypatch.setattr(ss, "rewrite_query", fast_rewrite)
    await _service(FakeEmbedder()).search("arrest memo", top_k=2)
    monkeypatch.setattr(ss, "rewrite_query", slow_rewrite)
    await _service(FakeEmbedder()).search("arrest memo", top_k=2)

    assert ss.REWRITE_STATS == {"searches": 2, "timeouts": 1, "errors": 0}
    assert len(warnings) == 1 and "1 timeouts (50.0%), 0 errors in 2 searches" in warnings[0]
