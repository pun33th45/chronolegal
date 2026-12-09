"""Three-way retrieval benchmark (BM25 vs dense-only vs ChronoLegal) and the
Quick / Extended presets: same questions, labels, corpus and top-k for every
system; correct metrics; failures counted; the run list stays cheap while a run
is polled. Fake systems and a temporary results folder — no models or index.
The real 30-question dataset file is only read, never written."""

import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import settings
from app.services import benchmark_runs as svc
from benchmarks.retrieval.dataset import load_dataset
from benchmarks.retrieval.runner import aggregate, run_benchmark
from benchmarks.retrieval.systems import Corpus, DenseSystem, Retrieval

C1, C2 = "caseA", "caseB"
CORPUS = Corpus(
    ids=[f"{C1}__chunk_{i}" for i in range(4)] + [f"{C2}__chunk_{i}" for i in range(2)],
    documents=[f"{C1} passage {i}" for i in range(4)] + [f"{C2} passage {i}" for i in range(2)],
    metadatas=[{"case_id": C1, "chunk_index": i, "case_name": "Case A"} for i in range(4)]
    + [{"case_id": C2, "chunk_index": i, "case_name": "Case B"} for i in range(2)],
    collection_name="legal_documents",
)
QUESTIONS = {"name": "demo", "version": "1", "questions": [
    {"id": "q1", "question": "first?", "relevant_passage_ids": [f"{C1}__chunk_1", f"{C1}__chunk_2"]},
    {"id": "q2", "question": "second?", "relevant_passage_ids": [f"{C2}__chunk_0"]},
    {"id": "q3", "question": "third?", "relevant_passage_ids": [f"{C1}__chunk_3"]},
]}
REPO_RESULTS = Path(__file__).resolve().parents[3] / "benchmark_results"
FULL_SET = REPO_RESULTS / "retrieval_2026-10-12" / "dataset" / "questions.json"


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BENCHMARK_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(svc, "load_corpus_cached", lambda force=False: (CORPUS, object()))
    monkeypatch.setattr(svc, "PRESETS", {
        "quick": {**svc.PRESETS["quick"], "dataset_id": "demo_set", "question_ids": ("q1", "q3")},
        "extended": {**svc.PRESETS["extended"], "dataset_id": "demo_set"},
    })
    svc._active.clear()
    svc._list_cache.clear()
    ds = tmp_path / "demo_set" / "dataset"
    ds.mkdir(parents=True)
    (ds / "questions.json").write_text(json.dumps(QUESTIONS), encoding="utf-8")
    yield tmp_path
    svc._active.clear()
    svc._list_cache.clear()


# ─── Presets ────────────────────────────────────────────────────────────────

def test_quick_preset_fixes_questions_systems_and_trials_whatever_the_client_sends(root):
    v = svc.validate_request({"preset": "quick", "dataset_id": "other", "systems": ["bm25"], "trials": 5,
                              "rewrite": "llm"}, CORPUS)
    assert [q.id for q in v["dataset"].questions] == ["q1", "q3"]  # dataset order
    assert v["systems"] == ["bm25", "dense", "hybrid"] and v["trials"] == 1 and v["rewrite"] == "off"
    assert v["preset"] == "quick" and v["question_ids"] == ["q1", "q3"]
    full = svc.get_dataset("demo_set", CORPUS)
    # Same labels as the full dataset, and the same dataset hash (the file is unchanged).
    by_id = {q.id: q for q in full.questions}
    assert all(q == by_id[q.id] for q in v["dataset"].questions)
    assert v["dataset"].sha256 == full.sha256


def test_extended_preset_runs_every_question_three_ways(root):
    v = svc.validate_request({"preset": "extended"}, CORPUS)
    assert [q.id for q in v["dataset"].questions] == ["q1", "q2", "q3"] and v["question_ids"] is None
    assert v["systems"] == ["bm25", "dense", "hybrid"]


def test_unknown_preset_and_unknown_system_are_rejected(root):
    with pytest.raises(svc.BenchmarkError, match="preset"):
        svc.validate_request({"preset": "instant"}, CORPUS)
    with pytest.raises(svc.BenchmarkError, match="systems"):
        svc.validate_request({"dataset_id": "demo_set", "systems": ["bm25", "splade"]}, CORPUS)
    # The existing two-system request is unchanged.
    v = svc.validate_request({"dataset_id": "demo_set"}, CORPUS)
    assert v["systems"] == ["bm25", "hybrid"] and v["trials"] == svc.DEFAULT_TRIALS and v["preset"] is None


