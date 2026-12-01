"""Retrieval benchmark: metrics, dataset validation, the two systems, the
runner and its outputs. Fakes only — no models, vector store, database or
network."""

import csv
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from benchmarks.retrieval.dataset import DatasetError, check_against_corpus, parse_dataset
from benchmarks.retrieval.metrics import first_relevant_rank, mean, recall_at_k, reciprocal_rank_at_k
from benchmarks.retrieval.runner import aggregate, build_config, run_benchmark, write_outputs
from benchmarks.retrieval.systems import (
    BM25System,
    Corpus,
    HybridSystem,
    ReadOnlyCollection,
    Retrieval,
    load_corpus,
    passage_id,
)

# ─── Metrics ────────────────────────────────────────────────────────────────


def test_recall_at_k():
    ranked = ["a", "b", "c", "d", "e", "f"]
    assert recall_at_k(ranked, {"b", "z"}, 5) == 0.5
    assert recall_at_k(ranked, {"f"}, 5) == 0.0      # just outside the cutoff
    assert recall_at_k(ranked, {"f"}, 10) == 1.0
    assert recall_at_k([], {"a"}, 5) == 0.0
    assert recall_at_k(["a", "a", "a", "b"], {"a", "b"}, 2) == 1.0  # duplicates count once


def test_reciprocal_rank_and_first_relevant_rank():
    ranked = ["x", "y", "rel", "rel2"]
    assert first_relevant_rank(ranked, {"rel", "rel2"}) == 3
    assert reciprocal_rank_at_k(ranked, {"rel", "rel2"}, 10) == pytest.approx(1 / 3)
    assert reciprocal_rank_at_k(ranked, {"rel"}, 2) == 0.0     # first hit beyond k
    assert reciprocal_rank_at_k(["rel"], {"rel"}, 10) == 1.0
    assert first_relevant_rank(ranked, {"none"}) is None


@pytest.mark.parametrize("fn", [recall_at_k, reciprocal_rank_at_k])
def test_metrics_reject_bad_input(fn):
    with pytest.raises(ValueError):
        fn(["a"], set(), 5)          # no relevant labels
    with pytest.raises(ValueError):
        fn(["a"], {"a"}, 0)


def test_mean():
    assert mean([1.0, 0.0, 0.5]) == 0.5
    with pytest.raises(ValueError):
        mean([])


# ─── Dataset ────────────────────────────────────────────────────────────────

GOOD = {
    "name": "t", "version": "1",
    "questions": [
        {"id": "q1", "question": "arrest safeguards?", "relevant_passage_ids": ["c1__chunk_2", "c1__chunk_3"]},
        {"id": "q2", "question": "checklist?", "relevant_passage_ids": ["c2__chunk_0"], "case_id": "c2"},
    ],
}


def _raw(d):
    return json.dumps(d).encode()


def test_parse_valid_dataset_and_hash_is_stable():
    ds = parse_dataset(_raw(GOOD))
    assert [q.id for q in ds.questions] == ["q1", "q2"] and ds.questions[1].case_id == "c2"
    assert ds.sha256 == parse_dataset(_raw(GOOD)).sha256


@pytest.mark.parametrize("mutate, message", [
    (lambda d: d["questions"][1].update(id="q1"), "duplicate id"),
    (lambda d: d["questions"][0].update(relevant_passage_ids=[]), "non-empty list"),
    (lambda d: d["questions"][0].update(question=""), "missing question"),
    (lambda d: d["questions"][0].update(relevant_passage_ids=["chunk 2"]), "not passage IDs"),
    (lambda d: d["questions"][0].update(relevant_passage_ids=["c1__chunk_2", "c1__chunk_2"]), "duplicate relevant"),
    (lambda d: d["questions"][1].update(relevant_passage_ids=["c1__chunk_0"]), "outside its case_id"),
    (lambda d: d.update(questions=[]), "no questions"),
])
def test_invalid_datasets_are_rejected(mutate, message):
    d = json.loads(json.dumps(GOOD))
    mutate(d)
    with pytest.raises(DatasetError, match=message):
        parse_dataset(_raw(d))


def test_example_template_is_rejected_as_is():
    from pathlib import Path

    from benchmarks.retrieval.dataset import load_dataset

    with pytest.raises(DatasetError, match="not passage IDs"):
        load_dataset(Path(__file__).resolve().parents[2] / "benchmarks" / "retrieval" / "dataset.example.json")


