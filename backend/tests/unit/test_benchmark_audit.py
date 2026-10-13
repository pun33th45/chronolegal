"""Benchmark audit regressions: percentile definition, metric edge cases, a
failed query never being dropped silently, and the code-version record that
says whether a run used the code on disk. Fakes only — no models, vector
store or database."""

import math
import time
from types import SimpleNamespace

import pytest

from benchmarks.retrieval import runner
from benchmarks.retrieval.metrics import first_relevant_rank, recall_at_k, reciprocal_rank_at_k
from benchmarks.retrieval.runner import _pct, aggregate, code_record, run_benchmark


def textbook_nearest_rank(values, p):
    v = sorted(values)
    return v[math.ceil(p * len(v)) - 1]


@pytest.mark.parametrize("n", [1, 2, 7, 10, 13, 19, 20, 29, 30, 31, 100])
def test_p95_is_the_nearest_rank_percentile(n):
    values = [float(i) for i in range(1, n + 1)]
    assert _pct(values, 0.95) == textbook_nearest_rank(values, 0.95)


def test_p95_for_13_values_is_the_13th_not_the_12th():
    # The old round(p*(n-1)) form returned 12.0 here.
    assert _pct([float(i) for i in range(1, 14)], 0.95) == 13.0


def test_percentile_of_nothing_is_an_error_not_zero():
    with pytest.raises(ValueError):
        _pct([], 0.95)


def test_metric_edge_cases():
    rel = ["a", "b", "c"]
    # Multiple relevant passages: recall is the share found, MRR uses the first.
    assert recall_at_k(["x", "b", "a"], rel, 10) == pytest.approx(2 / 3)
    assert reciprocal_rank_at_k(["x", "b", "a"], rel, 10) == 0.5
    # Nothing relevant retrieved: zero recall and RR, and no rank (None, not 0).
    assert recall_at_k(["x", "y"], rel, 10) == 0.0
    assert reciprocal_rank_at_k(["x", "y"], rel, 10) == 0.0
    assert first_relevant_rank(["x", "y"], rel, 10) is None
    # Duplicate IDs count once, at their best position, and do not inflate recall.
    assert recall_at_k(["a", "a", "a"], rel, 10) == pytest.approx(1 / 3)
    assert first_relevant_rank(["x", "x", "b"], rel, 10) == 2
    # A relevant passage below the cutoff does not count.
    assert recall_at_k([f"n{i}" for i in range(10)] + ["a"], rel, 10) == 0.0
    # An empty ranked list (a system that returned nothing) scores zero, not an error.
    assert recall_at_k([], rel, 10) == 0.0 and first_relevant_rank([], rel, 10) is None
    # A question without relevant passages cannot be scored.
    with pytest.raises(ValueError):
        recall_at_k(["a"], [], 10)


class Boom:
    name = "hybrid"

    async def retrieve(self, question, depth):
        raise RuntimeError("model failed")


@pytest.mark.asyncio
async def test_a_failed_query_fails_the_run_instead_of_being_dropped():
    q = SimpleNamespace(id="q1", question="?", case_id=None, relevant_passage_ids=("a",))
    with pytest.raises(RuntimeError):
        await run_benchmark(SimpleNamespace(questions=[q]), [Boom()])


def test_aggregate_averages_every_question_and_counts_hits():
    def res(qid, r10, rank, lat):
        return runner.QuestionResult(qid, "s", "?", None, ["a"], [], lat,
                                     {"recall@5": r10, "recall@10": r10, "rr@10": (1 / rank) if rank else 0.0}, rank)
    rows = aggregate([res("q1", 1.0, 1, 10.0), res("q2", 0.0, None, 30.0), res("q3", 0.5, 4, 20.0)])
    (row,) = rows
    assert row["questions"] == 3
    assert row["recall@10"] == round((1.0 + 0.0 + 0.5) / 3, 4)
    assert row["mrr@10"] == round((1.0 + 0.0 + 0.25) / 3, 4)
    assert row["questions_with_hit@10"] == 2  # the miss is counted as a question, not dropped
    assert row["latency_ms_median"] == 20.0 and row["latency_ms_p95"] == 30.0


