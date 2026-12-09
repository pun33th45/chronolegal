"""In-app benchmarks API and service: dataset validation and path safety,
auth, starting/polling/retrieving runs, parsing the runner's outputs,
downloads. A temporary results directory and a fake corpus — no models,
vector store, database or network. The app lifespan is never started."""

import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services import benchmark_runs as svc
from benchmarks.retrieval.runner import QuestionResult, aggregate, build_config, write_outputs
from benchmarks.retrieval.systems import Corpus

C1, C2 = "caseA", "caseB"
CORPUS = Corpus(
    ids=[f"{C1}__chunk_{i}" for i in range(4)] + [f"{C2}__chunk_{i}" for i in range(2)],
    documents=[f"{C1} passage {i}" for i in range(4)] + [f"{C2} passage {i}" for i in range(2)],
    metadatas=[{"case_id": C1, "chunk_index": i, "case_name": "Case A", "page_number": i + 1} for i in range(4)]
    + [{"case_id": C2, "chunk_index": i, "case_name": "Case B", "page_number": 1} for i in range(2)],
    collection_name="legal_documents",
)
QUESTIONS = {"name": "demo", "version": "1", "questions": [
    {"id": "q1", "question": "first?", "relevant_passage_ids": [f"{C1}__chunk_1", f"{C1}__chunk_2"]},
    {"id": "q2", "question": "second?", "relevant_passage_ids": [f"{C2}__chunk_0"]},
]}
# Benchmark endpoints are admin-only (they read the whole index, every
# user's uploads included; docs/security/PHASE_1_PRIVACY_AUDIT.md P-10).
USER = SimpleNamespace(id=uuid.uuid4(), is_admin=True, is_active=True)
MEMBER = SimpleNamespace(id=uuid.uuid4(), is_admin=False, is_active=True)


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BENCHMARK_RESULTS_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "BENCHMARK_RUNS_ADMIN_ONLY", False)
    monkeypatch.setattr(svc, "load_corpus_cached", lambda force=False: (CORPUS, object()))
    svc._active.clear()
    ds = tmp_path / "demo_set" / "dataset"
    ds.mkdir(parents=True)
    (ds / "questions.json").write_text(json.dumps(QUESTIONS), encoding="utf-8")
    yield tmp_path
    svc._active.clear()


def _results(names=("bm25", "hybrid")):
    out = []
    for qid, rel, ranked_by in (("q1", [f"{C1}__chunk_1", f"{C1}__chunk_2"], {"bm25": [f"{C1}__chunk_1", f"{C1}__chunk_0"], "hybrid": [f"{C1}__chunk_2", f"{C1}__chunk_1"]}),
                                ("q2", [f"{C2}__chunk_0"], {"bm25": [f"{C2}__chunk_1"], "hybrid": [f"{C2}__chunk_0"]})):
        for name in names:
            ranked = ranked_by[name]
            hits = [i for i, p in enumerate(ranked) if p in rel]
            m = {"recall@5": len(set(ranked) & set(rel)) / len(rel), "recall@10": len(set(ranked) & set(rel)) / len(rel),
                 "rr@10": 1 / (hits[0] + 1) if hits else 0.0, "candidate_recall": 1.0}
            details = {"candidates": 6} if name == "bm25" else {"candidates": 3, "rewritten_query": "rw", "dense_ms": 4.0, "rerank_scores": [0.9, 0.4]}
            out.append(QuestionResult(qid, name, qid + "?", None, rel, ranked, 10.0 if name == "bm25" else 200.0, m,
                                      hits[0] + 1 if hits else None, details))
    return out


def _client(user=USER):
    from app.api.v1.endpoints.auth import get_current_user
    from app.main import app

    app.dependency_overrides.clear()
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    from app.main import app

    app.dependency_overrides.clear()


def _cli_run(root, folder="retrieval_x", exp="exp_A_demo"):
    d = root / folder / exp
    ds = svc.get_dataset("demo_set", CORPUS)
    res = _results()
    cfg = build_config(SimpleNamespace(TOP_K_RERANKED=5), ds, CORPUS, rewrite_mode="off", depth=10)
    cfg["experiment"] = "A: BM25 over all passages vs the full hybrid pipeline"
    write_outputs(d, res, aggregate(res), cfg)
    return f"{folder}--{exp}"


# ─── Datasets & path safety ─────────────────────────────────────────────────