def test_labels_must_exist_in_the_corpus():
    ds = parse_dataset(_raw(GOOD))
    check_against_corpus(ds, {"c1__chunk_2", "c1__chunk_3", "c2__chunk_0"})  # ok
    with pytest.raises(DatasetError, match="not in the corpus"):
        check_against_corpus(ds, {"c1__chunk_2", "c2__chunk_0"})


# ─── Corpus & read-only access ──────────────────────────────────────────────

class FakeCollection:
    name = "legal_documents"

    def __init__(self, records):
        self.records = records  # [(id, doc, meta)]
        self.writes = 0

    def get(self, include=None, limit=None, offset=0, where=None):
        page = self.records[offset:offset + (limit or len(self.records))]
        return {"ids": [r[0] for r in page], "documents": [r[1] for r in page], "metadatas": [r[2] for r in page]}

    def count(self):
        return len(self.records)

    def upsert(self, **kw):
        self.writes += 1

    delete = update = add = upsert


def _records():
    rows = []
    for cid, n in (("c2", 2), ("c1", 4)):
        for i in range(n):
            rows.append((f"{cid}__chunk_{i}", f"{cid} passage {i} text", {"case_id": cid, "chunk_index": i, "case_name": f"Case {cid}"}))
    return rows


def test_read_only_collection_blocks_every_write():
    raw = FakeCollection(_records())
    ro = ReadOnlyCollection(raw)
    assert ro.count() == 6 and len(ro.get()["ids"]) == 6
    for method in ("upsert", "add", "update", "delete", "modify"):
        with pytest.raises(PermissionError):
            getattr(ro, method)
    with pytest.raises(PermissionError):
        ro.something = 1
    assert raw.writes == 0


def test_load_corpus_pages_and_orders_by_case_then_chunk():
    corpus = load_corpus(ReadOnlyCollection(FakeCollection(_records())), page=4)
    assert corpus.ids == ["c1__chunk_0", "c1__chunk_1", "c1__chunk_2", "c1__chunk_3", "c2__chunk_0", "c2__chunk_1"]
    assert corpus.scope("c2")[0] == ["c2__chunk_0", "c2__chunk_1"]
    assert corpus.case_name("c1") == "Case c1" and corpus.case_name(None) is None
    assert passage_id({"case_id": "c1", "chunk_index": 3}) == "c1__chunk_3"


# ─── BM25-only system ───────────────────────────────────────────────────────

async def test_bm25_system_ranks_exactly_like_the_pipelines_bm25_over_the_whole_scope():
    """The baseline keeps one prebuilt index per scope, but its rankings must be
    exactly RAGPipeline._bm25_rank's over the same passages (same tokens, scores
    and tie order) — only the per-query rebuild is gone."""
    from app.services.ai.rag_pipeline import RAGPipeline

    corpus = load_corpus(FakeCollection(_records()))
    rag = RAGPipeline()
    system = BM25System(rag, corpus)
    for question, case_id in [("c1 passage 3", None), ("passage", "c2"), ("Case c2 passage 1", None), ("zzz", None)]:
        ids, docs = corpus.scope(case_id)
        expected = [ids[i] for i in rag._bm25_rank(question, docs)][:10]
        got = await system.retrieve(SimpleNamespace(question=question, case_id=case_id), 10)
        assert got.ranked_ids == expected
        assert got.details["candidates"] == len(ids) and got.latency_ms >= 0
    r = await system.retrieve(SimpleNamespace(question="c1 passage 3", case_id=None), 10)
    assert r.ranked_ids[0] == "c1__chunk_3" and len(r.ranked_ids) == 6
    scoped = await system.retrieve(SimpleNamespace(question="passage", case_id="c2"), 10)
    assert set(scoped.ranked_ids) == {"c2__chunk_0", "c2__chunk_1"}  # scope respected