def test_code_record_flags_files_changed_after_the_process_started():
    stale = code_record(started=time.time() - 10 * 365 * 86400)  # a process "started" years ago
    assert stale["code_matches_disk"] is False and stale["modified_after_process_start"]
    fresh = code_record(started=time.time() + 3600)  # started after every file was written
    assert fresh["code_matches_disk"] is True and fresh["modified_after_process_start"] == []
    assert set(fresh["files"]) == set(runner.CODE_FILES)
    assert all(len(v["sha256"]) == 16 for v in fresh["files"].values() if v)


def test_code_record_says_unknown_rather_than_guessing(monkeypatch):
    monkeypatch.setattr(runner, "_process_started", lambda: None)
    rec = code_record()
    assert rec["process_started"] is None and rec["code_matches_disk"] is None
    assert rec["modified_after_process_start"] is None


def test_build_config_records_the_code_and_lexical_candidate_setting():
    settings = SimpleNamespace(HYBRID_BM25_CANDIDATES=12, TOP_K_RETRIEVAL=12, TOP_K_RERANKED=5)
    ds = SimpleNamespace(name="d", version="1", path="p", sha256="x", questions=[])
    corpus = SimpleNamespace(collection_name="c", ids=[], documents=[], metadatas=[])
    cfg = runner.build_config(settings, ds, corpus, rewrite_mode="off", depth=10)
    assert "code" in cfg and "files" in cfg["code"]
    assert cfg["settings"]["HYBRID_BM25_CANDIDATES"] == 12


