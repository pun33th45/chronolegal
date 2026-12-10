"""Typed case knowledge graph and the Events-tab questions it answers, on the REAL Rudul Sah
passages (fixtures/rudul_sah_1983_passages.json) plus small synthetic texts for layouts that
judgment does not have (separate opinions, citations). No LLM."""

import json
from pathlib import Path

import pytest

from app.services.temporal.case_graph import build_case_graph
from app.services.temporal.event_extractor import extract_events
from app.services.temporal.graph_questions import answer_question, classify_graph_question
from app.services.temporal.store import build_from_chunks

FIX = Path(__file__).parent / "fixtures"


def _rudul_chunks():
    spec = json.loads((FIX / "rudul_sah_1983_passages.json").read_text(encoding="utf-8"))
    meta = {"case_id": spec["case_id"], "case_name": spec["case_name"]}
    return spec["case_id"], [(p["text"], {**meta, "chunk_index": p["chunk_index"], "page_number": p["page_number"]})
                             for p in spec["passages"]]


@pytest.fixture(scope="module")
def rudul():
    cid, chunks = _rudul_chunks()
    return build_from_chunks(cid, chunks)


def _passage_text(chunk_index: int) -> str:
    _, chunks = _rudul_chunks()
    return " ".join(next(t for t, m in chunks if m["chunk_index"] == chunk_index).split())


# ─── Data corrections ────────────────────────────────────────────────────────

def test_acquittal_is_extracted_once_with_its_stated_date(rudul):
    """'… acquitted … on June 3, 1968 he was released … more than 14 years after he was acquitted':
    the overlap of passages 9/10 and the back-reference used to add a second, undated Acquittal."""
    acq = [e for e in rudul["events"] if e["event_type"] == "ACQUITTAL"]
    assert [(e["event_date"], e["source_passage"]["chunk_index"]) for e in acq] == [("1968-06-03", 9)]
    assert "June 3, 1968" in acq[0]["source_passage"]["sentence"]


def test_full_date_range_of_the_case_is_in_the_data(rudul):
    dated = sorted(e["event_date"] for e in rudul["events"] if e["event_date"])
    assert dated[0] == "1967-03-25"  # "received on 25.3.67" (two-digit year in the affidavit)
    assert max(d for d in dated if len(d) == 10) == "1983-08-01"  # date of judgment
    early = next(e for e in rudul["events"] if e["event_date"] == "1967-03-25")
    assert early["date_qualifier"] == "two_digit_year" and "25.3.67" in early["source_passage"]["sentence"]


def test_no_duplicate_events_of_the_same_type_and_day(rudul):
    keys = [(e["event_type"], e["event_date"]) for e in rudul["events"] if e["event_date"]]
    assert len(keys) == len(set(keys))


def test_every_event_quotes_text_that_is_in_its_passage(rudul):
    for e in rudul["events"]:
        sp = e["source_passage"]
        assert sp["chunk_index"] is not None and sp["sentence"]
        # The trigger or date text is in the cited passage (passages overlap, so check the trigger span).
        probe = (e["temporal_expression"] or e["trigger"] or "").split("(")[0].strip()
        if probe and e["event_type"] != "JUDGMENT_DELIVERED":
            assert probe.lower() in " ".join(sp["sentence"].split()).lower()


# ─── Typed graph ─────────────────────────────────────────────────────────────

def _edges(cg, etype):
    return [e for e in cg["edges"] if e["type"] == etype]


def _label(cg, nid):
    return next(n["label"] for n in cg["nodes"] if n["id"] == nid)


def test_header_relations_courts_judges_parties(rudul):
    cg = rudul["case_graph"]
    assert [_label(cg, e["source"]) for e in _edges(cg, "COURT_DECIDED_CASE")] == ["Supreme Court of India"]
    assert sorted(_label(cg, e["source"]) for e in _edges(cg, "JUDGE_PARTICIPATED_IN")) == [
        "Chandrachud, Y.V. (Chief Justice)", "Misra Rangnath", "Sen, Amarendra Nath"]
    parties = {_label(cg, e["source"]): e["label"] for e in _edges(cg, "PARTY_INVOLVED_IN_CASE")}
    assert parties == {"Rudul Sah": "petitioner in", "State of Bihar and Another": "respondent in"}
    for e in _edges(cg, "PARTY_INVOLVED_IN_CASE") + _edges(cg, "JUDGE_PARTICIPATED_IN"):
        assert e["basis"] == "document_header" and e["evidence"][0]["chunk_index"] == 0


