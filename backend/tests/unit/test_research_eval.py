"""The research evaluation code: metrics, gold/prediction alignment, the
synthetic generator's gold relations, automatic answer scoring, and the
validity of the draft gold files."""

import json
from datetime import date
from pathlib import Path

import pytest

from benchmarks.research import synthetic
from benchmarks.research.ablation import score
from benchmarks.research.metrics import align_events, pairwise_order_accuracy, per_class, prf, set_prf
from benchmarks.retrieval.metrics import ndcg_at_k

DATA = Path(__file__).resolve().parents[2] / "benchmarks" / "research" / "data"


def pred(eid, etype, d, precision, chunk):
    return {"event_id": eid, "event_type": etype, "event_date": d, "date_precision": precision,
            "source_passage": {"chunk_index": chunk}}


def test_prf_and_macro_f1():
    assert prf(2, 1, 1) == {"precision": 0.6667, "recall": 0.6667, "f1": 0.6667, "tp": 2, "fp": 1, "fn": 1}
    m = per_class(["A", "A", "B"], ["A", "B", "B"], ["A", "B"])
    assert m["accuracy"] == pytest.approx(0.6667, abs=1e-4)
    assert m["macro_f1"] == pytest.approx((0.6667 + 0.6667) / 2, abs=1e-3)


def test_alignment_strict_vs_lenient_dates():
    gold = [{"id": "G1", "type": "PUBLICATION", "date": "1986-07", "precision": "month", "chunk": 1}]
    p = [pred("E1", "PUBLICATION", "1986-07-22", "day", 1)]
    assert align_events(gold, p, strict=True) == {}
    assert align_events(gold, p, strict=False)["G1"]["event_id"] == "E1"


def test_alignment_requires_type_and_place_for_undated_events():
    gold = [{"id": "G1", "type": "ORDER_PASSED", "date": None, "precision": "unknown", "chunk": 10}]
    assert align_events(gold, [pred("E1", "ORDER_PASSED", None, "unknown", 30)], strict=False) == {}
    assert align_events(gold, [pred("E1", "HEARING", None, "unknown", 10)], strict=False) == {}
    assert "G1" in align_events(gold, [pred("E1", "ORDER_PASSED", None, "unknown", 11)], strict=False)


def test_alignment_is_one_to_one():
    gold = [{"id": "G1", "type": "HEARING", "date": "1983-03-31", "precision": "day", "chunk": 1},
            {"id": "G2", "type": "HEARING", "date": "1983-03-31", "precision": "day", "chunk": 2}]
    al = align_events(gold, [pred("E1", "HEARING", "1983-03-31", "day", 1)], strict=True)
    assert list(al) == ["G1"]


def test_set_prf_and_pairwise_order():
    assert set_prf({"a", "b"}, {"b", "c"})["f1"] == 0.5
    assert pairwise_order_accuracy(["a", "b", "c"], {"a": 0, "b": 1, "c": 2}) == 1.0
    assert pairwise_order_accuracy(["a", "b", "c"], {"a": 0, "c": 1, "b": 2}) == pytest.approx(2 / 3)
    assert pairwise_order_accuracy(["a", "b"], {"a": 0}) == 0.0


def test_ndcg():
    assert ndcg_at_k(["x", "a"], {"a"}, 10) == pytest.approx(1 / __import__("math").log2(3))
    assert ndcg_at_k(["a", "b"], {"a", "b"}, 10) == 1.0
    assert ndcg_at_k(["x"], {"a"}, 10) == 0.0