async def test_bm25_index_is_built_once_per_scope_and_never_timed():
    corpus = load_corpus(FakeCollection(_records()))
    system = BM25System(None, corpus)
    with patch("rank_bm25.BM25Okapi", wraps=__import__("rank_bm25").BM25Okapi) as built:
        for _ in range(3):
            await system.retrieve(SimpleNamespace(question="passage", case_id=None), 10)
            await system.retrieve(SimpleNamespace(question="passage", case_id="c2"), 10)
    assert built.call_count == 2  # the whole corpus and c2, once each
    assert set(system.build_ms) == {"all", "c2"}
    r = await system.retrieve(SimpleNamespace(question="passage", case_id=None), 10)
    assert r.latency_ms == r.details["score_ms"] or abs(r.latency_ms - r.details["score_ms"]) < 0.01


# ─── Hybrid system must mirror RAGPipeline.run() ────────────────────────────

def _recording_pipeline(log):
    from app.services.ai.rag_pipeline import RAGPipeline

    rag = RAGPipeline()
    docs = ["doc A", "doc B", "doc C"]
    metas = [{"case_id": "c1", "chunk_index": i, "case_name": "Case c1"} for i in (7, 2, 5)]

    async def retrieve(query, rewritten, filters):
        log.append(("retrieve", query, rewritten, filters))
        return docs, metas

    def fuse(query, documents, dense_order):
        log.append(("fuse", query, tuple(documents), tuple(dense_order)))
        return [2, 0, 1]

    async def rerank(query, rewritten, documents, top_k):
        log.append(("rerank", query, rewritten, tuple(documents), top_k))
        return [(1, 0.9), (0, 0.7), (2, 0.1)][:top_k]

    rag._retrieve_candidates, rag._fuse_results, rag._rerank = retrieve, fuse, rerank
    return rag


@pytest.mark.parametrize("case_id", [None, "c1"])
async def test_hybrid_calls_the_same_stages_as_run_in_the_same_order(case_id):
    from app.core.config import settings

    question = "What safeguards apply on arrest?"
    rewritten = "arrest safeguards Article 21 D.K. Basu"

    # Production: RAGPipeline.run() with the stages recorded (LLM answer stubbed).
    prod_log: list = []
    rag = _recording_pipeline(prod_log)
    rewrites = []

    async def fake_rewrite(q, case_name=None):
        rewrites.append((q, case_name))
        return rewritten

    with patch("app.services.ai.rag_pipeline.rewrite_query", fake_rewrite), \
         patch("app.services.ai.rag_pipeline.generate_text", new=AsyncMock(return_value="Answer [1].")):
        await rag.run(question, filters={"case_id": case_id} if case_id else None,
                      case_name="Case c1" if case_id else None)

    # Benchmark: HybridSystem on the same question.
    bench_log: list = []
    corpus = Corpus(["c1__chunk_2"], ["x"], [{"case_id": "c1", "chunk_index": 2, "case_name": "Case c1"}])

    async def bench_rewrite(q, case_name):
        rewrites.append((q.question, case_name))
        return rewritten

    bench_rag = _recording_pipeline(bench_log)
    res = await HybridSystem(bench_rag, corpus, bench_rewrite).retrieve(
        SimpleNamespace(question=question, case_id=case_id), 10)

    assert rewrites[0] == rewrites[1]  # same rewrite call (incl. case name when scoped)
    assert [e[0] for e in bench_log] == [e[0] for e in prod_log] == ["retrieve", "fuse", "rerank"]
    assert bench_log[0] == prod_log[0] and bench_log[1] == prod_log[1]
    # Rerank: identical inputs; only the depth differs (production keeps TOP_K_RERANKED).
    assert bench_log[2][:4] == prod_log[2][:4]
    assert prod_log[2][4] == settings.TOP_K_RERANKED and bench_log[2][4] == 10
    # Ranked IDs follow rerank order over the fused list: fused = [C, A, B]; rerank picks 1, 0, 2
    assert res.ranked_ids == ["c1__chunk_7", "c1__chunk_5", "c1__chunk_2"]
    assert res.details["rewritten_query"] == rewritten and res.details["candidates"] == 3
    assert {"rewrite_ms", "candidates_ms", "fusion_ms", "rerank_ms"} <= set(res.details)
    assert res.details["rerank_pairs"] == 3 * 2  # reranked against the question and the rewrite
    assert bench_rag.stage_timings is None  # timing hooks are switched off again after the query


# ─── Runner & outputs ───────────────────────────────────────────────────────

