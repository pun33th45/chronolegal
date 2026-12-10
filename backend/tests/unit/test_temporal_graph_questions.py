"""Events-tab graph questions: which court, which cited cases (no LLM)."""

import json
from pathlib import Path

import pytest

from app.services.temporal.event_extractor import extract_events
from app.services.temporal.graph_questions import answer_question, classify_graph_question
from app.services.temporal.knowledge_graph import build_graph_document
from app.services.temporal.reasoning import answer_temporal_question, classify_intent


def chunks_of(*texts):
    return [(t, {"case_id": "c", "case_name": "X v. Y", "chunk_index": i}) for i, t in enumerate(texts)]


CASE = chunks_of(
    "The complainant lodged a complaint on 10 January 2010 at the police station.",
    "The appellant was arrested on 15 January 2010. He was released on bail on 20 February 2010.",
    "The Sessions Court convicted him on 5 March 2012. The appellant filed an appeal on 2 April 2012.",
    "The appeal was heard on 9 September 2013. We passed an order on that date reserving judgment.",
    "Thereafter the State filed a counter affidavit. The High Court dismissed the writ petition in 2014.",
    "DATE OF JUDGMENT: 12/02/2015",
)


@pytest.fixture(scope="module")
def graph():
    return build_graph_document("c", "X v. Y", extract_events("c", CASE))


@pytest.mark.parametrize("q,kind", [
    ("Which court issued this decision?", "COURT"),
    ("Who passed the order of conviction?", "COURT"),
    ("By which court was the writ petition dismissed?", "COURT"),
    ("Which cases are referred to in this judgment?", "CITED"),
    ("What precedents were cited?", "CITED"),
    ("List the judgments relied on", "CITED"),
    # Chronology questions that merely mention a court stay with the chronology engine.
    ("What happened after the court passed the order?", None),
    ("What is the chronological sequence of events?", None),
    ("When was the appeal filed?", None),
])
def test_graph_question_classification(q, kind):
    assert classify_graph_question(q) == kind


def test_court_question_reports_only_courts_named_in_source_sentences(graph):
    ans = answer_question("Which court dismissed the writ petition?", graph)
    assert ans["intent"]["kind"] == "COURT"
    courts = {c for e in ans["events"] for c in e["courts"]}
    # Every reported court appears in that event's own source sentence.
    for e in ans["events"]:
        assert e["courts"], e
        assert e["chunk_id"] and e["sentence"]
        assert any(c.lower() in e["sentence"].lower() for c in e["courts"])
    assert ans["evidence_chunk_ids"] == [e["chunk_id"] for e in ans["events"]]
    assert courts  # the fixture names courts
    # Events whose sentence names no court are listed as undetermined, never guessed.
    for u in ans["undetermined"]:
        assert u["courts"] == [] and "does not name a court" in u["reason"]


def test_cited_question_with_no_cited_events_says_so_without_inventing(graph):
    ans = answer_question("Which cases are referred to in this judgment?", graph)
    assert ans["intent"]["kind"] == "CITED"
    assert ans["events"] == [] and ans["status"] == "answered_empty"
    assert "does not prove" in ans["explanation"]


def test_cited_question_returns_only_cited_case_events(graph):
    doc = json.loads(json.dumps(graph))
    doc["events"][0]["narrative_scope"] = "cited_case"
    ans = answer_question("What precedents were cited?", doc)
    assert [e["event_id"] for e in ans["events"]] == [doc["events"][0]["event_id"]]
    assert all(e["narrative_scope"] == "cited_case" for e in ans["events"])


@pytest.mark.parametrize("q", [
    "What is the chronological sequence of events?",
    "What happened before the filing of the appeal?",
    "Which events occurred between the complaint and the final judgment?",
    "When was the appeal filed?",
])
def test_chronology_questions_are_answered_exactly_as_before(graph, q):
    assert answer_question(q, graph) == answer_temporal_question(q, graph, classify_intent(q))


REAL = Path(__file__).resolve().parents[2] / "temporal_data" / "upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_054fdf15.json"


@pytest.mark.skipif(not REAL.exists(), reason="cached Rudul Sah graph not present")
def test_real_judgment_court_answers_are_traceable():
    doc = json.loads(REAL.read_text(encoding="utf-8"))
    ans = answer_question("Which court passed the orders in this case?", doc)
    assert ans["intent"]["kind"] == "COURT"
    for e in ans["events"]:
        assert e["chunk_id"] and e["sentence"] and e["courts"]
    # Sequence still comes back in date order with every placed event traceable.
    seq = answer_question("What is the chronological sequence of events?", doc)
    dated = [e["event_date"] for e in seq["events"] if e["event_date"]]
    # Ordered by when each date starts ("1983-08" starts on 1983-08-01).
    start = lambda d: (d + "-01-01")[:10]  # noqa: E731
    assert [start(d) for d in dated] == sorted(start(d) for d in dated)
    assert all(e["chunk_id"] for e in seq["events"])


@pytest.mark.skipif(not REAL.exists(), reason="cached Rudul Sah graph not present")
def test_real_judgment_court_is_the_actor_not_any_court_in_the_sentence():
    """'Though the petitioner was acquitted by the Court of Sessions … on June 3,
    1968 he was released from the jail on October 16, 1982': the Court of
    Sessions acquitted him; it did not order the release."""
    doc = json.loads(REAL.read_text(encoding="utf-8"))
    acq = answer_question("Which court acquitted the petitioner?", doc)
    assert [e["courts"] for e in acq["events"]] == [["Court of Sessions"]]
    rel = answer_question("Which court ordered the release?", doc)
    # No court ordered it: the judgment names the Law Department of the Government of Bihar (executive).
    assert rel["events"] == [] and rel["status"] == "answered_not_a_court"
    assert [a["authorities"] for a in rel["authority_events"]] == [["Law Department of the Government of Bihar"]]
    assert "does not state that a court made this direction" in rel["explanation"]
    assert "mentions Court of Sessions but does not say it ordered this" in rel["undetermined"][0]["reason"]


def test_we_is_attributed_to_the_bench_writing_the_judgment():
    doc = build_graph_document("c", "X v. Y", extract_events("c", chunks_of(
        "The writ petition came up before us on April 26, 1983 when we adjourned it to August 1983.",
    )))
    hearing = [e for e in doc["events"] if e["event_type"] == "HEARING"]
    from app.services.temporal.graph_questions import THIS_BENCH, attributed_courts
    assert hearing and any(attributed_courts(e) == [THIS_BENCH] for e in hearing)