def test_author_and_single_opinion(rudul):
    cg = rudul["case_graph"]
    (auth,) = _edges(cg, "JUDGE_AUTHORED_OPINION")
    assert _label(cg, auth["source"]).startswith("Chandrachud") and auth["opinion_kind"] == "court"
    assert "delivered by CHANDRACHUD" in auth["evidence"][0]["text"]
    assert cg["event_opinion"] == {}
    assert any("Single opinion" in n for n in cg["notes"])


def test_court_issued_order_only_where_the_sentence_says_so(rudul):
    cg = rudul["case_graph"]
    # Sentence-based attributions only; the judgment's own header edge is tested separately.
    stated = [e for e in _edges(cg, "COURT_ISSUED_ORDER") if e["basis"] == "stated_in_text"]
    issued = {e["target"]: _label(cg, e["source"]) for e in stated}
    by_id = {e["event_id"]: e for e in rudul["events"]}
    assert {by_id[t]["event_type"] for t in issued} <= {"ORDER_PASSED", "ACQUITTAL", "DECISION", "NOTICE_ISSUED"}
    acq = next(e for e in rudul["events"] if e["event_type"] == "ACQUITTAL")
    assert issued[acq["event_id"]] == "Court of Sessions"
    # The Law Department's direction to release names no court: no court is linked to it.
    law = next(e for e in rudul["events"] if e["event_date"] == "1982-10-14")
    assert law["event_id"] not in issued
    # Each edge quotes the order's own sentence.
    for e in stated:
        assert e["evidence"][0]["text"] == by_id[e["target"]]["source_passage"]["sentence"]
    # Hearings are not orders.
    assert all(by_id[e["target"]]["event_type"] == "HEARING" for e in _edges(cg, "COURT_HELD_HEARING"))


def test_precedence_edges_point_forward_in_time_and_carry_evidence(rudul):
    cg = rudul["case_graph"]
    by_id = {e["event_id"]: e for e in rudul["events"]}
    start = lambda d: (d + "-01-01")[:10]  # noqa: E731
    for e in _edges(cg, "EVENT_PRECEDES_EVENT"):
        a, b = by_id[e["source"]], by_id[e["target"]]
        if a["event_date"] and b["event_date"]:
            assert start(a["event_date"]) <= start(b["event_date"]), e
        assert e["evidence"] and all(ev["text"] for ev in e["evidence"])
        assert e["basis"] in ("stated_in_text", "computed_from_dates")


def test_citations_direction_this_judgment_vs_later_cases(rudul):
    cg = rudul["case_graph"]
    refs = _edges(cg, "CASE_REFERENCES_CASE")
    # The body cites no case; the two references are LATER cases from the report's citator note,
    # pointing at this judgment (they discuss it), marked editorial.
    assert cg["references"]["cited_in_body"] == []
    assert {e["basis"] for e in refs} == {"editorial_citator"}
    assert all(e["target"].startswith("CASE:upload_") for e in refs)
    assert sorted(e["label"] for e in refs) == ["followed", "referred to"]


def test_provision_the_petition_was_filed_under(rudul):
    cg = rudul["case_graph"]
    filed = [e for e in _edges(cg, "CASE_INVOKES_PROVISION") if e["label"] == "filed under"]
    assert [_label(cg, e["target"]) for e in filed] == ["Article 32 of the Constitution of India"]
    assert "Under Article 32" in filed[0]["evidence"][0]["text"]


def test_every_edge_has_evidence_that_exists_in_its_passage(rudul):
    cg = rudul["case_graph"]
    for e in cg["edges"]:
        assert e["evidence"], e["id"]
        for ev in e["evidence"]:
            assert ev["text"]
            if ev.get("chunk_index") is not None and e["basis"] != "computed_from_dates":
                words = " ".join(ev["text"].split())[:40]
                # header / sentence quotes may span two overlapping passages: check the start.
                assert words[:25].lower() in (_passage_text(ev["chunk_index"]) + " "
                                              + _passage_text(ev["chunk_index"] + 1)).lower(), e["id"]


# ─── Separate opinions and citations (synthetic layouts) ────────────────────

def _chunks(*texts):
    return [(t, {"case_id": "s", "case_name": "A v. B", "chunk_index": i}) for i, t in enumerate(texts)]