class FixedSystem:
    def __init__(self, name, ranking, latency=5.0):
        self.name, self.ranking, self.latency = name, ranking, latency

    async def retrieve(self, q, depth):
        return Retrieval(self.ranking[q.id][:depth], self.latency, {"rewritten_query": q.question + "!"} if self.name == "hybrid" else {})


async def test_runner_metrics_aggregates_and_csv_outputs(tmp_path):
    ds = parse_dataset(_raw(GOOD))
    bm25 = FixedSystem("bm25", {"q1": ["c1__chunk_9"] * 1 + ["c1__chunk_2"], "q2": ["c2__chunk_1"]}, 2.0)
    hybrid = FixedSystem("hybrid", {"q1": ["c1__chunk_3", "c1__chunk_2"], "q2": ["c2__chunk_0"]}, 40.0)
    results = await run_benchmark(ds, [bm25, hybrid])

    by = {(r.question_id, r.system): r for r in results}
    # nDCG@10, binary relevance: q1 has 2 relevant passages; bm25 finds one at
    # rank 2 -> (1/log2 3) / (1 + 1/log2 3).
    import math

    ndcg_q1_bm25 = (1 / math.log2(3)) / (1 + 1 / math.log2(3))
    assert by[("q1", "bm25")].metrics == {"recall@5": 0.5, "recall@10": 0.5, "rr@10": 0.5,
                                          "ndcg@10": pytest.approx(ndcg_q1_bm25)}
    assert by[("q2", "bm25")].metrics == {"recall@5": 0.0, "recall@10": 0.0, "rr@10": 0.0, "ndcg@10": 0.0}
    assert by[("q1", "hybrid")].metrics == {"recall@5": 1.0, "recall@10": 1.0, "rr@10": 1.0, "ndcg@10": 1.0}

    aggs = {a["system"]: a for a in aggregate(results)}
    assert aggs["bm25"]["recall@5"] == 0.25 and aggs["bm25"]["mrr@10"] == 0.25
    assert aggs["hybrid"]["recall@10"] == 1.0 and aggs["hybrid"]["latency_ms_median"] == 40.0
    assert aggs["bm25"]["questions_with_hit@10"] == 1

    from benchmarks.retrieval.runner import corpus_fingerprint

    corpus = load_corpus(FakeCollection(_records()))
    config = build_config(SimpleNamespace(TOP_K_RERANKED=5, HYBRID_RRF_K=60), ds, corpus, rewrite_mode="off", depth=10)
    out = write_outputs(tmp_path / "run", results, aggregate(results), config)

    agg_rows = list(csv.DictReader(open(out / "aggregate_metrics.csv", encoding="utf-8")))
    assert [r["system"] for r in agg_rows] == ["bm25", "hybrid"]
    assert {"recall@5", "recall@10", "mrr@10", "latency_ms_mean", "latency_ms_p95"} <= set(agg_rows[0])
    pq = list(csv.DictReader(open(out / "per_question.csv", encoding="utf-8")))
    assert len(pq) == 4
    row = next(r for r in pq if r["question_id"] == "q1" and r["system"] == "hybrid")
    assert row["ranked_ids"] == "c1__chunk_3|c1__chunk_2" and row["first_relevant_rank"] == "1"
    assert row["rewritten_query"] == "arrest safeguards?!"
    assert json.loads((out / "rewrites.json").read_text(encoding="utf-8")) == {"q1": "arrest safeguards?!", "q2": "checklist?!"}
    cfg = json.loads((out / "run_config.json").read_text(encoding="utf-8"))
    assert cfg["dataset"]["sha256"] == ds.sha256 and cfg["corpus"] == corpus_fingerprint(corpus)
    assert cfg["cutoffs"] == {"recall": [5, 10], "mrr": 10}
    assert cfg["systems"]["hybrid"]["rerank_depth"] == 10 and "TOP_K_RERANKED=5" in cfg["systems"]["hybrid"]["note"]
    assert "rank-bm25" in cfg["libraries"]


def test_corpus_fingerprint_changes_with_content():
    from benchmarks.retrieval.runner import corpus_fingerprint

    a = load_corpus(FakeCollection(_records()))
    recs = _records(); recs[0] = (recs[0][0], "edited", recs[0][2])
    b = load_corpus(FakeCollection(recs))
    assert corpus_fingerprint(a)["sha256"] != corpus_fingerprint(b)["sha256"]
    assert corpus_fingerprint(a)["judgments"] == {"c1": 4, "c2": 2}