@pytest.mark.skipif(not FULL_SET.is_file(), reason="repository benchmark_results not present")
def test_real_quick_questions_exist_in_the_full_30_question_set_with_unchanged_labels():
    before = hashlib.sha256(FULL_SET.read_bytes()).hexdigest()
    full = load_dataset(FULL_SET)
    ids = [q.id for q in full.questions]
    assert len(ids) == 30
    assert set(svc.QUICK_QUESTION_IDS) <= set(ids) and len(svc.QUICK_QUESTION_IDS) == 6
    assert svc.PRESETS["quick"]["dataset_id"] == svc.PRESETS["extended"]["dataset_id"] == "retrieval_2026-10-12"
    # Covers both judgments and the cross-judgment question.
    assert {i[:2] for i in svc.QUICK_QUESTION_IDS} == {"ak", "x0", "dk"}
    assert hashlib.sha256(FULL_SET.read_bytes()).hexdigest() == before  # only read


def test_frozen_heldout_set_is_not_a_preset():
    assert all("heldout" not in p["dataset_id"] for p in svc.PRESETS.values())


# ─── Same questions, same depth; metrics ─────────────────────────────────────

class _Sys:
    def __init__(self, name, ranked_by, fail_on=()):
        self.name, self.ranked_by, self.fail_on = name, ranked_by, set(fail_on)
        self.calls: list[tuple[str, int]] = []

    async def retrieve(self, question, depth):
        self.calls.append((question.id, depth))
        if question.id in self.fail_on:
            raise RuntimeError("index unavailable")
        return Retrieval(self.ranked_by.get(question.id, []), {"bm25": 5.0, "dense": 50.0, "hybrid": 300.0}[self.name], {})


RANKS = {
    # q1 relevant: A1, A2 | q2: B0 | q3: A3
    "bm25": {"q1": [f"{C1}__chunk_0", f"{C1}__chunk_1"], "q2": [f"{C2}__chunk_0"], "q3": []},
    "dense": {"q1": [f"{C1}__chunk_2", f"{C1}__chunk_1"], "q2": [f"{C2}__chunk_1", f"{C2}__chunk_0"], "q3": [f"{C1}__chunk_0"]},
    "hybrid": {"q1": [f"{C1}__chunk_1", f"{C1}__chunk_0", f"{C1}__chunk_2"], "q2": [f"{C2}__chunk_1"], "q3": [f"{C1}__chunk_3"]},
}


async def test_every_system_gets_the_same_questions_at_the_same_depth_and_metrics_are_exact(root):
    ds = svc.get_dataset("demo_set", CORPUS)
    systems = [_Sys(n, RANKS[n]) for n in ("bm25", "dense", "hybrid")]
    results = await run_benchmark(ds, systems, trials=1)
    assert all(s.calls == [("q1", 10), ("q2", 10), ("q3", 10)] for s in systems)
    agg = {r["system"]: r for r in aggregate(results)}
    # Hand-computed. Recall@10 = mean(found/relevant); MRR@10 = mean(1/first rank); hits = questions with any hit.
    assert agg["bm25"]["recall@10"] == round((1 / 2 + 1 + 0) / 3, 4) and agg["bm25"]["mrr@10"] == round((1 / 2 + 1 + 0) / 3, 4)
    assert agg["dense"]["recall@10"] == round((1 + 1 + 0) / 3, 4) and agg["dense"]["mrr@10"] == round((1 + 1 / 2 + 0) / 3, 4)
    assert agg["hybrid"]["recall@10"] == round((1 + 0 + 1) / 3, 4) and agg["hybrid"]["mrr@10"] == round((1 + 0 + 1) / 3, 4)
    assert [agg[s]["questions_with_hit@10"] for s in ("bm25", "dense", "hybrid")] == [2, 2, 2]
    assert agg["dense"]["latency_ms_median"] == 50.0 and agg["hybrid"]["latency_ms_mean"] == 300.0


async def test_a_failed_retrieval_is_counted_scored_as_a_miss_and_does_not_end_the_run(root):
    ds = svc.get_dataset("demo_set", CORPUS)
    systems = [svc._Guarded(_Sys("bm25", RANKS["bm25"])), svc._Guarded(_Sys("dense", RANKS["dense"], fail_on={"q2"}))]
    results = await run_benchmark(ds, systems, trials=1)
    dense = [r for r in results if r.system == "dense"]
    failed = [r for r in dense if r.details.get("error")]
    assert [r.question_id for r in failed] == ["q2"] and failed[0].ranked_ids == [] and failed[0].metrics["recall@10"] == 0.0
    assert "index unavailable" in failed[0].details["error"]


async def test_dense_baseline_is_one_vector_search_for_the_question_with_no_fusion_or_rerank():
    seen = {}

    class Embedder:
        stage_timings = None

        async def similarity_search(self, query, n_results, where=None):
            seen.update(query=query, n_results=n_results, where=where)
            self.stage_timings["embed_ms"] = 3.0
            self.stage_timings["vector_search_ms"] = 2.0
            return {"metadatas": [[{"case_id": C1, "chunk_index": 2}, {"case_id": C1, "chunk_index": 1}]]}

    # No _fuse_results / _rerank / _retrieve_candidates on this rag: calling any would fail.
    rag = SimpleNamespace(embedder=Embedder())
    q = SimpleNamespace(id="q1", question="first?", case_id=None)
    r = await DenseSystem(rag, CORPUS).retrieve(q, 10)
    assert seen == {"query": "first?", "n_results": 10, "where": None}
    assert r.ranked_ids == [f"{C1}__chunk_2", f"{C1}__chunk_1"]
    assert r.details["embed_ms"] == 3.0 and r.details["vector_search_ms"] == 2.0
    assert rag.embedder.stage_timings is None  # restored