SEPARATE = _chunks(
    "SUPREME COURT OF INDIA PETITIONER: A Vs. RESPONDENT: B DATE OF JUDGMENT: 10/01/2001 BENCH: X (J) Y (J) ACT: HEADNOTE:",
    "JUDGMENT: The Judgment of the Court was delivered by X, J.: The appeal was heard on 5 March 2000. "
    "We passed an order on 7 March 2000 directing release. This Court relied on Maneka Gandhi v. Union of India "
    "(1978) 1 SCC 248 for this.",
    "Y, J. (dissenting) I regret I cannot agree. We passed an order on 9 March 2000 which I would set aside.",
)


def test_separate_opinion_is_not_attributed_to_the_court():
    doc = build_from_chunks("s", SEPARATE)
    cg = doc["case_graph"]
    assert [(o["author"], o["kind"]) for o in cg["opinions"]] == [("X", "court"), ("Y", "dissenting")]
    issued = {e["target"] for e in cg["edges"] if e["type"] == "COURT_ISSUED_ORDER"}
    in_dissent = [e for e in doc["events"] if e["event_date"] == "2000-03-09"]
    in_court = [e for e in doc["events"] if e["event_date"] == "2000-03-07"]
    assert in_dissent and in_dissent[0]["event_id"] not in issued
    assert in_court and in_court[0]["event_id"] in issued
    assert cg["event_opinion"][in_dissent[0]["event_id"]]["kind"] == "dissenting"
    ans = answer_question("Which court passed the order?", doc)
    reasons = {u["event_id"]: u["reason"] for u in ans["undetermined"]}
    assert "dissenting opinion" in reasons[in_dissent[0]["event_id"]]


@pytest.mark.parametrize("marker,kind", [
    ("Y, J. — dissenting. I regret I cannot agree.", "dissenting"),          # em dash
    ("Y, J. – (Dissenting) I regret I cannot agree.", "dissenting"),         # en dash
    ("Y, J.: I am unable to agree with my learned brother.", "dissenting"),       # "I"-opening
    ("Y, J. — I respectfully dissent.", "dissenting"),
    ("DISSENTING OPINION. Y, J. I find the order unsustainable.", "dissenting"),  # heading words
])
def test_dissent_marker_variants_are_recognised(marker, kind):
    """P1-19: dash and "I"-opening dissent markers; heading words are not part of the judge's name.
    The dissent's "we" is never attributed to the Court."""
    chunks = _chunks(SEPARATE[0][0], SEPARATE[1][0], f"{marker} We passed an order on 9 March 2000 which I would set aside.")
    doc = build_from_chunks("s", chunks)
    cg = doc["case_graph"]
    assert [(o["author"], o["kind"]) for o in cg["opinions"]] == [("X", "court"), ("Y", kind)]
    in_dissent = [e for e in doc["events"] if e["event_date"] == "2000-03-09"]
    issued = {e["target"] for e in cg["edges"] if e["type"] == "COURT_ISSUED_ORDER"}
    assert in_dissent and in_dissent[0]["event_id"] not in issued


def test_majority_heading_words_are_not_a_judge_name():
    chunks = _chunks(
        "SUPREME COURT OF INDIA PETITIONER: A Vs. RESPONDENT: B DATE OF JUDGMENT: 10/01/2001 BENCH: ANAND (J) KHANNA (J) "
        "ACT: HEADNOTE:",
        "JUDGMENT: MAJORITY OPINION. ANAND, J. The appeal was heard on 5 March 2000.",
        "DISSENTING OPINION. KHANNA, J. We passed an order on 9 March 2000 which I would set aside.",
    )
    cg = build_from_chunks("m", chunks)["case_graph"]
    authors = [(o["author"], o["kind"]) for o in cg["opinions"]]
    assert authors == [("Anand", "lead"), ("Khanna", "dissenting")], authors
    assert not [n for n in cg["nodes"] if n["type"] == "judge" and "opinion" in n["label"].lower()]


def test_stale_case_graph_version_is_rebuilt(tmp_path, monkeypatch):
    """P2-22: a graph saved under older case-graph rules is not reused."""
    from app.services.temporal import store
    from app.services.temporal.case_graph import CASE_GRAPH_VERSION

    doc = build_from_chunks("v", SEPARATE)
    monkeypatch.setattr(store, "graph_path", lambda cid: tmp_path / f"{cid}.json")
    store.save(doc)
    assert store.load("v") is not None
    doc["case_graph"]["version"] = CASE_GRAPH_VERSION - 1
    store.save(doc)
    assert store.load("v") is None