def test_build_config_records_an_absolute_dataset_path(tmp_path, monkeypatch):
    """A run saved by the CLI must find its dataset again from any directory."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "q.json").write_text("{}", encoding="utf-8")
    settings = SimpleNamespace()
    ds = SimpleNamespace(name="d", version="1", path="q.json", sha256="x", questions=[])
    corpus = SimpleNamespace(collection_name="c", ids=[], documents=[], metadatas=[])
    cfg = runner.build_config(settings, ds, corpus, rewrite_mode="off", depth=10)
    from pathlib import Path

    assert Path(cfg["dataset"]["path"]).is_absolute() and Path(cfg["dataset"]["path"]).name == "q.json"


# ─── Answer-quality evaluation linked to a retrieval run ────────────────────


def _answer_eval_root(tmp_path, monkeypatch):
    import json as _json

    from app.core.config import settings
    from app.services import benchmark_runs as svc

    monkeypatch.setattr(settings, "BENCHMARK_RESULTS_DIR", str(tmp_path))
    run_a = tmp_path / "set1" / "exp_A_x"
    run_b = tmp_path / "set1" / "exp_B_y"
    run_a.mkdir(parents=True)
    run_b.mkdir(parents=True)
    (tmp_path / "set1" / "answer_eval").mkdir()
    summary = {"status": "evaluated", "label": "AI-graded (blind)", "retrieval_run": str(run_a),
               "sample": {"questions": 12}, "systems": {"bm25": {"correct": 3}, "hybrid": {"correct": 5}},
               "human_review": "pending", "secret_field": "not exposed"}
    (tmp_path / "set1" / "answer_eval" / "summary.json").write_text(_json.dumps(summary), encoding="utf-8")
    return svc, run_a, run_b


def test_answer_quality_is_linked_only_to_its_own_retrieval_run(tmp_path, monkeypatch):
    svc, run_a, run_b = _answer_eval_root(tmp_path, monkeypatch)
    linked = svc.answer_quality(run_a)
    assert linked["status"] == "evaluated" and linked["systems"]["hybrid"]["correct"] == 5
    assert "secret_field" not in linked  # only the documented fields
    other = svc.answer_quality(run_b)
    assert other["status"] == "pending" and "systems" not in other  # never a score for an unevaluated run


def test_answer_quality_reports_an_unreadable_summary_as_failed(tmp_path, monkeypatch):
    svc, run_a, _ = _answer_eval_root(tmp_path, monkeypatch)
    (tmp_path / "set1" / "answer_eval" / "summary.json").write_text("{not json", encoding="utf-8")
    assert svc.answer_quality(run_a)["status"] == "failed"


def test_answer_quality_with_unknown_status_is_not_shown_as_evaluated(tmp_path, monkeypatch):
    import json as _json

    svc, run_a, _ = _answer_eval_root(tmp_path, monkeypatch)
    p = tmp_path / "set1" / "answer_eval" / "summary.json"
    data = _json.loads(p.read_text(encoding="utf-8"))
    data["status"] = "probably fine"
    p.write_text(_json.dumps(data), encoding="utf-8")
    assert svc.answer_quality(run_a)["status"] == "failed"


def test_several_answer_evaluations_per_dataset_folder_link_to_their_own_runs(tmp_path, monkeypatch):
    import json as _json

    svc, run_a, run_b = _answer_eval_root(tmp_path, monkeypatch)
    second = tmp_path / "set1" / "answer_eval_run_b"
    second.mkdir()
    (second / "summary.json").write_text(_json.dumps({
        "status": "evaluated", "retrieval_run": str(run_b), "sample": {"questions": 12},
        "systems": {"bm25": {"correct": 1}, "hybrid": {"correct": 2}}}), encoding="utf-8")
    assert svc.answer_quality(run_a)["systems"]["hybrid"]["correct"] == 5
    assert svc.answer_quality(run_b)["systems"]["hybrid"]["correct"] == 2


def _evidence_setup(tmp_path, monkeypatch, other_top5):
    """An evaluation done on run_a, and run_b whose saved top-5 is other_top5."""
    import csv as _csv
    import json as _json

    svc, run_a, run_b = _answer_eval_root(tmp_path, monkeypatch)
    for run in (run_a, run_b):
        (run / "run_config.json").write_text(_json.dumps({"dataset": {"sha256": "D"}, "corpus": {"sha256": "C"}}), encoding="utf-8")
    top5 = {"bm25": ["p1", "p2", "p3", "p4", "p5"], "hybrid": ["p9", "p1", "p8", "p2", "p7"]}
    with open(run_b / "per_question.csv", "w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["question_id", "system", "ranked_ids"])
        for system, ids in other_top5.items():
            w.writerow(["q1", system, "|".join(ids + ["extra1", "extra2"])])
    summary_path = tmp_path / "set1" / "answer_eval" / "summary.json"
    data = _json.loads(summary_path.read_text(encoding="utf-8"))
    data.update(dataset_sha256="D", corpus_sha256="C", context_passages=5, evidence={"q1": top5})
    summary_path.write_text(_json.dumps(data), encoding="utf-8")
    return svc, run_b, top5


def test_evaluation_applies_to_a_run_with_identical_evidence(tmp_path, monkeypatch):
    top5 = {"bm25": ["p1", "p2", "p3", "p4", "p5"], "hybrid": ["p9", "p1", "p8", "p2", "p7"]}
    svc, run_b, _ = _evidence_setup(tmp_path, monkeypatch, top5)
    aq = svc.answer_quality(run_b)
    assert aq["status"] == "evaluated" and aq["applies_via"]["run"] == "exp_A_x"
    assert "exactly the same top 5 passages" in aq["applies_via"]["reason"]


def test_evaluation_does_not_apply_when_any_evidence_differs(tmp_path, monkeypatch):
    changed = {"bm25": ["p1", "p2", "p3", "p4", "p5"], "hybrid": ["p9", "p1", "p8", "p7", "p2"]}  # order differs
    svc, run_b, _ = _evidence_setup(tmp_path, monkeypatch, changed)
    assert svc.answer_quality(run_b)["status"] == "pending"


def test_evaluation_does_not_apply_on_a_different_corpus(tmp_path, monkeypatch):
    import json as _json

    top5 = {"bm25": ["p1", "p2", "p3", "p4", "p5"], "hybrid": ["p9", "p1", "p8", "p2", "p7"]}
    svc, run_b, _ = _evidence_setup(tmp_path, monkeypatch, top5)
    (run_b / "run_config.json").write_text(_json.dumps({"dataset": {"sha256": "D"}, "corpus": {"sha256": "OTHER"}}), encoding="utf-8")
    assert svc.answer_quality(run_b)["status"] == "pending"