def test_lists_valid_and_invalid_datasets(root):
    bad = root / "broken_set" / "dataset"
    bad.mkdir(parents=True)
    (bad / "questions.json").write_text('{"questions": [{"id": "x", "question": "q", "relevant_passage_ids": ["nope"]}]}', encoding="utf-8")
    unknown = root / "unknown_ids" / "dataset"
    unknown.mkdir(parents=True)
    (unknown / "questions.json").write_text(json.dumps({"questions": [{"id": "x", "question": "q", "relevant_passage_ids": ["zz__chunk_9"]}]}), encoding="utf-8")
    out = {d["id"]: d for d in _client().get("/api/v1/benchmarks/datasets").json()}
    assert out["demo_set"]["valid"] and out["demo_set"]["questions"] == 2 and out["demo_set"]["labelled_passages"] == 3
    assert not out["broken_set"]["valid"] and out["broken_set"]["errors"]
    assert not out["unknown_ids"]["valid"] and any("not in the corpus" in e for e in out["unknown_ids"]["errors"])


@pytest.mark.parametrize("bad", ["../demo_set", "..", "demo_set/../x", "/etc/passwd", "C:\\Windows", "demo set", ""])
def test_dataset_ids_cannot_escape_the_results_folder(root, bad):
    with pytest.raises(svc.BenchmarkError) as e:
        svc.get_dataset(bad, CORPUS)
    assert e.value.status == 404


@pytest.mark.parametrize("run_id", ["..", "..%2F..", "x--..", "x--exp_..", "runs--exp_x/../../a", "a b"])
def test_run_ids_are_validated(root, run_id):
    r = _client().get(f"/api/v1/benchmarks/runs/{run_id}")
    assert r.status_code == 404


def test_downloads_only_allowlisted_files(root):
    run_id = _cli_run(root)
    (root / "secret.txt").write_text("nope", encoding="utf-8")
    c = _client()
    assert c.get(f"/api/v1/benchmarks/runs/{run_id}/files/aggregate_metrics.csv").status_code == 200
    for name in ("secret.txt", "..%2Fsecret.txt", "status.json", "questions.json"):
        assert c.get(f"/api/v1/benchmarks/runs/{run_id}/files/{name}").status_code == 404


# ─── Auth ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("method, path", [
    ("get", "/api/v1/benchmarks/config"), ("get", "/api/v1/benchmarks/datasets"), ("get", "/api/v1/benchmarks/runs"),
    ("get", "/api/v1/benchmarks/runs/x"), ("get", "/api/v1/benchmarks/runs/x/questions"),
    ("get", "/api/v1/benchmarks/runs/x/files/per_question.csv"), ("post", "/api/v1/benchmarks/runs"),
    ("post", "/api/v1/benchmarks/runs/x/cancel"),
])
def test_every_endpoint_requires_sign_in(root, method, path):
    r = getattr(_client(user=None), method)(path, **({"json": {"dataset_id": "demo_set"}} if method == "post" else {}))
    assert r.status_code == 401


@pytest.mark.parametrize("method, path", [
    ("get", "/api/v1/benchmarks/config"),
    ("get", "/api/v1/benchmarks/corpus"),
    ("get", "/api/v1/benchmarks/datasets"),
    ("get", "/api/v1/benchmarks/runs"),
    ("post", "/api/v1/benchmarks/runs"),
    ("post", "/api/v1/benchmarks/runs/x/cancel"),
    ("get", "/api/v1/benchmarks/runs/x"),
    ("get", "/api/v1/benchmarks/runs/x/questions"),
    ("get", "/api/v1/benchmarks/runs/x/files/aggregate_metrics.csv"),
    ("get", "/api/v1/benchmark-suites/config"),
    ("get", "/api/v1/benchmark-suites/answer_quality/runs"),
])
def test_benchmarks_are_admin_only(root, method, path):
    """Benchmark data can contain passages of any user's uploads, so every
    benchmark endpoint, reading included, is for administrators only."""
    kwargs = {"json": {"dataset_id": "demo_set"}} if method == "post" else {}
    assert getattr(_client(MEMBER), method)(path, **kwargs).status_code == 403
    assert _client(USER).get("/api/v1/benchmarks/config").status_code == 200


def test_config_reports_only_supported_options(root):
    cfg = _client().get("/api/v1/benchmarks/config").json()
    assert [e["id"] for e in cfg["experiments"]] == ["end_to_end", "matched_all", "matched_dense"]
    assert cfg["systems"] == ["bm25", "dense", "hybrid"] and cfg["rewrite_options"] == ["off", "llm", "replay"]
    assert [p["id"] for p in cfg["presets"]] == ["quick", "extended"]
    assert cfg["cutoffs"] == [5, 10] and cfg["mrr_cutoff"] == 10 and cfg["can_run"] is True


