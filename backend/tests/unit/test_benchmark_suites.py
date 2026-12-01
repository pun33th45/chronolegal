"""Additional benchmark suites (benchmarks/suites, app/services/benchmark_suites).

Fakes and temporary directories only: no database, vector store, model or LLM.
"""

import asyncio
import json
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.services import benchmark_runs as runs
from app.services import benchmark_suites as svc
from benchmarks.retrieval.dataset import Dataset, Question
from benchmarks.retrieval.runner import QuestionResult
from benchmarks.retrieval.systems import Corpus, Retrieval
from benchmarks.suites import answers as aq
from benchmarks.suites import categories as cat
from benchmarks.suites import robustness as rb
from benchmarks.suites import stats
from benchmarks.suites.ablation import CONFIGS, DenseOnlySystem, HybridFusionSystem, build_ablation_systems


# ─── Metrics and uncertainty ─────────────────────────────────────────────────

def test_ndcg_binary_relevance():
    assert stats.ndcg_at_k(["a", "b", "c"], {"a"}, 10) == 1.0
    assert stats.ndcg_at_k(["x", "a"], {"a"}, 10) == pytest.approx(1 / math.log2(3))
    # two relevant, found at ranks 1 and 3: (1 + 1/log2(4)) / (1 + 1/log2(3))
    assert stats.ndcg_at_k(["a", "x", "b"], {"a", "b"}, 10) == pytest.approx((1 + 0.5) / (1 + 1 / math.log2(3)))
    assert stats.ndcg_at_k(["x", "y"], {"a"}, 10) == 0.0
    assert stats.ndcg_at_k(["a", "a", "b"], {"a", "b"}, 2) == 1.0  # duplicates count once
    with pytest.raises(ValueError):
        stats.ndcg_at_k(["a"], set(), 10)


def test_paired_bootstrap_is_reproducible_and_honest():
    a = [0.1 * i for i in range(12)]
    b = [x + 0.2 for x in a]
    ci = stats.paired_bootstrap(a, b)
    assert ci == stats.paired_bootstrap(a, b)  # fixed seed
    assert ci["mean_difference"] == pytest.approx(0.2) and ci["ci_low"] == pytest.approx(0.2)
    assert (ci["wins"], ci["losses"], ci["ties"], ci["n"]) == (12, 0, 0, 12)
    assert stats.verdict(ci) == "better"
    mixed = stats.paired_bootstrap([0, 1] * 6, [1, 0] * 6)
    assert stats.verdict(mixed) == "inconclusive"
    # Lower-is-better (latency): a faster candidate is "better".
    assert stats.verdict(stats.paired_bootstrap([300 + i for i in range(12)], [60 + i for i in range(12)]),
                         higher_is_better=False) == "better"
    # Too few questions is never a verdict, however consistent.
    assert stats.verdict(stats.paired_bootstrap([0.0] * 5, [1.0] * 5)) == "insufficient_data"
    with pytest.raises(ValueError):
        stats.paired_bootstrap([1], [1, 2])


def test_cohen_kappa():
    assert stats.cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert stats.cohen_kappa(["a", "a"], ["a", "a"]) is None  # undefined, not a perfect score
    assert stats.cohen_kappa([], []) is None
    assert stats.cohen_kappa(["a", "b", "a", "b"], ["b", "a", "b", "a"]) == pytest.approx(-1.0)


# ─── Retrieval configurations ────────────────────────────────────────────────

CORPUS = Corpus(
    ids=[f"case1__chunk_{i}" for i in range(12)] + [f"case2__chunk_{i}" for i in range(12)],
    documents=[f"case1 passage {i} arrest safeguards" for i in range(12)] + [f"case2 passage {i} police reform" for i in range(12)],
    metadatas=[{"case_id": "case1", "case_name": "One", "chunk_index": i} for i in range(12)]
    + [{"case_id": "case2", "case_name": "Two", "chunk_index": i} for i in range(12)],
)
Q = SimpleNamespace(id="q1", question="arrest safeguards", case_id=None, relevant_passage_ids=("case1__chunk_3",))


