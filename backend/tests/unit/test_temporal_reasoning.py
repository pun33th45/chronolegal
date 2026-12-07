"""Module B: temporal intent classification and graph-based reasoning."""

import pytest

from app.services.temporal.event_extractor import extract_events
from app.services.temporal.knowledge_graph import build_graph_document
from app.services.temporal.reasoning import (
    answer_temporal_question,
    classify_intent,
    explain,
    resolve_anchor,
)


def chunks_of(*texts):
    return [(t, {"case_id": "c", "case_name": "X v. Y", "chunk_index": i}) for i, t in enumerate(texts)]


CASE = chunks_of(
    "The complainant lodged a complaint on 10 January 2010 at the police station.",
    "The appellant was arrested on 15 January 2010. He was released on bail on 20 February 2010.",
    "The Sessions Judge convicted him on 5 March 2012. The appellant filed an appeal on 2 April 2012.",
    "The appeal was heard on 9 September 2013. We passed an order on that date reserving judgment.",
    "Thereafter the State filed a counter affidavit. The High Court dismissed the writ petition in 2014.",
    "DATE OF JUDGMENT: 12/02/2015",
)


@pytest.fixture(scope="module")
def graph():
    return build_graph_document("c", "X v. Y", extract_events("c", CASE))


@pytest.mark.parametrize("q,kind,anchors", [
    ("What happened before the filing of the appeal?", "BEFORE", ["filing of the appeal"]),
    ("What happened after the initial complaint?", "AFTER", ["initial complaint"]),
    ("What is the chronological sequence of events?", "SEQUENCE", []),
    ("Which events occurred between the complaint and the final judgment?", "BETWEEN", ["complaint", "final judgment"]),
    ("Was the court order passed before or after the petition?", "ORDER", ["court order", "petition"]),
    ("What was the time gap between the arrest and the conviction?", "GAP", ["arrest", "conviction"]),
    ("When was the appeal filed?", "WHEN", ["appeal filed"]),
    ("What did the court hold about Article 21?", None, []),
])
def test_intent_classification(q, kind, anchors):
    intent = classify_intent(q)
    assert intent.kind == kind
    assert intent.anchors == anchors


def test_yes_no_order_question_records_the_asserted_relation():
    intent = classify_intent("Was the appeal filed after the conviction?")
    assert intent.kind == "ORDER" and intent.asserted_relation == "AFTER"


def test_anchor_resolution_prefers_type_and_respects_initial_final(graph):
    e, score, _ = resolve_anchor("the complaint", graph["events"])
    assert e["event_type"] == "COMPLAINT_REGISTERED" and score >= 0.4
    final, _, _ = resolve_anchor("final judgment", graph["events"])
    assert final["event_type"] == "JUDGMENT_DELIVERED" and final["event_date"] == "2015-02-12"


def test_before(graph):
    r = answer_temporal_question("What happened before the filing of the appeal?", graph)
    assert r["status"] == "answered"
    types = [e["event_type"] for e in r["events"]]
    assert types[:4] == ["COMPLAINT_REGISTERED", "ARREST", "RELEASE", "CONVICTION"]
    assert "HEARING" not in types
    assert r["evidence_chunk_ids"]  # every answer points back at passages


def test_after_is_chronological(graph):
    r = answer_temporal_question("What happened after the initial complaint?", graph)
    dates = [e["event_date"] for e in r["events"] if e["date_precision"] == "day"]
    assert dates == sorted(dates)
    assert "COMPLAINT_REGISTERED" not in [e["event_type"] for e in r["events"]]


def test_between(graph):
    r = answer_temporal_question("Which events occurred between the arrest and the conviction?", graph)
    assert [e["event_type"] for e in r["events"]] == ["RELEASE"]


def test_order_and_yes_no(graph):
    r = answer_temporal_question("Was the conviction before or after the arrest?", graph)
    assert r["relation"]["relation"] == "AFTER"
    r = answer_temporal_question("Was the appeal filed after the conviction?", graph)
    assert r["relation"]["relation"] == "AFTER" and r["relation"]["answer"] == "yes"