# ─── Validation before execution ────────────────────────────────────────────

@pytest.mark.parametrize("req, message", [
    ({"dataset_id": "demo_set", "experiment": "nope"}, "experiment"),
    ({"dataset_id": "demo_set", "systems": ["bm25", "bm25"]}, "systems"),
    ({"dataset_id": "demo_set", "systems": ["vector"]}, "systems"),  # dense is a supported system; unknown names are not
    ({"dataset_id": "demo_set", "rewrite": "magic"}, "rewrite"),
    ({"dataset_id": "demo_set", "rewrite": "replay"}, "replay_run_id"),
    ({"dataset_id": "missing"}, "Unknown dataset"),
])
def test_invalid_requests_are_rejected_before_running(root, req, message):
    r = _client().post("/api/v1/benchmarks/runs", json=req)
    assert r.status_code in (400, 404, 422) and message in r.json()["detail"]
    assert not (root / "runs").exists() or not any((root / "runs").iterdir())


# ─── Start, poll, retrieve ──────────────────────────────────────────────────

async def test_start_poll_and_retrieve_a_run(root, monkeypatch):
    async def fake_execute(run_id, path, v, corpus, collection):
        status = json.loads((path / "status.json").read_text(encoding="utf-8"))
        status.update(state="running")
        (path / "status.json").write_text(json.dumps(status), encoding="utf-8")
        await asyncio.sleep(0.05)
        res = _results(tuple(v["systems"]))
        cfg = build_config(SimpleNamespace(TOP_K_RERANKED=5), v["dataset"], corpus, rewrite_mode=v["rewrite"], depth=10)
        cfg["experiment"] = "A: BM25 over all passages vs the full hybrid pipeline"
        write_outputs(path, res, aggregate(res), cfg)
        status.update(state="completed", progress={"done": 4, "total": 4}, finished_at="now")
        (path / "status.json").write_text(json.dumps(status), encoding="utf-8")
        svc._active.pop(run_id, None)

    monkeypatch.setattr(svc, "_execute", fake_execute)
    started = svc.start_run({"dataset_id": "demo_set", "experiment": "end_to_end", "systems": ["bm25", "hybrid"], "rewrite": "off"}, "u1")
    assert started["state"] == "queued" and started["progress"]["total"] == 4
    with pytest.raises(svc.BenchmarkError) as busy:
        svc.start_run({"dataset_id": "demo_set"}, "u1")
    assert busy.value.status == 409  # one run at a time

    for _ in range(100):
        run = svc.get_run(started["id"])
        if run["state"] == "completed":
            break
        await asyncio.sleep(0.02)
    assert run["state"] == "completed"
    by = {s["system"]: s for s in run["summary"]["systems"]}
    assert by["bm25"]["recall@10"] == 0.25 and by["hybrid"]["recall@10"] == 1.0
    assert "report.md" in run["files"] and "per_question.csv" in run["files"]
    assert started["id"] in [r["id"] for r in svc.list_runs()]


@pytest.mark.asyncio
async def test_corpus_is_read_off_the_event_loop(root, monkeypatch):
    """Reading every passage from the vector store takes ~1 s; it must run in
    a worker thread so research and chat requests are not stalled."""
    import threading

    from app.api.v1.endpoints import benchmarks as ep

    loop_thread, threads = threading.current_thread(), []

    def loader(force=False):
        threads.append((threading.current_thread(), force))
        return CORPUS, object()

    monkeypatch.setattr(svc, "load_corpus_cached", loader)
    monkeypatch.setattr(svc, "_execute", lambda *a: asyncio.sleep(0))
    user = SimpleNamespace(id="u1", is_admin=True)

    await ep.list_datasets(current_user=user)
    await ep.benchmark_corpus(current_user=user)
    started = await ep.start_run(ep.RunRequest(dataset_id="demo_set"), current_user=user)
    assert started["state"] == "queued"
    assert threads and all(t is not loop_thread for t, _ in threads)
    assert threads[-1][1] is True  # a new run re-reads the corpus

    svc._active["busy"] = asyncio.get_running_loop().create_future()
    n = len(threads)
    with pytest.raises(HTTPException) as busy:
        await ep.start_run(ep.RunRequest(dataset_id="demo_set"), current_user=user)
    assert busy.value.status_code == 409 and len(threads) == n  # refused before any reload
    svc._active["busy"].cancel()