# ─── Candidate recall & Experiment B (matched candidate pools) ──────────────

async def test_runner_reports_candidate_recall_and_strips_candidate_ids(tmp_path):
    ds = parse_dataset(_raw(GOOD))

    class WithPool:
        name = "hybrid"

        async def retrieve(self, q, depth):
            pool = ["c1__chunk_2", "c9__chunk_0"] if q.id == "q1" else ["c2__chunk_0"]
            return Retrieval(pool[:depth], 1.0, {"candidates": len(pool), "candidate_ids": pool})

    results = await run_benchmark(ds, [WithPool()])
    by = {r.question_id: r for r in results}
    assert by["q1"].metrics["candidate_recall"] == 0.5   # 1 of 2 labelled passages was a candidate
    assert by["q2"].metrics["candidate_recall"] == 1.0
    assert "candidate_ids" not in by["q1"].details        # not dumped into the CSV
    agg = aggregate(results)[0]
    assert agg["candidate_recall"] == 0.75 and agg["candidates_mean"] == 1.5


class _Q(SimpleNamespace):
    """A question WITHOUT relevance labels: building a pool must not need them."""


def _pool_rag(log):
    from app.services.ai.rag_pipeline import RAGPipeline

    rag = RAGPipeline()
    corpus_recs = _records()

    async def retrieve(query, rewritten, filters):
        log.append(("retrieve", query, rewritten, filters))
        recs = [r for r in corpus_recs if r[0] in ("c1__chunk_3", "c2__chunk_1")]
        return [r[1] for r in recs], [r[2] for r in recs]

    class Emb:
        async def similarity_search(self, query, n_results, where=None):
            log.append(("dense_all", query, n_results, where))
            recs = list(reversed(corpus_recs))[:n_results]
            return {"ids": [[r[0] for r in recs]], "documents": [[r[1] for r in recs]],
                    "metadatas": [[r[2] for r in recs]], "distances": [[0.1 * i for i in range(len(recs))]]}

    def fuse(query, documents, dense_order):
        log.append(("fuse", query, len(documents)))
        return list(reversed(dense_order))

    async def rerank(query, rewritten, documents, top_k):
        log.append(("rerank", query, len(documents), top_k))
        return [(i, 1.0 - i / 10) for i in range(min(top_k, len(documents)))]

    rag._retrieve_candidates, rag._fuse_results, rag._rerank, rag._embedder = retrieve, fuse, rerank, Emb()
    return rag


async def _same(q, case_name):
    return q.question


@pytest.mark.parametrize("mode", ["dense", "all"])
async def test_matched_rankers_share_one_label_free_pool(mode):
    from benchmarks.retrieval.systems import MatchedBM25, MatchedHybrid, MatchedPool

    log: list = []
    rag = _pool_rag(log)
    corpus = load_corpus(FakeCollection(_records()))
    pool = MatchedPool(rag, corpus, mode, _same)
    q = _Q(id="q1", question="c1 passage 3", case_id=None)  # no relevant_passage_ids attribute at all
    bm25 = await MatchedBM25(rag, pool).retrieve(q, 10)
    hyb = await MatchedHybrid(rag, pool).retrieve(q, 10)

    pool_calls = [e for e in log if e[0] in ("retrieve", "dense_all")]
    assert len(pool_calls) == 1                         # built once, shared by both rankers
    if mode == "dense":
        assert pool_calls[0] == ("retrieve", "c1 passage 3", "c1 passage 3", None)  # production candidate step
        expected = {"c1__chunk_3", "c2__chunk_1"}
    else:
        assert pool_calls[0][2] == 6                    # every passage in scope
        expected = set(corpus.ids)
    assert set(bm25.ranked_ids) == set(hyb.ranked_ids) == expected
    assert bm25.details["candidates"] == hyb.details["candidates"] == len(expected)
    assert ("fuse", "c1 passage 3", len(expected)) in log and any(e[0] == "rerank" for e in log)
    assert bm25.details["pool_ms"] == hyb.details["pool_ms"]  # pool time recorded, not in ranking latency


def test_matched_pool_rejects_unknown_mode():
    from benchmarks.retrieval.systems import MatchedPool

    with pytest.raises(ValueError):
        MatchedPool(None, None, "labels", _same)
