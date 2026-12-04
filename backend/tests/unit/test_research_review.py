"""The human-review importer and the report's label-status section.

Every test works on a temporary copy of the gold files; a module fixture checks
that the real gold files are byte-for-byte unchanged afterwards."""

import csv
import hashlib
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from benchmarks.research import report, review

REAL = Path(__file__).resolve().parents[2] / "benchmarks" / "research" / "data"
TODAY = date.today().isoformat()


def _hashes(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.json"))}


@pytest.fixture(scope="module", autouse=True)
def real_gold_untouched():
    before = _hashes(REAL)
    yield
    assert _hashes(REAL) == before, "a test modified the real gold files"


@pytest.fixture
def data(tmp_path, monkeypatch):
    d = tmp_path / "data"
    shutil.copytree(REAL, d)
    monkeypatch.setattr(review, "DATA", d)
    return d


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "review"
    f.mkdir()
    return f


def write(folder: Path, name: str, rows, header=("key", "verdict", "correction", "notes")):
    with (folder / name).open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def load(data: Path, name: str) -> dict:
    return json.loads((data / name).read_text(encoding="utf-8"))


def claim(data, cid):
    return next(i for i in load(data, "claims_gold.json")["items"] if i["id"] == cid)


def event(data, eid, name="event_gold.json"):
    return next(e for d in load(data, name)["documents"] for e in d["events"] if e["id"] == eid)


def tq(data, qid):
    return next(q for q in load(data, "temporal_qa_gold.json")["questions"] if q["id"] == qid)


def e2e(data, qid):
    return next(q for q in load(data, "qa_benchmark.json")["questions"] if q["id"] == qid)


def run(folder, reviewer="Alice", review_date=TODAY, **kw):
    return review.import_review(folder, reviewer, review_date=review_date, **kw)


def assert_rejected(folder, data, match, **kw):
    before = _hashes(data)
    with pytest.raises(ValueError, match=match):
        run(folder, **kw)
    assert _hashes(data) == before
    assert not (folder / "review_log.json").exists() and not (folder / "gold_backups").exists()


# ---------------------------------------------------------------- core behaviour

def test_records_verdicts_and_changes_only_reviewer_corrections(data, folder):
    untouched = {f: (data / f).read_bytes() for f in ("event_gold.json", "heldout_gold.json", "temporal_qa_gold.json",
                                                      "qa_benchmark.json")}
    write(folder, "4_claims.csv", [
        ["claims_gold.json#v01", "correct", "", "ok"],
        ["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "role error"],
        ["claims_gold.json#v09", "uncertain", "", "ambiguous date format"],
        ["claims_gold.json#v10", "", "", ""],
    ])
    old_v08 = claim(data, "v08")["gold"]
    res = run(folder)
    assert (res["recorded"], res["corrections"], res["uncertain"]) == (3, 1, 1)
    assert res["status"] == {"claims_gold.json":
                             "DRAFT - HUMAN REVIEW IN PROGRESS (1 confirmed, 1 corrected, 1 uncertain, 36 unreviewed of 39)"}
    assert claim(data, "v08")["gold"] == "PARTIALLY_SUPPORTED"
    assert claim(data, "v08")["ai_draft_original"] == {"gold": old_v08}
    assert claim(data, "v01")["gold"] == "SUPPORTED" and "ai_draft_original" not in claim(data, "v01")
    assert "review_history" not in claim(data, "v10") and "human_review" not in claim(data, "v10")
    spec = load(data, "claims_gold.json")
    assert spec["changelog"][-1]["change"] == {"gold": {"old": old_v08, "new": "PARTIALLY_SUPPORTED"}}
    assert spec["reviewed_by"] is None
    for f, b in untouched.items():
        assert (data / f).read_bytes() == b
    assert len(json.loads((folder / "review_log.json").read_text(encoding="utf-8"))["imports"]) == 1


def test_import_changes_nothing_but_the_reviewed_items(data, folder):
    before = load(data, "claims_gold.json")
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", ""]])
    run(folder)
    after = load(data, "claims_gold.json")
    for b, a in zip(before["items"], after["items"]):
        if b["id"] != "v08":
            assert a == b
        else:
            extra = {"review_history", "human_review", "ai_draft_original"}
            assert {k: v for k, v in a.items() if k not in extra} == dict(b, gold="PARTIALLY_SUPPORTED")
    head = {k: v for k, v in after.items() if k not in ("items", "changelog", "annotation_status")}
    assert head == {k: v for k, v in before.items() if k not in ("items", "changelog", "annotation_status")}
    assert (data / "claims_gold.json").read_bytes().endswith(b"\n")


def test_uncertain_never_counts_as_reviewed(data, folder):
    ids = [i["id"] for i in load(data, "claims_gold.json")["items"]]
    write(folder, "4_claims.csv", [[f"claims_gold.json#{i}", "uncertain", "", "not sure"] for i in ids])
    res = run(folder)
    assert res["status"]["claims_gold.json"].startswith("DRAFT")
    assert "39 uncertain" in res["status"]["claims_gold.json"]
    st = review.label_status(data)["claims_gold.json"]
    assert (st["uncertain"], st["confirmed"], st["corrected"], st["unreviewed"]) == (39, 0, 0, 0)
    assert load(data, "claims_gold.json")["reviewed_by"] is None


def test_file_is_human_reviewed_only_when_every_label_confirmed_or_corrected(data, folder):
    ids = [i["id"] for i in load(data, "claims_gold.json")["items"]]
    rows = [[f"claims_gold.json#{i}", "correct", "", ""] for i in ids]
    rows[-1] = [f"claims_gold.json#{ids[-1]}", "uncertain", "", "?"]
    write(folder, "4_claims.csv", rows)
    assert run(folder)["status"]["claims_gold.json"].startswith("DRAFT")
    rows[-1] = [f"claims_gold.json#{ids[-1]}", "correct", "", "resolved"]
    write(folder, "4_claims.csv", rows)
    res = run(folder)
    assert res["status"]["claims_gold.json"] == "HUMAN-REVIEWED"
    assert res["recorded"] == 1 and res["already_imported"] == len(ids) - 1
    assert load(data, "claims_gold.json")["reviewed_by"] == "Alice"


def test_incorrect_requires_a_correction(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "incorrect", "", "wrong"]])
    assert_rejected(folder, data, "needs a correction")