def test_interrupted_runs_are_reported(root):
    d = root / "runs" / "20260101T000000Z-abcdef"
    d.mkdir(parents=True)
    (d / "status.json").write_text(json.dumps({"state": "running", "created_at": "2026-01-01"}), encoding="utf-8")
    assert svc.get_run("20260101T000000Z-abcdef")["state"] == "interrupted"


# ─── Parsing the runner's outputs ───────────────────────────────────────────

def test_cli_runs_are_listed_and_parsed(root):
    run_id = _cli_run(root)
    runs = svc.list_runs()
    assert runs[0]["id"] == run_id and runs[0]["state"] == "completed" and runs[0]["source"] == "cli"
    assert runs[0]["request"]["experiment"] == "end_to_end" and runs[0]["dataset"]["questions"] == 2
    comps = {c["metric"]: c for c in runs[0]["summary"]["comparisons"]}
    assert comps["Recall@10"]["difference_pp"] == 75.0 and comps["Recall@10"]["better"] == "hybrid"
    assert comps["Recall@10"]["relative_change_pct"] == 300.0


def test_relative_change_only_when_the_baseline_is_nonzero():
    s = svc.summarize([
        {"system": "bm25", "questions": "2", "recall@5": "0", "recall@10": "0.5", "mrr@10": "0.4"},
        {"system": "hybrid", "questions": "2", "recall@5": "0.5", "recall@10": "0.5", "mrr@10": "0.3"},
    ])
    c = {x["metric"]: x for x in s["comparisons"]}
    assert c["Recall@5"]["relative_change_pct"] is None and c["Recall@5"]["difference_pp"] == 50.0
    assert c["Recall@10"]["better"] == "tie" and c["MRR@10"]["better"] == "bm25"


def test_question_evidence_joins_passage_text_and_labels(root):
    run_id = _cli_run(root)
    qs = {q["question_id"]: q for q in _client().get(f"/api/v1/benchmarks/runs/{run_id}/questions").json()}
    q1 = qs["q1"]
    assert q1["relevant_ids"] == [f"{C1}__chunk_1", f"{C1}__chunk_2"]
    assert q1["relevant"][0]["text"] == f"{C1} passage 1" and q1["relevant"][0]["page_number"] == 2
    hyb = next(s for s in q1["systems"] if s["system"] == "hybrid")
    assert hyb["ranked"][0] == {"rank": 1, "passage_id": f"{C1}__chunk_2", "relevant": True, "rerank_score": 0.9,
                                "case_name": "Case A", "page_number": 3, "chunk_index": 2, "text": f"{C1} passage 2"}
    assert hyb["first_relevant_rank"] == 1 and hyb["candidates"] == 3 and hyb["timings"] == {"dense_ms": 4.0}


def test_report_is_generated_from_measured_values(root):
    run_id = _cli_run(root)
    r = _client().get(f"/api/v1/benchmarks/runs/{run_id}/files/report.md")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert "| hybrid | 1.000 | 1.000 |" in r.text and "+75.0 pp" in r.text


# ─── The real run loop: live metrics, finalizing, integrity, cancel ─────────
#
# _execute itself runs, with fake retrieval systems standing in for BM25 and
# the hybrid pipeline (no models or vector store). A gate holds q2 so the
# status can be inspected mid-run.

class _FakeSystem:
    def __init__(self, name, ranked_by, gate=None):
        self.name, self.ranked_by, self.gate = name, ranked_by, gate
        self.seen: list[str] = []

    async def retrieve(self, question, depth):
        from benchmarks.retrieval.systems import Retrieval

        self.seen.append(question.id)
        if self.gate is not None and question.id == "q2":
            await self.gate.wait()
        return Retrieval(self.ranked_by.get(question.id, []), 10.0 if self.name == "bm25" else 200.0, {"candidates": 6})


@pytest.fixture
def real_execute(root, monkeypatch):
    """Patches only what _execute builds; returns (gate, corpus_after holder)."""
    import benchmarks.retrieval.systems as systems_mod
    from app.services.ai import embedding_service, rag_pipeline

    gate = asyncio.Event()
    after = {"corpus": CORPUS}
    monkeypatch.setattr(rag_pipeline, "RAGPipeline", lambda: SimpleNamespace())
    monkeypatch.setattr(embedding_service, "EmbeddingService", lambda: SimpleNamespace())
    monkeypatch.setattr(systems_mod, "load_corpus", lambda collection: after["corpus"])
    monkeypatch.setattr(systems_mod, "build_systems", lambda rag, corpus, exp, rewrite, names, **kw: [
        _FakeSystem("bm25", {"q1": [f"{C1}__chunk_1", f"{C1}__chunk_0"], "q2": [f"{C2}__chunk_1"]}, gate),
        _FakeSystem("hybrid", {"q1": [f"{C1}__chunk_2", f"{C1}__chunk_1"], "q2": [f"{C2}__chunk_0"]}, gate),
    ])
    return gate, after