def _fake_rag(monkeypatch):
    from app.services.ai.rag_pipeline import RAGPipeline

    monkeypatch.setattr(settings, "HYBRID_BM25_CANDIDATES", 0)  # no lexical store in a unit test
    rag = RAGPipeline()
    calls = []

    async def similarity_search(query, n_results, where=None):
        calls.append({"query": query, "n_results": n_results, "where": where})
        keep = [i for i, m in enumerate(CORPUS.metadatas) if not where or m["case_id"] == where["case_id"]["$eq"]]
        keep = list(reversed(keep))[:n_results]  # a fixed "dense" order
        return {"ids": [[CORPUS.ids[i] for i in keep]], "documents": [[CORPUS.documents[i] for i in keep]],
                "metadatas": [[CORPUS.metadatas[i] for i in keep]], "distances": [[0.01 * n for n in range(len(keep))]]}

    rag._embedder = SimpleNamespace(similarity_search=similarity_search)
    rag._reranker = AsyncMock()
    return rag, calls


async def _same(q, case_name=None):
    return q.question


async def test_dense_only_uses_production_dense_search_and_skips_everything_else(monkeypatch):
    rag, calls = _fake_rag(monkeypatch)
    monkeypatch.setattr(settings, "TOP_K_RETRIEVAL", 6)
    r = await DenseOnlySystem(rag, CORPUS, _same).retrieve(Q, 10)
    assert calls == [{"query": "arrest safeguards", "n_results": 10, "where": None}]  # >= depth, not the 6-passage pool
    assert r.ranked_ids == [f"case2__chunk_{i}" for i in range(11, 1, -1)]  # vector-distance order, untouched
    rag._reranker.rerank.assert_not_called()


async def test_dense_only_respects_case_scope(monkeypatch):
    rag, calls = _fake_rag(monkeypatch)
    r = await DenseOnlySystem(rag, CORPUS, _same).retrieve(replace_q(case_id="case1"), 10)
    assert calls[0]["where"] == {"case_id": {"$eq": "case1"}}
    assert r.ranked_ids and all(pid.startswith("case1__") for pid in r.ranked_ids)


def replace_q(**kw):
    return SimpleNamespace(**{**vars(Q), **kw})


async def test_hybrid_fusion_is_candidates_plus_rrf_without_rerank(monkeypatch):
    rag, _ = _fake_rag(monkeypatch)
    seen = {}
    real_fuse = rag._fuse_results

    def fuse(query, documents, dense_order):
        seen["fused"] = real_fuse(query, documents, dense_order)
        return seen["fused"]

    rag._fuse_results = fuse
    r = await HybridFusionSystem(rag, CORPUS, _same).retrieve(Q, 10)
    assert "fused" in seen
    rag._reranker.rerank.assert_not_called()
    assert r.details["candidates"] == settings.TOP_K_RETRIEVAL
    assert len(r.ranked_ids) == min(10, settings.TOP_K_RETRIEVAL)  # @10 over what the production pool holds


def test_ablation_builds_four_configurations_in_order(monkeypatch):
    rag, _ = _fake_rag(monkeypatch)
    systems = build_ablation_systems(rag, CORPUS, _same)
    assert [s.name for s in systems] == ["bm25", "dense", "hybrid_fusion", "hybrid"] == list(CONFIGS)
    with pytest.raises(ValueError):
        build_ablation_systems(rag, CORPUS, _same, ("bm25", "made_up"))


# ─── Categories and unsupported questions ────────────────────────────────────

def _dataset(questions):
    return Dataset(name="t", version="1", questions=tuple(questions), sha256="abc", description="Labels should be reviewed by a human")


def test_categories_follow_fixed_rules():
    texts = {"c__chunk_1": "arrest memo witness relative informed", "c__chunk_2": "unrelated text"}
    texts.update({f"c__chunk_{i}": "x" for i in range(3, 10)})
    ds = _dataset([
        Question("k", "Which arrest memo must a witness sign?", ("c__chunk_1",)),
        Question("p", "What principle did the bench lay down about remedies?", ("c__chunk_2",)),
        Question("m", "List every direction", tuple(f"c__chunk_{i}" for i in range(3, 9))),
    ])
    rec = cat.assign(ds, texts)
    assert "keyword_heavy" in rec["questions"]["k"]["categories"]
    assert "paraphrased" in rec["questions"]["p"]["categories"]
    assert "legal_principle" in rec["questions"]["p"]["categories"]
    assert "multi_passage" in rec["questions"]["m"]["categories"]  # 6 labelled passages
    assert rec == cat.assign(ds, texts)  # deterministic
    with pytest.raises(ValueError):
        cat.assign(ds, {})  # labels must exist in the corpus