@pytest.mark.parametrize("verdict", ["correct", "uncertain"])
def test_correction_only_with_incorrect(data, folder, verdict):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", verdict, "gold=UNSUPPORTED", ""]])
    assert_rejected(folder, data, "only allowed with verdict 'incorrect'")


def test_correction_that_changes_nothing_is_rejected(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "incorrect", f"gold={claim(data, 'v01')['gold']}", ""]])
    assert_rejected(folder, data, "does not change the label")


def test_dry_run_reports_every_change_and_writes_nothing(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "x"],
                                   ["claims_gold.json#v01", "correct", "", ""]])
    before = _hashes(data)
    res = run(folder, dry_run=True)
    assert _hashes(data) == before
    assert not (folder / "review_log.json").exists() and not (folder / "gold_backups").exists()
    assert res["dry_run"] and res["recorded"] == 2
    plan = {p["key"]: p for p in res["plan"]}
    assert plan["claims_gold.json#v08"]["changes"] == {"gold": {"old": "UNSUPPORTED", "new": "PARTIALLY_SUPPORTED"}}
    text = review.format_plan(res)
    assert "DRY RUN" in text and 'gold: "UNSUPPORTED" -> "PARTIALLY_SUPPORTED"' in text
    assert "would become" in text


def test_duplicate_keys_rejected_before_anything_is_applied(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""],
                                   ["claims_gold.json#v02", "correct", "", ""],
                                   ["claims_gold.json#v01", "incorrect", "gold=UNSUPPORTED", ""]])
    assert_rejected(folder, data, "duplicate key")