def test_affidavit_reported_order_edge_is_marked_as_quoted(rudul):
    cg = rudul["case_graph"]
    e12 = next(e for e in rudul["events"] if e["event_date"] == "1968-08-30")
    edges = [x for x in cg["edges"] if x["target"] == e12["event_id"] and x["type"] == "COURT_ISSUED_ORDER"]
    assert edges and all(x["basis"] == "stated_in_quoted_document" and "affidavit" in x["label"] for x in edges)


def test_cited_case_in_body_is_this_judgment_referring_to_it():
    doc = build_from_chunks("s", SEPARATE)
    refs = [e for e in doc["case_graph"]["edges"] if e["type"] == "CASE_REFERENCES_CASE"]
    assert len(refs) == 1 and refs[0]["source"] == "CASE:s" and refs[0]["basis"] == "stated_in_text"
    cited = next(n for n in doc["case_graph"]["nodes"] if n["id"] == refs[0]["target"])
    assert cited["label"] == "Maneka Gandhi v. Union of India" and cited["citation"] == "(1978) 1 SCC 248"
    ans = answer_question("Which earlier cases were cited?", doc)
    assert ans["status"] == "answered"
    assert [r["name"] for r in ans["references"]] == ["Maneka Gandhi v. Union of India"]
    assert ans["references"][0]["chunk_index"] == 1


def test_graph_document_without_passages_has_no_case_graph():
    from app.services.temporal.knowledge_graph import build_graph_document
    events = extract_events("s", SEPARATE)
    assert build_graph_document("s", "A v. B", events)["case_graph"] is None
    assert build_case_graph("s", "A v. B", SEPARATE, events, [])["nodes"]


# ─── Questions ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("q,kind", [
    ("What was the sequence of proceedings?", "PROCEEDINGS"),
    ("What is the procedural history?", "PROCEEDINGS"),
    ("What changed between two decisions?", "CHANGE"),
    ("What changed between the acquittal and the release?", "CHANGE"),
    ("Which earlier cases were cited?", "CITED"),
    ("Which court issued the order?", "COURT"),
    ("What happened before the final judgment?", None),
])
def test_classification(q, kind):
    assert classify_graph_question(q) == kind


def test_which_court_issued_the_order_lists_every_order(rudul):
    ans = answer_question("Which court issued the order?", rudul)
    orders = {e["event_id"] for e in rudul["events"] if e["event_type"] in
              {"ORDER_PASSED", "DECISION", "ACQUITTAL", "CONVICTION", "NOTICE_ISSUED"} and e["narrative_scope"] == "this_case"}
    listed = ({e["event_id"] for e in ans["events"]} | {e["event_id"] for e in ans["undetermined"]}
              | {e["event_id"] for e in ans["authority_events"]})
    assert listed == orders  # every order answered or explained, none picked arbitrarily
    courts = {c for e in ans["events"] for c in e["courts"]}
    assert "Court of Sessions" in courts and "Additional Sessions Judge" in courts
    learned = next(e for e in ans["events"] if e["courts"] == ["Additional Sessions Judge"])
    assert "learned Judge" in learned["court_note"] and "learned Judge passed" in learned["sentence"]
    law = next(u for u in ans["authority_events"] if u["event_date"] == "1982-10-14")
    assert law["authorities"] == ["Law Department of the Government of Bihar"] and not law["courts"]
    assert "executive authority, not a court" in ans["explanation"]
    # The inserted page header ("…SUPREME COURT OF INDIA Page 3 of 6") is not a court mentioned in a sentence.
    assert all("SUPREME COURT OF INDIA" not in c for e in ans["events"] + ans["undetermined"] + ans["authority_events"]
               for c in e["courts_mentioned"])


def test_we_and_this_court_are_named_as_the_deciding_court(rudul):
    """'we directed notice' is the bench delivering the judgment; the header names that court."""
    ans = answer_question("Which court issued the order?", rudul)
    bench = [e for e in ans["events"] if "Supreme Court of India (this bench)" in e["courts"]]
    assert bench, ans["events"]
    for e in bench:
        assert "header names the court as Supreme Court of India" in e["court_note"]
        assert "this bench" not in " ".join(e["courts_mentioned"])