def test_category_record_is_tied_to_the_dataset_version(tmp_path):
    ds = _dataset([Question("k", "arrest memo", ("c__chunk_1",))])
    path = tmp_path / "categories.json"
    sha = cat.save_record(path, cat.build_record(ds, {"c__chunk_1": "arrest memo"}, []))
    record, sha2 = cat.load_record(path, ds)
    assert sha == sha2 and record["rules_version"] == cat.CATEGORY_RULES_VERSION
    with pytest.raises(ValueError):
        cat.load_record(path, replace(ds, sha256="different"))


def test_unsupported_questions_are_excluded_when_the_corpus_mentions_them():
    unsupported = [{"id": "u1", "question": "?", "absent_terms": ["Puttaswamy"]},
                   {"id": "u2", "question": "?", "absent_terms": ["electoral bond"]}]
    hits = cat.check_absent(unsupported, ["... as held in K.S. PUTTASWAMY ...", "other"])
    assert hits == {"u1": ["Puttaswamy"], "u2": []}


# ─── Answer checks ───────────────────────────────────────────────────────────

def test_citation_checks():
    ev = ["a__chunk_1", "a__chunk_2", "a__chunk_3"]
    c = aq.citation_check("Held X [1], Y [2,7]. See [1994] 3 SCR 1.", ev, {"a__chunk_2"})
    assert c["markers"] == 3 and c["invalid_markers"] == 1  # [7] points at no passage; [1994] is not a marker
    assert c["cited_passages"] == ["a__chunk_1", "a__chunk_2"] and c["cited_labelled_relevant"] == 1
    assert c["missing_citations"] is False
    assert aq.citation_check("An answer with no citation.", ev, None)["missing_citations"] is True
    refusal = aq.citation_check(aq.REFUSAL_TEXT, ev, None)
    assert refusal["missing_citations"] is False and "cited_labelled_relevant" not in refusal
    assert aq.is_refusal(aq.REFUSAL_TEXT) and not aq.is_refusal("The court held that...")


def test_judge_output_is_validated():
    ok = aq.parse_judgement('noise {"correctness": "partial", "completeness": 0.5, "citations": [{"number": 1, '
                            '"verdict": "supported"}], "claims_total": 3, "claims_supported": 2, "reason": "r"} noise')
    assert ok["correctness"] == "partial" and ok["claims_supported"] == 2
    for bad in ['{"correctness": "great"}', "no json",
                '{"correctness": "correct", "completeness": 2, "citations": [], "claims_total": 1, "claims_supported": 1}',
                '{"correctness": "correct", "completeness": 1, "citations": [], "claims_total": 1, "claims_supported": 3}']:
        with pytest.raises(ValueError):
            aq.parse_judgement(bad)


async def test_llm_calls_retry_rate_limits_only():
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    attempts = {"n": 0}

    async def flaky():
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise RuntimeError("Error code: 429 - rate limit reached")
        return "ok"

    assert await aq.call_with_retry(flaky, sleep=fake_sleep) == ("ok", 3)
    assert sleeps == [8.0, 16.0]

    async def broken():
        raise ValueError("bad request")

    with pytest.raises(ValueError):
        await aq.call_with_retry(broken, sleep=fake_sleep)


async def test_generation_uses_the_production_prompt_and_citation_cleanup():
    captured = {}

    async def fake_generate(prompt, system_prompt=None):
        captured.update(prompt=prompt, system=system_prompt)
        return "The court held X [1] and Y [9]."

    from app.services.ai.prompt_templates import LEGAL_QA_SYSTEM

    out = await aq.generate("What was held?", [{"id": "a__chunk_1", "case_id": "a", "case_name": "A v B", "text": "passage text"}],
                            generate_text=fake_generate)
    assert captured["system"] == LEGAL_QA_SYSTEM
    assert "[Document 1]" in captured["prompt"] and "passage text" in captured["prompt"] and "What was held?" in captured["prompt"]
    assert out["answer"] == "The court held X [1] and Y ."  # invalid [9] removed, as in production
    assert out["raw_answer"].endswith("[9].")