def test_synthetic_gold_relations_follow_the_text():
    ev = {
        "S1": synthetic.SynEvent("S1", "ARREST", date(2000, 1, 5), "2000-01-05", "day"),
        "S2": synthetic.SynEvent("S2", "RELEASE", date(2000, 6, 1), "2000", "year"),
        "S3": synthetic.SynEvent("S3", "HEARING", date(2001, 2, 1), None, "unknown", ("AFTER", "S1")),
        "S4": synthetic.SynEvent("S4", "ORDER_PASSED", date(2000, 1, 5), None, "unknown", ("SIMULTANEOUS", "S1")),
    }
    g = synthetic.gold_relation
    assert g(ev["S1"], ev["S2"], ev) == "UNDETERMINED"  # 5 Jan 2000 vs "2000"
    assert g(ev["S3"], ev["S1"], ev) == "AFTER"  # stated by "Thereafter"
    assert g(ev["S3"], ev["S2"], ev) == "UNDETERMINED"  # only known to be after S1
    assert g(ev["S4"], ev["S1"], ev) == "SIMULTANEOUS"
    assert g(ev["S4"], ev["S3"], ev) == "BEFORE"


def test_synthetic_generation_is_deterministic():
    a, b = synthetic.generate(3, seed=11), synthetic.generate(3, seed=11)
    assert [d.text for d in a] == [d.text for d in b]
    assert all(d.questions for d in a)


@pytest.mark.parametrize("q,answer,ok", [
    ({"category": "factual", "must_contain": [["Singhvi"]]}, "Dr. A.M. Singhvi assisted the Court.", True),
    ({"category": "temporal", "expect_date": "1977-02-18"}, "The report was made on 18.2.77 [3].", True),
    ({"category": "temporal", "expect_date": "1977-02-18"}, "The report was made in 1978.", False),
    ({"category": "temporal", "expect_gap": ["5248", "14 years"]}, "It took more than 14 years.", True),
    ({"category": "temporal", "expect_gap": ["14 years"]}, "a period of **14 years, 4 months**", True),
    ({"category": "unanswerable"}, "The judgment does not mention any appeal.", True),
    ({"category": "unanswerable"}, "The appeal was filed on 3 May 1984.", False),
])
def test_automatic_answer_scoring(q, answer, ok):
    assert score(q, answer)["correct"] is ok


def test_multi_event_scoring_reports_date_recall():
    q = {"category": "multi_event", "expect_dates": ["1968-06-03", "1977-02-18"]}
    s = score(q, "He was acquitted on June 3, 1968.")
    assert s["date_recall"] == 0.5 and s["correct"] is False


def test_gold_files_are_marked_draft_and_consistent():
    for name in ("event_gold.json", "temporal_qa_gold.json", "claims_gold.json", "qa_benchmark.json"):
        spec = json.loads((DATA / name).read_text(encoding="utf-8"))
        assert spec["annotation_status"].startswith("DRAFT") and spec["reviewed_by"] is None
    gold = json.loads((DATA / "event_gold.json").read_text(encoding="utf-8"))
    ids = {d["key"]: {e["id"] for e in d["events"]} for d in gold["documents"]}
    for d in gold["documents"]:
        for r in d["relations"]:
            assert r["a"] in ids[d["key"]] and r["b"] in ids[d["key"]]
    qa = json.loads((DATA / "temporal_qa_gold.json").read_text(encoding="utf-8"))
    for q in qa["questions"]:
        for e in q["gold"].get("events", []):
            assert e in ids[q["doc"]], (q["id"], e)
    held = json.loads((DATA / "heldout_gold.json").read_text(encoding="utf-8"))
    assert held["annotation_status"].startswith("DRAFT") and held["reviewed_by"] is None
    hids = {e["id"] for e in held["documents"][0]["events"]}
    assert all(r["a"] in hids and r["b"] in hids for r in held["documents"][0]["relations"])
    assert all(e in hids for q in held["questions"] for e in q["gold"].get("events", []))
    claims = json.loads((DATA / "claims_gold.json").read_text(encoding="utf-8"))
    assert {i["gold"] for i in claims["items"]} == {"SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED"}