def test_repeated_import_is_idempotent(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", ""],
                                   ["claims_gold.json#v01", "correct", "", ""]])
    run(folder)
    after_first = _hashes(data)
    log_first = (folder / "review_log.json").read_bytes()
    res = run(folder)
    assert (res["recorded"], res["already_imported"], res["corrections"]) == (0, 2, 0)
    assert _hashes(data) == after_first and (folder / "review_log.json").read_bytes() == log_first
    assert len(list((folder / "gold_backups").iterdir())) == 1
    assert len([c for c in load(data, "claims_gold.json")["changelog"] if c["id"].endswith("#v08")]) == 1
    assert len(claim(data, "v08")["review_history"]) == 1


def test_history_kept_across_imports_and_reviewers(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "A"]])
    run(folder, reviewer="Alice", review_date="2026-12-01")
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "uncertain", "", "B disagrees"]])
    run(folder, reviewer="Bob", review_date="2026-12-02")
    it = claim(data, "v08")
    assert [(h["reviewer"], h["verdict"], h["review_date"]) for h in it["review_history"]] == [
        ("Alice", "incorrect", "2026-12-01"), ("Bob", "uncertain", "2026-12-02")]
    assert review.item_status(it) == "uncertain"
    assert it["ai_draft_original"] == {"gold": "UNSUPPORTED"}  # original still recoverable
    st = review.label_status(data)["claims_gold.json"]
    assert st["uncertain"] == 1 and st["disputed"] == 0  # "uncertain" is not a position against Alice
    assert [i["reviewer"] for i in json.loads((folder / "review_log.json").read_text(encoding="utf-8"))["imports"]] == [
        "Alice", "Bob"]


def test_second_reviewer_agreeing_with_an_applied_correction(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "A"]])
    run(folder, reviewer="Alice")
    changelog = load(data, "claims_gold.json")["changelog"]
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "B agrees"]])
    res = run(folder, reviewer="Bob")
    assert (res["recorded"], res["corrections"]) == (1, 0)
    assert "agrees with a correction already applied" in review.format_plan(res)
    it = claim(data, "v08")
    assert [h["reviewer"] for h in it["review_history"]] == ["Alice", "Bob"] and not review._disputed(it)
    assert review.item_status(it) == "corrected" and it["gold"] == "PARTIALLY_SUPPORTED"
    assert load(data, "claims_gold.json")["changelog"] == changelog  # no second change logged


def test_reimport_after_editing_only_notes_records_a_new_entry(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "typo"]])
    run(folder)
    write(folder, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "fixed note"]])
    res = run(folder)
    assert (res["recorded"], res["corrections"]) == (1, 0)
    assert [h["notes"] for h in claim(data, "v08")["review_history"]] == ["typo", "fixed note"]


def test_corrected_label_keeps_its_key_order(data, folder):
    keys = list(event(data, "R2"))
    write(folder, "1_events.csv", [["event_gold.json#R2", "incorrect", "date=1983", ""]])
    run(folder)
    assert list(event(data, "R2"))[:len(keys)] == keys
    assert set(list(event(data, "R2"))[len(keys):]) == {"review_history", "human_review", "ai_draft_original"}


def test_reviewer_disagreement_blocks_human_reviewed_status(data, folder, tmp_path):
    ids = [i["id"] for i in load(data, "claims_gold.json")["items"]]
    write(folder, "4_claims.csv", [[f"claims_gold.json#{i}", "correct", "", ""] for i in ids])
    assert run(folder, reviewer="Alice")["status"]["claims_gold.json"] == "HUMAN-REVIEWED"
    second = tmp_path / "bob"
    second.mkdir()
    write(second, "4_claims.csv", [["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", "disagree"]])
    status = run(second, reviewer="Bob")["status"]["claims_gold.json"]
    assert status.startswith("DRAFT") and "1 with reviewers disagreeing" in status
    assert load(data, "claims_gold.json")["reviewed_by"] is None
    md = "\n".join(report.label_review_section(data))
    assert "| Claims | 39 | 39 | 38 | 1 | 0 | 0 | 1 |" in md