def _row(qid, system, kind="supported", refused=False, error=None, judge=None, cited=0, markers=1, invalid=0, missing=False):
    return {"question_id": qid, "system": system, "kind": kind, "refused": refused, "error": error, "judge": judge,
            "end_to_end_ms": 1000.0, "generation_ms": 900.0,
            "citations": {"markers": markers, "invalid_markers": invalid, "cited_passages": ["p"] * cited,
                          "missing_citations": missing, **({"cited_labelled_relevant": cited} if kind == "supported" else {})}}


def test_answer_summary_keeps_failures_in_denominators():
    rows = [_row("q1", "hybrid"), _row("q2", "hybrid", error="TimeoutError"), _row("u1", "hybrid", kind="unsupported", refused=True),
            _row("u2", "hybrid", kind="unsupported")]
    s = aq.summarize_system(rows)
    assert s["answers"] == 4 and s["failed"] == 1
    assert s["refusal_rate_unsupported"] == 0.5
    assert s["false_refusal_rate_supported"] == 0.0  # 0 of 2 supported (the failed one stays in the denominator)


def test_human_grades_are_validated():
    good = "item_id,correctness,completeness,citations_supported,citations_total,notes\nitem-1,correct,1,2,2,ok\n"
    assert aq.parse_human_grades(good, {"item-1"})[0]["correctness"] == "correct"
    for bad in ["item_id,correctness\nitem-1,correct\n",
                "item_id,correctness,completeness\nitem-9,correct,1\n",
                "item_id,correctness,completeness\nitem-1,maybe,1\n",
                "item_id,correctness,completeness\nitem-1,correct,5\n"]:
        with pytest.raises(ValueError):
            aq.parse_human_grades(bad, {"item-1"})


# ─── Robustness helpers ──────────────────────────────────────────────────────

async def test_guarded_system_counts_errors_and_timeouts_instead_of_dropping():
    class Boom:
        name = "x"

        async def retrieve(self, q, depth):
            raise RuntimeError("store unavailable")

    class Slow:
        name = "y"

        async def retrieve(self, q, depth):
            await asyncio.sleep(1)

    g = rb.GuardedSystem(Boom())
    r = await g.retrieve(Q, 10)
    assert r.ranked_ids == [] and r.details["error"] == "error" and g.errors[0]["question_id"] == "q1"
    t = rb.GuardedSystem(Slow(), timeout_s=0.01)
    assert (await t.retrieve(Q, 10)).details["error"] == "timeout"


def test_judgment_level_scopes_single_judgment_questions_only():
    ds = _dataset([Question("one", "?", ("case1__chunk_1", "case1__chunk_2")),
                   Question("two", "?", ("case1__chunk_1", "case2__chunk_1"))])
    scoped = rb.scoped_dataset(ds)
    assert [(q.id, q.case_id) for q in scoped.questions] == [("one", "case1")]


# ─── Service: storage, validation, comparisons, reports ─────────────────────

@pytest.fixture
def results_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BENCHMARK_RESULTS_DIR", str(tmp_path))
    svc._active.clear()
    yield tmp_path
    svc._active.clear()


@pytest.mark.parametrize("bad", ["../x", "a/b", "..", "", "x" * 200])
def test_run_ids_cannot_escape_the_results_directory(results_dir, bad):
    with pytest.raises(svc.SuiteError):
        svc._run_dir("ablation", bad)


def test_unknown_suite_is_404(results_dir):
    with pytest.raises(svc.SuiteError) as err:
        svc.list_runs("not_a_suite")
    assert err.value.status == 404


def test_only_one_benchmark_at_a_time(results_dir, monkeypatch):
    assert svc.busy_reason() is None
    monkeypatch.setattr(runs, "active_run_id", lambda: "main-run")
    assert "main-comparison" in svc.busy_reason()


def test_interrupted_and_failed_runs_are_reported_as_such(results_dir):
    d = results_dir / "suites" / "ablation" / "20260101T000000Z-aaaaaa"
    d.mkdir(parents=True)
    (d / "status.json").write_text(json.dumps({"id": d.name, "suite": "ablation", "state": "running", "created_at": "x"}))
    run = svc.get_run("ablation", d.name)
    assert run["state"] == "interrupted" and "stopped" in run["error"]
    assert "results" not in run  # an incomplete run never shows results