# ─── The real run loop with three systems ────────────────────────────────────

@pytest.fixture
def three_way_execute(root, monkeypatch):
    import benchmarks.retrieval.systems as systems_mod
    from app.services.ai import embedding_service, rag_pipeline

    built = {}
    monkeypatch.setattr(rag_pipeline, "RAGPipeline", lambda: SimpleNamespace())
    monkeypatch.setattr(embedding_service, "EmbeddingService", lambda: SimpleNamespace())
    monkeypatch.setattr(systems_mod, "load_corpus", lambda collection: CORPUS)

    def build(rag, corpus, exp, rewrite, names, allowed=None):
        built["names"], built["allowed"] = names, allowed
        built["systems"] = [_Sys(n, RANKS[n], fail_on={"q3"} if n == "dense" else ()) for n in names]
        return built["systems"]

    monkeypatch.setattr(systems_mod, "build_systems", build)
    return built


async def _wait_for(run_id, pred, tries=300):
    for _ in range(tries):
        st = json.loads((svc._runs_dir() / run_id / "status.json").read_text(encoding="utf-8"))
        if pred(st):
            return st
        await asyncio.sleep(0.01)
    raise AssertionError(f"timed out; last status {st}")


async def test_quick_run_completes_three_ways_with_progress_counts_and_preset_recorded(three_way_execute):
    run = svc.start_run({"preset": "quick"}, "u1")
    assert run["progress"]["total"] == 2 * 3 and run["progress"]["questions_total"] == 2
    assert run["request"]["preset"] == "quick" and run["request"]["question_ids"] == ["q1", "q3"]
    done = await _wait_for(run["id"], lambda s: s["state"] not in svc.ACTIVE_STATES)
    assert done["state"] == "completed", done.get("error")
    assert three_way_execute["names"] == ("bm25", "dense", "hybrid") and "dense" in three_way_execute["allowed"]
    # Every system saw exactly the preset's questions (plus the untimed warm-up queries first).
    for s in three_way_execute["systems"]:
        assert [q for q, _ in s.calls if not q.startswith("warmup")] == ["q1", "q3"]
    assert done["retrievals"] == {"bm25": {"ok": 2, "failed": 0}, "dense": {"ok": 1, "failed": 1},
                                  "hybrid": {"ok": 2, "failed": 0}}
    assert done["progress"]["done"] == done["progress"]["total"] == 6
    final = svc.get_run(run["id"])
    assert [s["system"] for s in final["summary"]["systems"]] == ["bm25", "dense", "hybrid"]
    cfg = json.loads((svc._runs_dir() / run["id"] / "run_config.json").read_text(encoding="utf-8"))
    assert cfg["preset"]["id"] == "quick" and cfg["preset"]["question_ids"] == ["q1", "q3"]
    assert cfg["dataset"]["questions"] == 2 and cfg["systems_run"] == ["bm25", "dense", "hybrid"]


# ─── The polled run list ─────────────────────────────────────────────────────

def test_finished_runs_are_listed_from_cache_until_their_files_change(root, monkeypatch):
    run_dir = svc._runs_dir() / "20261209T000000Z-aaaaaa"
    run_dir.mkdir(parents=True)
    (run_dir / "status.json").write_text(json.dumps({"id": run_dir.name, "state": "failed", "created_at": "2026-12-09"}),
                                         encoding="utf-8")
    calls = []
    real = svc._status
    monkeypatch.setattr(svc, "_status", lambda run_id, path: calls.append(run_id) or real(run_id, path))
    first = svc.list_runs()
    second = svc.list_runs()
    assert first == second and calls == [run_dir.name]  # read once
    (run_dir / "status.json").write_text(json.dumps({"id": run_dir.name, "state": "cancelled", "created_at": "2026-12-09"}),
                                         encoding="utf-8")
    import os
    os.utime(run_dir / "status.json", ns=(1, 10**18))  # make sure the mtime differs
    assert svc.list_runs()[0]["state"] == "cancelled" and len(calls) == 2


async def test_run_list_endpoint_does_not_block_the_event_loop(root, monkeypatch):
    from app.api.v1.endpoints import benchmarks as ep

    import time

    monkeypatch.setattr(svc, "list_runs", lambda: time.sleep(0.3) or [])
    ticks = []

    async def ticker():
        for _ in range(10):
            ticks.append(time.perf_counter())
            await asyncio.sleep(0.02)

    await asyncio.gather(ep.list_runs(current_user=SimpleNamespace(id="u", is_admin=True)), ticker())
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    assert max(gaps) < 0.2  # the loop kept running while the list was read
