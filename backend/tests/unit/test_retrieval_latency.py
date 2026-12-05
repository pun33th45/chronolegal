"""Retrieval-latency work: query-vector cache keys, lexical index freshness,
concurrent candidate generation, case scope, and the benchmark's trials and
warm-up. Fakes only — no models, vector store or database."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.config import settings
from app.services.ai import embedding_service, lexical_index
from app.services.ai.embedding_service import EmbeddingService, query_embedding_cache_key
from app.services.ai.rag_pipeline import RAGPipeline
from benchmarks.retrieval.runner import aggregate, latency_breakdown, run_benchmark
from benchmarks.retrieval.systems import Retrieval, warm_up

DOCS = {
    ("A", 0): "the police must record the reasons for arrest in writing",
    ("A", 1): "notice of appearance under section 41a must be served",
    ("B", 0): "the letter was treated as a writ petition about arrest",
    ("B", 1): "compensation for custodial death is a public law remedy",
}


class Store:
    """A Chroma-like collection whose contents can change (an upload)."""

    name, id = "legal_documents", "c1"

    def __init__(self, docs):
        self.docs = dict(docs)
        self.builds = 0

    def count(self):
        return len(self.docs)

    def get(self, include, limit, offset):
        if offset == 0:
            self.builds += 1
        keys = list(self.docs)[offset:offset + limit]
        return {"ids": [f"{c}__chunk_{i}" for c, i in keys], "documents": [self.docs[k] for k in keys],
                "metadatas": [{"case_id": c, "chunk_index": i} for c, i in keys]}


@pytest.fixture(autouse=True)
def _fresh_index():
    lexical_index.invalidate()
    yield
    lexical_index.invalidate()


# ─── Query-vector cache ─────────────────────────────────────────────────────

def test_query_vector_cache_key_names_the_model_and_nothing_user_specific(monkeypatch):
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "legalbert")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "./.model_cache/legalbert")
    a = query_embedding_cache_key("what is arrest?")
    assert a == query_embedding_cache_key("what is arrest?")  # deterministic
    assert a != query_embedding_cache_key("what is arrest")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "another-model")
    assert query_embedding_cache_key("what is arrest?") != a  # a model change never reuses old vectors
    assert a.startswith("embed:") and "arrest" not in a  # hashed text, no scope or user in it


class _Model:
    def __init__(self):
        self.calls = 0

    def embed_query(self, text):
        self.calls += 1
        return [float(len(text)), 1.0]


async def test_query_vector_cache_on_reuses_and_off_always_computes(monkeypatch):
    store: dict = {}
    monkeypatch.setattr(embedding_service.cache, "get", AsyncMock(side_effect=lambda k: store.get(k)))
    monkeypatch.setattr(embedding_service.cache, "set", AsyncMock(side_effect=lambda k, v, ttl=None: store.__setitem__(k, v)))
    svc = EmbeddingService()
    svc._model = model = _Model()
    assert await svc.embed_text("q") == await svc.embed_text("q")
    assert model.calls == 1  # second call served from the cache

    bench = EmbeddingService()
    bench._model = model2 = _Model()
    bench.query_cache = False  # the benchmark: every timed query pays for its vector
    bench.stage_timings = {}
    await bench.embed_text("q")
    await bench.embed_text("q")
    assert model2.calls == 2
    assert bench.stage_timings["embed_ms"] >= 0


# ─── Lexical index: reuse and freshness ─────────────────────────────────────

def test_lexical_index_is_reused_while_the_store_is_unchanged():
    store = Store(DOCS)
    for _ in range(5):
        lexical_index._get_index(store)
    assert store.builds == 1


def test_a_new_upload_is_never_missing_from_the_lexical_pool():
    """Vectors written after the index was built (e.g. landing after the upload's
    database commit, or written by another process) change the store's count, so
    the next query rebuilds — no waiting for invalidate() or the TTL."""
    store = Store(DOCS)
    first = lexical_index._get_index(store)
    store.docs[("C", 0)] = "arrest without warrant of a newly uploaded judgment"
    idx = lexical_index._get_index(store)
    assert store.builds == 2 and idx is not first
    top = idx.top("newly uploaded judgment", 1)
    assert idx.ids[top[0]] == "C__chunk_0"
    del store.docs[("C", 0)]  # deleted again: rebuilt without it
    assert "C__chunk_0" not in lexical_index._get_index(store).ids


def test_warm_builds_the_index_once():
    store = Store(DOCS)
    assert lexical_index.warm(store) >= 0
    lexical_index.warm(store)
    assert store.builds == 1


# ─── Candidate generation: concurrency, order, case scope ───────────────────

def _pipeline(store, dense_hits, delay=0.0):
    rag = RAGPipeline()
    rag._embedder = MagicMock()
    rag._embedder.collection = store

    async def similarity_search(query, n_results, where=None):
        await asyncio.sleep(delay)
        hits = [k for k in dense_hits if not where or k[0] == where["case_id"]["$eq"]][:n_results]
        return {"ids": [[f"{c}__chunk_{i}" for c, i in hits]], "documents": [[store.docs[k] for k in hits]],
                "metadatas": [[{"case_id": c, "chunk_index": i} for c, i in hits]], "distances": [[0.1] * len(hits)]}

    rag._embedder.similarity_search = AsyncMock(side_effect=similarity_search)
    return rag


async def test_dense_first_then_new_lexical_passages_deduplicated(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 3)
    rag = _pipeline(Store(DOCS), [("A", 1), ("A", 0)], delay=0.05)
    rag.stage_timings = {}
    docs, metas = await rag._retrieve_candidates("arrest reasons in writing", "arrest reasons in writing", None)
    keys = [(m["case_id"], m["chunk_index"]) for m in metas]
    assert keys[:2] == [("A", 1), ("A", 0)]  # dense order kept, first
    assert len(keys) == len(set(keys))  # no duplicates
    assert ("B", 0) in keys[2:]  # a lexical-only passage is appended after them
    assert "lexical_ms" in rag.stage_timings


async def test_lexical_lookup_runs_while_the_dense_search_is_in_flight(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 2)
    store = Store(DOCS)
    rag = _pipeline(store, [("A", 0)], delay=0.2)
    lexical_index.warm(store)
    seen_during_dense = []
    original = rag._embedder.similarity_search.side_effect

    async def watching(query, n_results, where=None):
        out = await original(query, n_results, where)
        seen_during_dense.append(rag.stage_timings.get("lexical_ms"))  # set when the lexical task finished
        return out

    rag._embedder.similarity_search.side_effect = watching
    rag.stage_timings = {}
    await rag._retrieve_candidates("custodial death compensation", "custodial death compensation", None)
    # A monetary question ("compensation") also searches its expansion query
    # (monetary.py): every dense search saw the lexical lookup already done.
    assert seen_during_dense and seen_during_dense[0] is not None
    assert seen_during_dense == [pytest.approx(seen_during_dense[0])] * len(seen_during_dense)


async def test_case_scope_holds_for_dense_and_lexical_candidates(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 10)
    rag = _pipeline(Store(DOCS), [("A", 0), ("B", 0), ("B", 1)])
    _, metas = await rag._retrieve_candidates("arrest", "arrest", {"case_id": "B"})
    assert metas and {m["case_id"] for m in metas} == {"B"}
    # the scoped pool size (whole judgment) is unaffected by the smaller unscoped pool
    assert rag._embedder.similarity_search.call_args.kwargs["n_results"] == settings.TOP_K_RETRIEVAL_SCOPED


async def test_unscoped_pool_uses_the_configured_sizes(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 1)
    rag = _pipeline(Store(DOCS), [("A", 0), ("A", 1), ("B", 0), ("B", 1)])
    _, metas = await rag._retrieve_candidates("compensation custodial death", "compensation custodial death", None)
    assert rag._embedder.similarity_search.call_args.kwargs["n_results"] == settings.TOP_K_RETRIEVAL
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 0)  # 0 = dense pool only, no lexical lookup
    rag2 = _pipeline(Store(DOCS), [("A", 0)])
    _, metas2 = await rag2._retrieve_candidates("compensation custodial death", "compensation custodial death", None)
    assert [(m["case_id"], m["chunk_index"]) for m in metas2] == [("A", 0)]


async def test_a_failed_dense_search_cancels_the_lexical_lookup(monkeypatch):
    monkeypatch.setattr(settings, "HYBRID_SEARCH", True)
    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 2)
    rag = _pipeline(Store(DOCS), [])
    rag._embedder.similarity_search = AsyncMock(side_effect=RuntimeError("vector store down"))
    with pytest.raises(RuntimeError):
        await rag._retrieve_candidates("arrest", "arrest", None)
    await asyncio.sleep(0)
    assert not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]


# ─── Benchmark: trials, latency statistics, warm-up ─────────────────────────

class _Timed:
    def __init__(self, name, latencies):
        self.name, self.latencies, self.calls = name, list(latencies), []

    async def retrieve(self, q, depth):
        self.calls.append(q.id)
        return Retrieval(["c1__chunk_1"], self.latencies.pop(0), {"embed_ms": 1.0, "rerank_ms": 2.0})


def _dataset():
    q = SimpleNamespace(id="q1", question="?", case_id=None, relevant_passage_ids=("c1__chunk_1",))
    return SimpleNamespace(questions=[q])


async def test_trials_keep_every_latency_and_alternate_system_order():
    a, b = _Timed("bm25", [5.0, 7.0, 6.0]), _Timed("hybrid", [100.0, 300.0, 200.0])
    order = []
    for s in (a, b):
        orig = s.retrieve

        async def spy(q, depth, _s=s, _orig=orig):
            order.append(_s.name)
            return await _orig(q, depth)
        s.retrieve = spy
    results = await run_benchmark(_dataset(), [a, b], trials=3)
    assert order == ["bm25", "hybrid", "hybrid", "bm25", "bm25", "hybrid"]
    by = {r.system: r for r in results}
    assert by["hybrid"].details["latency_samples_ms"] == [100.0, 300.0, 200.0]
    assert by["hybrid"].latency_ms == 200.0 and by["hybrid"].details["ranking_varied_across_trials"] is False
    row = {r["system"]: r for r in aggregate(results)}["hybrid"]
    assert row["latency_ms_median"] == 200.0 and row["latency_ms_max"] == 300.0 and row["latency_ms_mean"] == 200.0
    stages = latency_breakdown(results)["hybrid"]
    assert stages["rerank"]["n"] == 3 and stages["total"]["median"] == 200.0


async def test_trials_must_be_positive():
    with pytest.raises(ValueError):
        await run_benchmark(_dataset(), [_Timed("bm25", [1.0])], trials=0)


async def test_warm_up_runs_untimed_queries_that_are_not_benchmark_questions():
    a, b = _Timed("bm25", [1.0] * 10), _Timed("hybrid", [1.0] * 10)
    out = await warm_up(SimpleNamespace(), [a, b], _dataset())
    assert out["warmup_queries"] == 3
    assert a.calls == b.calls and all(c.startswith("warmup-") for c in a.calls)
    results = await run_benchmark(_dataset(), [a, b])
    assert [r.question_id for r in results] == ["q1", "q1"]  # only dataset questions are measured


async def test_warm_up_works_with_replayed_and_llm_rewrites_without_calling_the_llm():
    """Warm-up questions are not in the dataset: replay has no rewrite for
    them (this crashed replay runs) and they must not spend LLM calls."""
    from benchmarks.retrieval.systems import _WarmupQuestion, make_rewriter

    replay, _ = make_rewriter("replay", replay={"q1": "rewritten q1"})
    assert await replay(_WarmupQuestion("warmup-0", "warm text")) == "warm text"
    assert await replay(SimpleNamespace(id="q1", question="q1?")) == "rewritten q1"
    with pytest.raises(KeyError):  # a real question without a saved rewrite still fails loudly
        await replay(SimpleNamespace(id="q2", question="q2?"))
    llm = AsyncMock(return_value="llm rewrite")
    rewrite, _ = make_rewriter("llm", rewrite_query=llm)
    assert await rewrite(_WarmupQuestion("warmup-1", "warm text")) == "warm text"
    llm.assert_not_called()
    assert await rewrite(SimpleNamespace(id="q1", question="q1?")) == "llm rewrite"