def _qr(qid, system, r5, latency):
    return QuestionResult(qid, system, "?", None, ["p1"], ["p1"] if r5 else ["x"], latency,
                          {"recall@5": r5, "recall@10": r5, "rr@10": r5, "ndcg@10": r5}, 1 if r5 else None,
                          {"latency_samples_ms": [latency]})


def test_comparisons_are_paired_and_include_latency():
    results = [_qr(f"q{i}", "bm25", 0.0, 50) for i in range(12)] + [_qr(f"q{i}", "hybrid", 1.0, 300) for i in range(12)]
    comps = {c["key"]: c for c in svc.compare(results, "bm25", "hybrid")}
    assert comps["recall@5"]["verdict"] == "better" and comps["recall@5"]["n"] == 12
    assert comps["latency_ms"]["verdict"] == "worse"  # slower is reported, not hidden
    run = {"results": {"comparisons": list(comps.values())}}
    assert {c["key"] for c in svc.wins("ablation", run)} == {"recall@5", "recall@10", "rr@10", "ndcg@10"}


def test_validation_rejects_bad_requests(results_dir, monkeypatch):
    monkeypatch.setattr(runs, "get_dataset", lambda dataset_id, corpus: _dataset([Question("q", "?", ("c__chunk_1",))]))
    with pytest.raises(svc.SuiteError):
        svc.validate("ablation", {"dataset_id": "d", "configs": ["bm25", "nope"]}, CORPUS)
    with pytest.raises(svc.SuiteError):
        svc.validate("answer_quality", {"dataset_id": "d", "judge": "llm", "judge_model": "some-other-model"}, CORPUS)
    with pytest.raises(svc.SuiteError):
        svc.validate("robustness", {"dataset_id": "d", "trials": 9}, CORPUS)
    v = svc.validate("ablation", {"dataset_id": "d", "configs": ["hybrid", "bm25"]}, CORPUS)
    assert v["configs"] == ["bm25", "hybrid"]  # always A-D order


def test_result_files_round_trip_and_blind_key_is_never_downloadable(results_dir):
    d = results_dir / "suites" / "answer_quality" / "20260101T000000Z-bbbbbb"
    d.mkdir(parents=True)
    svc._write_json(d / "results.json", {"suite": "answer_quality", "ü": "unicode"})
    assert json.loads((d / "results.json").read_text(encoding="utf-8"))["ü"] == "unicode"
    (d / "blind_key.json").write_text("{}")
    with pytest.raises(svc.SuiteError):
        svc.download_path("answer_quality", d.name, "blind_key.json")
    assert svc.download_path("answer_quality", d.name, "results.json").name == "results.json"


def test_review_packet_hides_which_system_wrote_each_answer(results_dir):
    d = results_dir / "suites" / "answer_quality" / "r1"
    d.mkdir(parents=True)
    rows = [{"question_id": "q1", "system": s, "answer": f"answer from {s}", "evidence_ids": ["c__chunk_1"]} for s in ("bm25", "hybrid")]
    svc._write_review_packet(d, "r1", rows, [{"id": "q1", "question": "?", "relevant": ["c__chunk_1"]}], {"c__chunk_1": "text"})
    packet = (d / "review_packet.csv").read_text(encoding="utf-8")
    assert "bm25" not in packet.split("answer from")[0] and "hybrid" not in packet.replace("answer from hybrid", "")
    key = json.loads((d / "blind_key.json").read_text())
    assert sorted(v["system"] for v in key.values()) == ["bm25", "hybrid"]


def test_human_grades_upload_computes_agreement(results_dir):
    d = results_dir / "suites" / "answer_quality" / "r2"
    d.mkdir(parents=True)
    (d / "status.json").write_text(json.dumps({"state": "completed"}))
    (d / "blind_key.json").write_text(json.dumps({"item-a": {"question_id": "q1", "system": "bm25"},
                                                   "item-b": {"question_id": "q1", "system": "hybrid"}}))
    (d / "results.json").write_text(json.dumps({"per_question": [
        {"question_id": "q1", "system": "bm25", "judge": {"correctness": "incorrect"}},
        {"question_id": "q1", "system": "hybrid", "judge": {"correctness": "correct"}}]}))
    with pytest.raises(svc.SuiteError):
        svc.save_human_grades("r2", b"item_id,correctness,completeness\nitem-z,correct,1\n")
    out = svc.save_human_grades("r2", b"item_id,correctness,completeness\nitem-a,incorrect,0\nitem-b,correct,1\n")
    assert out["status"] == "evaluated" and out["agreement_with_judge"]["raw_agreement"] == 1.0
    assert out["systems"]["hybrid"]["correct_rate"] == 1.0