def test_exact_gap_for_day_precise_dates(graph):
    r = answer_temporal_question("How many days between the arrest and the release?", graph)
    g = r["gap"]
    assert g["exact"] is True and g["days"] == 36
    assert g["breakdown"] == {"years": 0, "months": 1, "days": 5}


def test_no_exact_gap_for_imprecise_dates(graph):
    r = answer_temporal_question("How long between the conviction and the dismissal of the writ petition?", graph)
    assert r["anchors"][1]["event_date"] == "2014"
    g = r["gap"]
    assert g["computable"] and g["exact"] is False
    assert g["min_days"] < g["max_days"] and "only bounds" in g["reason"]


def test_simultaneous_cue_gives_an_inferred_date_never_a_stated_one(graph):
    r = answer_temporal_question("When was the order reserving judgment passed?", graph)
    s = r["events"][0]
    assert s["event_date"] is None
    assert s["inferred_date"] == "2013-09-09" and "simultaneous" in s["inference_note"]


def test_undated_event_ordered_only_by_its_cue(graph):
    r = answer_temporal_question("Was the counter affidavit filed before or after the hearing of the appeal?", graph)
    assert r["relation"]["relation"] == "AFTER"


def test_unanswerable_anchor(graph):
    r = answer_temporal_question("What happened before the transfer petition?", graph)
    assert r["status"] == "anchor_not_found"
    assert r["events"] == [] and r["evidence_chunk_ids"] == []


def test_anchor_with_a_conflicting_date_does_not_match(graph):
    r = answer_temporal_question("When was the judgment delivered in 1999?", graph)
    assert r["status"] == "anchor_not_found"


def test_gap_with_undated_event_is_not_computed():
    g = build_graph_document("c", "C", extract_events("c", chunks_of(
        "The appellant preferred an appeal before the High Court. The appellant was arrested on 1 May 2001.")))
    r = answer_temporal_question("How long between the appeal and the arrest?", g)
    assert r["status"] == "insufficient_dates" and r["gap"]["computable"] is False


def test_sequence_separates_undated_events(graph):
    r = answer_temporal_question("Give the chronological sequence of events", graph)
    assert r["intent"]["kind"] == "SEQUENCE"
    placed = [e["event_id"] for e in r["events"]]
    undetermined = [e["event_id"] for e in r["undetermined"]]
    assert not set(placed) & set(undetermined)
    text = explain(r)
    assert "Chronological sequence" in text


def test_contradictions_are_surfaced_with_the_answer():
    g = build_graph_document("c", "C", extract_events("c", chunks_of(
        "The order was passed on 1 May 1990.",
        "In pursuance of that order the respondent filed an affidavit on 1 April 1990.",
    )))
    r = answer_temporal_question("Was the affidavit filed before or after the order?", g)
    assert r["status"] == "answered_with_conflicts"
    assert any(c["type"] == "RELATION_CONFLICT" for c in r["contradictions"])
    assert "Conflict in the source" in r["explanation"]


def test_cited_precedent_events_are_excluded():
    g = build_graph_document("c", "C", extract_events("c", chunks_of(
        "The petitioner was arrested on 1 June 2005.",
        "Joginder Kumar Vs. State [1994 (4) SCC, 260] is an apt case. In that case, the lawyer was arrested on 7.1.94.",
    )))
    r = answer_temporal_question("What is the chronological sequence of events?", g)
    assert [e["event_date"] for e in r["events"]] == ["2005-06-01"]
    assert r["excluded_cited_events"] >= 1


def test_explanation_carries_citation_numbers(graph):
    r = answer_temporal_question("When was the appeal filed?", graph)
    ref = {r["evidence_chunk_ids"][0]: 3}
    assert "[3]" in explain(r, ref=ref)