async def test_ablation_resumes_refuses_mixed_code_and_reports_completeness(tmp_path, monkeypatch):
    """No LLM: _run is faked. A checkpoint from another commit is refused;
    a resumed run skips saved questions and reports every expected id."""
    from types import SimpleNamespace

    from benchmarks.research import ablation

    calls = []

    async def fake_run(rag, q, case, retries=6):
        calls.append(q["id"])
        return SimpleNamespace(answer="The petitioner was released [1].", sufficient_context=True,
                               temporal=None, verification=None)

    async def no_sleep(_):
        return None

    monkeypatch.setattr(ablation, "_run", fake_run)
    monkeypatch.setattr(ablation, "EmbeddingService", lambda: SimpleNamespace())
    monkeypatch.setattr(ablation.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(ablation, "_code_commit", lambda: "abc123")
    ck = tmp_path / "ablation_checkpoint.json"

    first = await ablation.run_ablation(None, limit=2, pause_s=0, checkpoint=ck)
    assert first["completeness"]["completed_questions"] == 2 and first["completeness"]["missing"] == []
    assert len(calls) == 2 * len(ablation.GENERATION_CONFIGS)

    calls.clear()
    resumed = await ablation.run_ablation(None, limit=3, pause_s=0, checkpoint=ck)
    assert {c for c in calls} == {resumed["rows"][2]["id"]}  # only the new question ran
    assert resumed["completeness"]["expected_questions"] == 3 and resumed["completeness"]["missing"] == []
    assert set(resumed["completeness"]["configs_per_question"][resumed["rows"][0]["id"]]) == set(ablation.CONFIG_ORDER)

    monkeypatch.setattr(ablation, "_code_commit", lambda: "def456")
    with pytest.raises(RuntimeError, match="must not be mixed"):
        await ablation.run_ablation(None, limit=3, pause_s=0, checkpoint=ck)


def _review_csv(path, rows):
    import csv

    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["key", "verdict", "correction", "notes"])
        w.writerows(rows)


def test_human_review_import_records_verdicts_and_only_reviewer_corrections(tmp_path, monkeypatch):
    import shutil

    from benchmarks.research import review

    data = tmp_path / "data"
    shutil.copytree(DATA, data)  # never touch the real gold files
    monkeypatch.setattr(review, "DATA", data)
    folder = tmp_path / "review"
    folder.mkdir()
    _review_csv(folder / "4_claims.csv", [
        ["claims_gold.json#v01", "correct", "", "ok"],
        ["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "Jailor vs SP is a role error"],
        ["claims_gold.json#v09", "uncertain", "", "ambiguous date format"],
        ["claims_gold.json#v10", "", "", ""],  # not reviewed: left alone
    ])
    res = review.import_review(folder, reviewer="Test Reviewer")
    assert res == {"recorded": 3, "corrections": 1,
                   "status": {"claims_gold.json": "DRAFT - HUMAN REVIEW IN PROGRESS (3/39 items)"}}
    spec = json.loads((data / "claims_gold.json").read_text(encoding="utf-8"))
    items = {i["id"]: i for i in spec["items"]}
    assert items["v08"]["gold"] == "PARTIALLY_SUPPORTED"
    assert items["v08"]["human_review"]["verdict"] == "incorrect"
    assert items["v01"]["gold"] == "SUPPORTED" and "human_review" not in items["v10"]
    assert spec["changelog"][-1]["change"] == {"gold": {"old": "UNSUPPORTED", "new": "PARTIALLY_SUPPORTED"}}
    assert spec["reviewed_by"] is None  # not every item reviewed yet
    assert (folder / "review_log.json").exists()


@pytest.mark.parametrize("row,msg", [
    (["claims_gold.json#v01", "maybe", "", ""], "not one of"),
    (["claims_gold.json#v01", "correct", "gold=UNSUPPORTED", ""], "needs verdict 'incorrect'"),
    (["claims_gold.json#v01", "incorrect", "perturbation=none", ""], "cannot be corrected"),
])
def test_human_review_import_rejects_bad_input_before_writing(tmp_path, monkeypatch, row, msg):
    import shutil

    from benchmarks.research import review

    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    monkeypatch.setattr(review, "DATA", data)
    before = (data / "claims_gold.json").read_text(encoding="utf-8")
    folder = tmp_path / "review"
    folder.mkdir()
    _review_csv(folder / "4_claims.csv", [row])
    with pytest.raises(ValueError, match=msg):
        review.import_review(folder, reviewer="R")
    assert (data / "claims_gold.json").read_text(encoding="utf-8") == before