def test_what_counts_as_reviewers_disagreeing(data, folder, tmp_path):
    def second(name, rows):
        d = tmp_path / name
        d.mkdir()
        write(d, "4_claims.csv", rows)
        run(d, reviewer=name)

    write(folder, "4_claims.csv", [["claims_gold.json#v01", "uncertain", "", ""],
                                   ["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", ""]])
    run(folder, reviewer="Alice")
    second("Bob", [["claims_gold.json#v01", "correct", "", ""],
                   ["claims_gold.json#v08", "incorrect", "gold=SUPPORTED", "different fix"]])
    items = {i["id"]: i for i in load(data, "claims_gold.json")["items"]}
    assert not review._disputed(items["v01"])  # uncertain then correct: resolved, not a dispute
    assert review.item_status(items["v01"]) == "confirmed"
    assert review._disputed(items["v08"])  # two different corrections


def test_original_value_recorded_once_across_two_corrections(data, folder):
    orig = event(data, "R2")
    write(folder, "1_events.csv", [["event_gold.json#R2", "incorrect", "date=1983", ""]])
    run(folder, reviewer="Alice")
    write(folder, "1_events.csv", [["event_gold.json#R2", "incorrect", "date=1984", ""]])
    run(folder, reviewer="Bob")
    e = event(data, "R2")
    assert e["date"] == "1984" and e["ai_draft_original"] == {"date": orig["date"]}


def test_backup_holds_the_pre_import_gold_file(data, folder):
    before = (data / "claims_gold.json").read_bytes()
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""]])
    res = run(folder)
    backup = Path(res["backup"])
    assert (backup / "claims_gold.json").read_bytes() == before
    assert json.loads((backup / "MANIFEST.json").read_text())["sha256"]["claims_gold.json"] == hashlib.sha256(before).hexdigest()


# ---------------------------------------------------------------- review date

def test_review_date_comes_from_tracking_sheet_and_differs_from_import_date(data, folder):
    (folder / "tracking").mkdir()
    write(folder / "tracking", "review_tracking.csv",
          [["claims_gold.json#v01", "4_claims.csv", "x", "Alice", "done", "correct", "no", "", "2026-11-30"]],
          header=("review_item_id", "file", "judgment", "reviewer_name", "review_status", "verdict",
                  "correction_required", "reviewer_comments", "review_date"))
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""],
                                   ["claims_gold.json#v02", "correct", "", ""]])
    run(folder, review_date="2026-12-01")
    h1, h2 = claim(data, "v01")["review_history"][0], claim(data, "v02")["review_history"][0]
    assert h1["review_date"] == "2026-11-30" and h2["review_date"] == "2026-12-01"
    assert h1["import_date"] == TODAY


def test_review_date_required_and_not_in_future(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""]])
    assert_rejected(folder, data, "no review date", review_date=None)
    assert_rejected(folder, data, "in the future", review_date=(date.today() + timedelta(days=1)).isoformat())
    assert_rejected(folder, data, "not YYYY-MM-DD", review_date="02/12/2026")


def test_tracking_sheet_for_another_reviewer_is_rejected(data, folder):
    (folder / "tracking").mkdir()
    write(folder / "tracking", "review_tracking.csv", [["claims_gold.json#v01", "Bob", "2026-12-01"]],
          header=("review_item_id", "reviewer_name", "review_date"))
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""]])
    assert_rejected(folder, data, "is not --reviewer")


# ---------------------------------------------------------------- correction parsing

def test_year_date_stays_a_string(data, folder):
    write(folder, "1_events.csv", [["event_gold.json#R2", "incorrect", "date=1983; precision=year", ""]])
    run(folder)
    assert event(data, "R2")["date"] == "1983"