def test_report_and_run_config_record_provenance(results_dir):
    ds = _dataset([Question("q", "?", ("c__chunk_1",))])
    prov = svc.label_provenance(ds)
    assert prov["dataset_sha256"] == "abc" and prov["human_reviewed"] is False
    d = results_dir / "suites" / "ablation" / "r3"
    d.mkdir(parents=True)
    (d / "status.json").write_text(json.dumps({"id": "r3", "state": "completed", "created_at": "2026"}))
    (d / "run_config.json").write_text(json.dumps({"dataset": {"name": "t", "version": "1", "questions": 1, "sha256": "abc"},
                                                   "corpus": {"passages": 24, "judgments": {"a": 1}, "sha256": "def"},
                                                   "labels": prov, "git": {"commit": "123", "dirty": True}}))
    results = [_qr("q1", "bm25", 0.0, 50), _qr("q1", "hybrid", 1.0, 300)]
    (d / "results.json").write_text(json.dumps({"aggregates": svc._aggregates(results), "config_labels": {"bm25": "A", "hybrid": "D"},
                                                "comparisons": svc.compare(results, "bm25", "hybrid")}))
    report = svc.build_report("ablation", "r3")
    assert "sha256 abc" in report and "Git: 123" in report and "Limitations" in report
    assert "No metric in this run shows a clear win" in report  # one question cannot be a clear win


# ─── Authorization ───────────────────────────────────────────────────────────

async def test_starting_cancelling_and_grading_need_run_permission(results_dir, monkeypatch):
    from app.api.v1.endpoints import benchmark_suites as ep

    monkeypatch.setattr(settings, "BENCHMARK_RUNS_ADMIN_ONLY", True)
    member = SimpleNamespace(id="u1", is_admin=False)
    with pytest.raises(HTTPException) as err:
        await ep.start_suite_run("ablation", ep.SuiteRunRequest(dataset_id="d"), current_user=member)
    assert err.value.status_code == 403
    with pytest.raises(HTTPException) as err:
        await ep.cancel_suite_run("ablation", "r1", current_user=member)
    assert err.value.status_code == 403
    with pytest.raises(HTTPException) as err:
        await ep.upload_human_grades("r1", file=SimpleNamespace(read=AsyncMock(return_value=b"")), current_user=member)
    assert err.value.status_code == 403
    cfg = await ep.suites_config(current_user=member)
    assert cfg["can_run"] is False and [s["id"] for s in cfg["suites"]] == list(svc.SUITES)



def test_rounding_noise_at_zero_is_not_a_clear_win(results_dir):
    """Seen in run 20261026T135032Z-f89f39: a Recall@5 interval of
    [1.7e-17, 0.207] was called a clear win. A bound that is zero up to
    rounding is zero: inconclusive."""
    noisy = {"n": 29, "ci_low": 1.7227598657976568e-17, "ci_high": 0.2069, "mean_difference": 0.1057}
    assert stats.verdict(noisy) == "inconclusive"
    assert stats.verdict({**noisy, "ci_low": 0.004}) == "better"
    assert stats.verdict({"n": 29, "ci_low": -0.2, "ci_high": -1e-17}) == "inconclusive"
    # Stored runs are re-judged on read, without rewriting the file.
    d = results_dir / "suites" / "robustness" / "r9"
    d.mkdir(parents=True)
    stored = {"levels": {"judgment": {"comparisons": [{"metric": "Recall@5", "key": "recall@5", "baseline": "bm25",
              "candidate": "hybrid", "higher_is_better": True, "verdict": "better", **noisy}]}}}
    (d / "status.json").write_text(json.dumps({"id": "r9", "state": "completed", "created_at": "x"}))
    (d / "results.json").write_text(json.dumps(stored))
    run = svc.get_run("robustness", "r9")
    assert run["results"]["levels"]["judgment"]["comparisons"][0]["verdict"] == "inconclusive"
    assert svc.wins("robustness", run) == []
    assert json.loads((d / "results.json").read_text())["levels"]["judgment"]["comparisons"][0]["verdict"] == "better"