def test_judgment_itself_is_linked_to_the_header_court_not_to_body_text(rudul):
    cg = rudul["case_graph"]
    judgment = next(e for e in rudul["events"] if e["event_type"] == "JUDGMENT_DELIVERED" and e["event_date"] == "1983-08-01")
    edges = [x for x in cg["edges"] if x["target"] == judgment["event_id"] and x["type"] == "COURT_ISSUED_ORDER"]
    assert [(x["source"], x["basis"]) for x in edges] == [("COURT:supreme court of india", "document_header")]
    assert "DATE OF JUDGMENT" in edges[0]["evidence"][0]["text"].upper()
    ans = answer_question("Which court delivered the judgment?", rudul)
    hit = next((e for e in ans["events"] if e["event_id"] == judgment["event_id"]), None)
    assert hit and hit["courts"] == ["Supreme Court of India"] and "header" in hit["court_note"]


def test_month_or_year_only_dates_are_not_silently_ordered(rudul):
    """'adjourned it to the first week of August 1983' vs the judgment dated 01/08/1983, and the
    petition 'of 1982' vs dated 1982 events: listed, but marked as not orderable."""
    for q in ("What was the sequence of proceedings?", "What is the chronological sequence of events?"):
        ans = answer_question(q, rudul)
        notes = {e["event_id"]: e.get("inference_note", "") for e in ans["events"]}
        aug = next(e for e in ans["events"] if e["event_date"] == "1983-08")
        assert "approximate date" in notes[aug["event_id"]] and "Judgment delivered (1983-08-01)" in notes[aug["event_id"]]
        pet = next(e for e in ans["events"] if e["event_date"] == "1982")
        assert "Only the year is stated" in notes[pet["event_id"]] and "1982-10-14" in notes[pet["event_id"]]
        # Exact-day events are never marked.
        assert all(not notes[e["event_id"]] or e["event_date"] in ("1983-08", "1982") or e["event_date"] is None
                   for e in ans["events"])


def test_sequence_of_proceedings_in_date_order_with_evidence(rudul):
    ans = answer_question("What was the sequence of proceedings?", rudul)
    # The acquittal stated as June 3, 1968 and the order of 30.8.68 in the quoted affidavit conflict.
    assert ans["intent"]["kind"] == "PROCEEDINGS" and ans["status"] == "answered_with_conflicts"
    assert any(c.get("subtype") == "same_act_two_dates" for c in ans["contradictions"])
    types = {e["event_type"] for e in ans["events"]}
    assert "COMMUNICATION" not in types and "RECEIPT" not in types and {"HEARING", "JUDGMENT_DELIVERED"} <= types
    start = lambda d: (d + "-01-01")[:10]  # noqa: E731
    dated = [start(e["event_date"]) for e in ans["events"] if e["event_date"]]
    assert dated == sorted(dated)
    assert all(e["chunk_id"] and e["sentence"] for e in ans["events"])


def test_what_changed_between_two_decisions(rudul):
    ans = answer_question("What changed between two decisions?", rudul)
    assert ans["intent"]["kind"] == "CHANGE" and len(ans["segments"]) == len(ans["events"]) - 1
    for s in ans["segments"]:
        lo, hi = s["from"]["event_date"], s["to"]["event_date"]
        assert all(lo < e["event_date"] < hi + "z" for e in s["between"])
        same = {e["event_id"]: e.get("possible_same_act") or [] for e in rudul["events"]}
        if s["to"]["event_id"] in same[s["from"]["event_id"]]:
            assert not s["gap"]["computable"] and "same act" in s["gap"]["reason"]
        else:
            assert s["gap"]["computable"]
    assert "does not compare" in ans["explanation"]


def test_what_changed_between_two_named_events_uses_the_chronology_engine(rudul):
    ans = answer_question("What changed between the acquittal and the release?", rudul)
    assert ans["intent"]["kind"] == "BETWEEN"
    assert all("1968-06-03" < e["event_date"] < "1982-10-16" for e in ans["events"] if e["event_date"])


def test_cited_cases_keep_later_citing_cases_apart(rudul):
    ans = answer_question("Which earlier cases were cited?", rudul)
    assert ans["status"] == "answered_empty"
    assert {r["direction"] for r in ans["references"]} == {"cites_this_judgment"}
    assert "LATER" in ans["explanation"] and "does not prove" in ans["explanation"]


def test_before_and_after_questions_on_the_real_judgment(rudul):
    before = answer_question("What happened before the final judgment?", rudul)
    assert before["anchors"][0]["event_id"] == next(e["event_id"] for e in rudul["events"] if e["event_type"] == "JUDGMENT_DELIVERED")
    assert all(e["event_date"] is None or e["event_date"] <= "1983-08-01" for e in before["events"])
    after = answer_question("What happened after the acquittal?", rudul)
    assert all(e["event_date"] is None or e["event_date"] >= "1968-06-03" for e in after["events"])