def test_values_with_semicolons(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "incorrect", 'claim="He was acquitted; then released."', ""]])
    write(folder, "1_events.csv", [["event_gold.json#R1", "incorrect", 'text="a; b \\"quoted\\""; chunk=0', ""]])
    run(folder)
    assert claim(data, "v01")["claim"] == "He was acquitted; then released."
    assert event(data, "R1")["text"] == 'a; b "quoted"'
    assert review._parse_correction('a=[1, 2]; b={"x": "y;z"}; c=null') == {"a": [1, 2], "b": {"x": "y;z"}, "c": None}


def test_column_name_aliases(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "incorrect", "gold_label=UNSUPPORTED", ""]])
    write(folder, "1_events.csv", [["event_gold.json#R1", "incorrect", "passage=1", ""]])
    run(folder)
    assert claim(data, "v01")["gold"] == "UNSUPPORTED" and event(data, "R1")["chunk"] == 1


@pytest.mark.parametrize("corr,match", [
    ("date=1983-02-30; precision=day", "must be a date"),
    ("date=1983; precision=day", "does not match precision"),
    ("precision=unknown", "needs date=null"),
    ("chunk=-1", "must be a whole number|must not be negative"),
    ("color=red", "cannot be corrected in 1_events.csv; allowed fields"),
    ("date", "not field=value"),
    ('text="unclosed', "unclosed double quote"),
])
def test_invalid_event_corrections(data, folder, corr, match):
    write(folder, "1_events.csv", [["event_gold.json#R1", "incorrect", corr, ""]])
    assert_rejected(folder, data, match)


# ---------------------------------------------------------------- temporal questions and end-to-end questions

def test_temporal_question_answer_corrections(data, folder):
    write(folder, "3_temporal_questions.csv", [
        ["temporal_qa_gold.json#tq02", "incorrect", "answer_events=R15, R16", "R1 is not after"],
        ["temporal_qa_gold.json#tq03", "incorrect", "answer_value=5000", ""],
        ["temporal_qa_gold.json#tq05", "incorrect", "answer_type=unanswerable; answer_value=null", ""],
    ])
    run(folder)
    assert tq(data, "tq02")["gold"] == {"type": "set", "events": ["R15", "R16"]}
    assert tq(data, "tq03")["gold"]["value"] == 5000
    assert tq(data, "tq05")["gold"] == {"type": "unanswerable"}
    assert tq(data, "tq05")["ai_draft_original"]["gold.value"] == "1977-02-18"


@pytest.mark.parametrize("corr,match", [
    ("answer_events=R15, Z99", "not events of this judgment"),
    ("answer_type=unanswerable", "does not use"),
    ("answer_type=date; answer_events=null", "also needs"),
    ("answer_value=1977-02", None),  # tq02 is a set question: a value is not used by it
])
def test_invalid_temporal_question_corrections(data, folder, corr, match):
    write(folder, "3_temporal_questions.csv", [["temporal_qa_gold.json#tq02", "incorrect", corr, ""]])
    assert_rejected(folder, data, match or "does not use")


def test_end_to_end_expected_fact_corrections(data, folder):
    write(folder, "5_end_to_end_questions.csv", [
        ["qa_benchmark.json#f2", "incorrect", 'must_contain=[["Singhvi", "A.M. Singhvi"]]', ""],
        ["qa_benchmark.json#t1", "incorrect", 'expect_gap=["5248", "about 14 years"]', ""],
        ["qa_benchmark.json#u4", "incorrect", 'category=factual; must_contain=[["no compensation"]]', ""],
    ])
    run(folder)
    assert e2e(data, "f2")["must_contain"] == [["Singhvi", "A.M. Singhvi"]]
    assert e2e(data, "t1")["expect_gap"] == ["5248", "about 14 years"]
    assert e2e(data, "u4")["category"] == "factual"