async def _wait_for(run_id, pred, tries=200):
    for _ in range(tries):
        st = json.loads((svc._runs_dir() / run_id / "status.json").read_text(encoding="utf-8"))
        if pred(st):
            return st
        await asyncio.sleep(0.01)
    raise AssertionError(f"timed out; last status {st}")


async def test_live_metrics_cover_only_finished_questions_then_final_results_match(real_execute):
    gate, _ = real_execute
    run = svc.start_run({"dataset_id": "demo_set"}, "u1")
    assert run["progress"]["questions_total"] == 2 and run["integrity"]["before"]

    mid = await _wait_for(run["id"], lambda s: (s.get("live") or {}).get("questions") == 1)
    assert mid["state"] == "running" and mid["progress"]["questions_done"] == 1
    live = {s["system"]: s for s in mid["live"]["systems"]}
    assert live["bm25"]["recall@10"] == 0.5 and live["hybrid"]["recall@10"] == 1.0  # q1 only
    assert svc.get_run(run["id"]).get("summary") is None  # never final results mid-run

    gate.set()
    done = await _wait_for(run["id"], lambda s: s["state"] == "completed")
    assert done["integrity"]["unchanged"] is True and done["integrity"]["after"] == done["integrity"]["before"]
    final = svc.get_run(run["id"])
    by = {s["system"]: s for s in final["summary"]["systems"]}
    on_disk = {r["system"]: r for r in svc._read_csv(svc._runs_dir() / run["id"] / "aggregate_metrics.csv")}
    assert by["bm25"]["recall@10"] == float(on_disk["bm25"]["recall@10"]) == 0.25
    assert by["hybrid"]["mrr@10"] == float(on_disk["hybrid"]["mrr@10"]) == 1.0
    cfg = json.loads((svc._runs_dir() / run["id"] / "run_config.json").read_text(encoding="utf-8"))
    assert cfg["integrity"]["unchanged"] is True and cfg["source"] == "chronolegal-app"
    assert svc.active_run_id() is None  # a new run may start


async def test_a_corpus_that_changed_during_the_run_fails_it(real_execute):
    gate, after = real_execute
    after["corpus"] = Corpus(ids=CORPUS.ids, documents=[*CORPUS.documents[:-1], "edited"], metadatas=CORPUS.metadatas,
                             collection_name=CORPUS.collection_name)
    gate.set()
    run = svc.start_run({"dataset_id": "demo_set"}, "u1")
    st = await _wait_for(run["id"], lambda s: s["state"] not in svc.ACTIVE_STATES)
    assert st["state"] == "failed" and "corpus changed" in st["error"]
    assert st["integrity"]["unchanged"] is False
    assert svc.get_run(run["id"]).get("summary") is None


async def test_cancel_stops_the_run_and_keeps_only_measured_partial_metrics(real_execute):
    from app.api.v1.endpoints import benchmarks as ep

    run = svc.start_run({"dataset_id": "demo_set"}, "u1")
    await _wait_for(run["id"], lambda s: (s.get("live") or {}).get("questions") == 1)
    out = await ep.cancel_run(run["id"], current_user=SimpleNamespace(id="u1", is_admin=False))
    assert out["cancel_requested"] is True
    st = await _wait_for(run["id"], lambda s: s["state"] == "cancelled")
    assert st["live"]["questions"] == 1 and st["finished_at"]
    assert not (svc._runs_dir() / run["id"] / "aggregate_metrics.csv").exists()  # no final results
    assert svc.active_run_id() is None
    with pytest.raises(HTTPException) as again:
        await ep.cancel_run(run["id"], current_user=SimpleNamespace(id="u1", is_admin=False))
    assert again.value.status_code == 409  # nothing to cancel


def test_cannot_cancel_a_cli_run_or_unknown_run(root):
    run_id = _cli_run(root)
    c = _client()
    assert c.post(f"/api/v1/benchmarks/runs/{run_id}/cancel").status_code == 409
    assert c.post("/api/v1/benchmarks/runs/nope/cancel").status_code == 404