@pytest.mark.parametrize("key,corr,match", [
    ("qa_benchmark.json#f2", "category=unanswerable", "set unused fields to null"),
    ("qa_benchmark.json#f2", 'must_contain=["Singhvi"]', "list of lists"),
    ("qa_benchmark.json#t3", "expect_date=1977-02", "full date"),
    ("qa_benchmark.json#t3", "expect_date=null", "temporal needs"),
])
def test_invalid_end_to_end_corrections(data, folder, key, corr, match):
    write(folder, "5_end_to_end_questions.csv", [[key, "incorrect", corr, ""]])
    assert_rejected(folder, data, match)


# ---------------------------------------------------------------- input errors

def test_unknown_and_misplaced_keys(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v999", "correct", "", ""],
                                   ["event_gold.json#R1", "correct", "", ""]])
    with pytest.raises(ValueError) as e:
        run(folder)
    msg = str(e.value)
    assert "2 problem(s)" in msg and "row 2 (claims_gold.json#v999): unknown key" in msg
    assert "row 3 (event_gold.json#R1): unknown key" in msg


def test_unexpected_csv_in_folder(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""]])
    write(folder, "review_tracking.csv", [["claims_gold.json#v01", "Alice"]], header=("review_item_id", "reviewer_name"))
    assert_rejected(folder, data, "unexpected CSV file")


def test_bad_verdict_and_correction_without_verdict(data, folder):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "maybe", "", ""],
                                   ["claims_gold.json#v02", "", "gold=UNSUPPORTED", ""]])
    with pytest.raises(ValueError) as e:
        run(folder)
    assert "not one of" in str(e.value) and "correction given but verdict is empty" in str(e.value)


def test_legacy_human_review_entries_are_kept_in_history(data, folder):
    spec = load(data, "claims_gold.json")
    spec["items"][0]["human_review"] = {"verdict": "correct", "notes": "", "reviewer": "Old", "date": "2026-12-01"}
    (data / "claims_gold.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    write(folder, "4_claims.csv", [[f"claims_gold.json#{spec['items'][0]['id']}", "uncertain", "", ""]])
    run(folder)
    hist = load(data, "claims_gold.json")["items"][0]["review_history"]
    assert [h["reviewer"] for h in hist] == ["Old", "Alice"]


# ---------------------------------------------------------------- report

def test_report_distinguishes_label_review_states(data, folder, tmp_path):
    write(folder, "4_claims.csv", [["claims_gold.json#v01", "correct", "", ""],
                                   ["claims_gold.json#v08", "incorrect", "gold=PARTIALLY_SUPPORTED", ""],
                                   ["claims_gold.json#v09", "uncertain", "", ""]])
    run(folder)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "ablation_eval.json").write_text(json.dumps({
        "questions": 1, "llm": "x", "annotation_status": "DRAFT - NOT HUMAN-VALIDATED",
        "summary": {"C1_baseline": {"accuracy": 1.0, "accuracy_by_category": {"factual": 1.0}, "claims": 0,
                                    "claim_support_rate": None, "unsupported_claim_rate": None,
                                    "citation_correctness": None, "latency_ms_median": 1}}}), encoding="utf-8")
    md = report.build_report(run_dir, data_dir=data).read_text(encoding="utf-8")
    assert "## Gold label review status" in md
    assert "| Claims | 39 | 39 | 1 | 1 | 1 | 36 | 0 |" in md
    assert "Human review is incomplete: 2 of 166 labels are confirmed or corrected; 1 are marked uncertain" in md
    assert "Label status when this run was computed: DRAFT - NOT HUMAN-VALIDATED." in md


def test_report_on_unreviewed_labels_says_preliminary(data, tmp_path):
    md = "\n".join(report.label_review_section(data))
    assert "No gold label has been human-reviewed" in md
    assert "| **All** | 166 | 166 | 0 | 0 | 0 | 166 | 0 |" in md
