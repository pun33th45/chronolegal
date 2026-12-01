"""Module A: temporal expressions, legal event extraction, relations,
contradiction detection, knowledge graph and its store.

No database, no network, no model: the extractor is rule-based."""

from datetime import date

import pytest

from app.services.temporal.event_extractor import extract_events, stitch_passages
from app.services.temporal.knowledge_graph import build_graph_document, to_networkx
from app.services.temporal.relations import date_relation, detect_contradictions
from app.services.temporal.sentences import sentences
from app.services.temporal.temporal_expressions import find_temporal_expressions, interval


def chunks_of(*texts, case_id="case-x", case_name="A v. B"):
    return [(t, {"case_id": case_id, "case_name": case_name, "chunk_index": i, "page_number": 1})
            for i, t in enumerate(texts)]


def by_type(events, etype):
    return [e for e in events if e["event_type"] == etype]


# ─── Temporal expressions ────────────────────────────────────────────────────

@pytest.mark.parametrize("text,iso,precision", [
    ("on June 3, 1968 he", "1968-06-03", "day"),
    ("on 26th August, 1986 addressed", "1986-08-26", "day"),
    ("issued on 9.2.1987 to", "1987-02-09", "day"),
    ("released on 16.10.82 in", "1982-10-16", "day"),
    ("order dated 31 st October, 2013", "2013-10-31", "day"),
    ("in February 1979, second", "1979-02", "month"),
    ("ratified in 1979 with", "1979", "year"),
])
def test_dates_are_normalised_at_their_own_precision(text, iso, precision):
    found = [t for t in find_temporal_expressions(text) if t.kind == "date"]
    assert len(found) == 1
    assert found[0].iso == iso
    assert found[0].precision == precision


def test_two_digit_year_is_flagged():
    t = find_temporal_expressions("letter dated 29.7.87")[0]
    assert t.iso == "1987-07-29" and t.qualifier == "two_digit_year"


def test_approximate_month_keeps_month_precision():
    t = [x for x in find_temporal_expressions("adjourned to the first week of August 1983") if x.kind == "date"][0]
    assert t.precision == "month" and t.qualifier == "approximate" and t.iso == "1983-08"


def test_citation_and_statute_years_are_not_event_dates():
    text = ("This Court in Joginder Kumar Vs. State [1994 (4) SCC, 260] held. "
            "Chapter V of Criminal Procedure Code, 1973 deals with arrest. 1983 AIR 1086")
    assert [t for t in find_temporal_expressions(text) if t.kind == "date"] == []


def test_ranges_are_joined():
    t = find_temporal_expressions("He was detained from June 3, 1968 to October 16, 1982.")[0]
    assert t.kind == "range" and t.value_start == date(1968, 6, 3) and t.value_end == date(1982, 10, 16)
    y = find_temporal_expressions("between 1985 and 1990 the dispute continued")[0]
    assert y.kind == "range" and y.qualifier == "approximate"


def test_relative_and_anaphoric_cues_have_no_value():
    found = find_temporal_expressions("Thereafter he filed it. On that date we passed an order.")
    kinds = {(t.text.lower(), t.kind) for t in found}
    assert ("thereafter", "relative") in kinds and ("on that date", "anaphoric") in kinds
    assert all(t.value_start is None for t in found)


def test_impossible_and_future_dates_are_rejected():
    assert find_temporal_expressions("on 31.02.1990") == []
    assert [t for t in find_temporal_expressions("on 1.1.2999") if t.kind == "date"] == []


def test_interval_of_month_and_year_precision():
    assert interval("month", "1983-02") == (date(1983, 2, 1), date(1983, 2, 28))
    assert interval("year", "1979") == (date(1979, 1, 1), date(1979, 12, 31))
    assert interval("unknown", None) is None


def test_sentence_splitter_keeps_legal_abbreviations():
    s = sentences("Writ Petition (Crl.) No. 539 of 1986 was filed by D.K. Basu. Notice was issued on 9.2.1987. Art. 21 applies.")
    assert s == [
        "Writ Petition (Crl.) No. 539 of 1986 was filed by D.K. Basu.",
        "Notice was issued on 9.2.1987.",
        "Art. 21 applies.",
    ]


# ─── Event extraction ───────────────────────────────────────────────────────

RUDUL = chunks_of(
    "Though the petitioner was acquitted by the Court of Sessions, Muzaffarpur, on June 3, 1968 he was "
    "released from the jail on October 16, 1982.",
    "This petition came up before us on November 22, 1982 when we were informed that the petitioner was already released. "
    "The Writ Petition was listed before us on March 31, 1983. We passed a specific order on that date.",
    "On April 16, 1983, Shri Alakh Deo Singh, Jailor, filed an affidavit in pursuance of that order.",
)


def test_events_have_types_dates_and_source_passages():
    events = extract_events("case-x", RUDUL)
    acq = by_type(events, "ACQUITTAL")[0]
    rel = by_type(events, "RELEASE")[0]
    assert acq["event_date"] == "1968-06-03" and rel["event_date"] == "1982-10-16"
    for e in events:
        sp = e["source_passage"]
        assert sp["chunk_id"].startswith("case-x__chunk_")
        assert sp["sentence"] and e["event_description"] in sp["sentence"]
        assert e["source_document"]["case_id"] == "case-x"
        assert 0 < e["confidence"] <= 0.95


def test_dates_are_never_invented():
    events = extract_events("case-x", RUDUL)
    order = [e for e in by_type(events, "ORDER_PASSED") if "specific order" in e["event_description"]][0]
    assert order["event_date"] is None and order["date_precision"] == "unknown"
    # its date is only linked through the "on that date" cue, never filled in
    assert order["cue"]["relation"] == "SIMULTANEOUS"
    hearing = [e for e in events if e["event_date"] == "1983-03-31"][0]
    assert order["cue"]["antecedent"] == hearing["event_id"]


def test_cue_points_at_the_named_earlier_event():
    events = extract_events("case-x", RUDUL)
    affidavit = by_type(events, "EVIDENCE_SUBMITTED")[0]
    order = [e for e in by_type(events, "ORDER_PASSED") if "specific order" in e["event_description"]][0]
    assert affidavit["cue"] == {"text": "in pursuance of that order", "relation": "AFTER", "antecedent": order["event_id"]}


def test_undated_restatement_is_not_a_new_event():
    events = extract_events("case-x", RUDUL)
    assert len(by_type(events, "RELEASE")) == 1  # "already released" is a restatement


def test_overlapping_passages_do_not_duplicate_events():
    a = "The appellant was arrested on 5 May 2010 at Patna. Thereafter the appellant filed a bail application."
    b = "Thereafter the appellant filed a bail application. Bail was granted on 7 May 2010."
    events = extract_events("case-x", chunks_of(a, b))
    assert len(by_type(events, "ARREST")) == 1
    assert len(by_type(events, "PETITION_FILED")) == 1
    doc = stitch_passages("case-x", chunks_of(a, b))
    assert doc.text.count("filed a bail application") == 1


def test_missing_dates_give_null_with_explicit_precision():
    events = extract_events("case-x", chunks_of("The appellant preferred an appeal before the High Court."))
    appeal = by_type(events, "APPEAL_FILED")[0]
    assert appeal["event_date"] is None and appeal["date_precision"] == "unknown"
    assert appeal["confidence"] < 0.6


def test_events_from_cited_precedents_are_scoped():
    text = ("State of M.P. Vs. Shyamsunder Trivedi [1995 (3) Scale, 343] is an apt case. In that case, "
            "Nathu Banjara was released from custody on 13.10.1981. The deceased had been brought alive.")
    events = extract_events("case-x", chunks_of(text))
    assert events and all(e["narrative_scope"] == "cited_case" for e in events)


def test_case_number_year_dates_the_filing():
    events = extract_events("case-x", chunks_of("ORIGINAL JURISDICTION: Writ Petition (Criminal) No. 1987 of 1982."))
    pet = by_type(events, "PETITION_FILED")[0]
    assert pet["event_date"] == "1982" and pet["date_precision"] == "year"


def test_judgment_date_header_becomes_an_event():
    events = extract_events("case-x", chunks_of("PETITIONER: X Vs. RESPONDENT: Y DATE OF JUDGMENT: 18/12/1996 BENCH: A"))
    j = by_type(events, "JUDGMENT_DELIVERED")[0]
    assert j["event_date"] == "1996-12-18"


def test_future_compliance_date_is_a_deadline_not_an_occurrence():
    events = extract_events("case-x", chunks_of(
        "The aforesaid directions shall be complied with by the State Governments by 31st December, 2006."))
    assert [e["event_type"] for e in events] == ["DEADLINE"]


def test_entities_are_extracted_from_the_event_text():
    events = extract_events("case-x", RUDUL)
    aff = by_type(events, "EVIDENCE_SUBMITTED")[0]
    assert any("Alakh Deo Singh" in p for p in aff["entities"]["persons"])


def test_real_judgment_fixture_extracts_dated_events():
    from pathlib import Path

    text = (Path(__file__).parent / "fixtures" / "arnesh_kumar_2014.txt").read_text(encoding="utf-8")
    parts = [text[i:i + 1500] for i in range(0, len(text), 1500)]
    events = extract_events("arnesh", chunks_of(*parts, case_id="arnesh"))
    dated = {(e["event_type"], e["event_date"]) for e in events if e["event_date"]}
    assert ("APPEAL_FILED", "2014") in dated
    assert ("JUDGMENT_DELIVERED", "2014-07-02") in dated


# ─── Relations and contradictions ───────────────────────────────────────────

def ev(eid, date_, precision="day", etype="HEARING", desc="x", scope="this_case", end=None, cue=None, pos=0):
    return {
        "event_id": eid, "event_type": etype, "event_label": etype.title(), "event_description": desc,
        "event_date": date_, "event_date_end": end, "date_precision": precision, "narrative_scope": scope,
        "confidence": 0.9, "doc_position": pos, "cue": cue, "entities": {},
        "source_passage": {"chunk_id": f"c__chunk_{pos}", "chunk_index": pos, "sentence": desc},
    }


@pytest.mark.parametrize("a,b,expected", [
    (ev("E1", "1983-03-31"), ev("E2", "1983-04-16"), "BEFORE"),
    (ev("E1", "1983-04-16"), ev("E2", "1983-03-31"), "AFTER"),
    (ev("E1", "1983-03-31"), ev("E2", "1983-03-31"), "SIMULTANEOUS"),
    (ev("E1", "1968-06-03/1982-10-16", "range"), ev("E2", "1977-02-18"), "INCLUDES"),
    (ev("E1", "1977-02-18"), ev("E2", "1968-06-03/1982-10-16", "range"), "DURING"),
    (ev("E1", "1970-01-01/1980-12-31", "range"), ev("E2", "1975-01-01/1985-12-31", "range"), "OVERLAP"),
])
def test_interval_relations(a, b, expected):
    assert date_relation(a, b)[0] == expected


def test_imprecise_dates_give_no_relation():
    rel, reason = date_relation(ev("E1", "1983", "year"), ev("E2", "1983-04-16"))
    assert rel is None and "cannot be determined" in reason
    rel, _ = date_relation(ev("E1", "1983-04", "month"), ev("E2", "1983-04-16"))
    assert rel is None


def test_cue_contradicting_dates_is_reported_not_resolved():
    events = [
        ev("E1", "1990-05-01", etype="ORDER_PASSED", pos=0),
        ev("E2", "1990-04-01", etype="EVIDENCE_SUBMITTED", pos=1,
           cue={"text": "in pursuance of that order", "relation": "AFTER", "antecedent": "E1"}),
    ]
    doc = build_graph_document("c", "C", events)
    types = {c["type"] for c in doc["contradictions"]}
    assert "RELATION_CONFLICT" in types
    # both pieces of evidence are kept; the events keep their stated dates
    conflict = next(c for c in doc["contradictions"] if c["type"] == "RELATION_CONFLICT")
    assert len(conflict["evidence"]) == 2
    assert [e["event_date"] for e in doc["events"]] == ["1990-05-01", "1990-04-01"]


def test_cycle_in_stated_order_is_detected():
    events = [
        ev("E1", None, "unknown", pos=0, cue={"text": "thereafter", "relation": "AFTER", "antecedent": "E2"}),
        ev("E2", None, "unknown", pos=1, cue={"text": "thereafter", "relation": "AFTER", "antecedent": "E1"}),
    ]
    rels = build_graph_document("c", "C", events)["relations"]
    found = detect_contradictions(events, rels)
    assert any(c["type"] == "CYCLE" for c in found)


def test_conflicting_judgment_dates_are_reported():
    events = [ev("E1", "1996-12-18", etype="JUDGMENT_DELIVERED"), ev("E2", "1996-12-19", etype="JUDGMENT_DELIVERED", pos=1)]
    found = detect_contradictions(events, [])
    assert any(c["type"] == "DATE_CONFLICT" and c["severity"] == "conflict" for c in found)


def test_procedural_event_after_judgment_is_flagged():
    events = [ev("E1", "2000-01-01", etype="JUDGMENT_DELIVERED"), ev("E2", "2001-01-01", etype="APPEAL_FILED", pos=1)]
    assert any(c["type"] == "CHRONOLOGY_ANOMALY" for c in detect_contradictions(events, []))


def test_graph_document_round_trips_to_networkx():
    events = extract_events("case-x", RUDUL)
    doc = build_graph_document("case-x", "A v. B", events)
    g = to_networkx(doc)
    event_nodes = [n for n, d in g.nodes(data=True) if d.get("kind") == "event"]
    assert len(event_nodes) == len(events)
    assert any(d.get("relation") == "BEFORE" for _, _, d in g.edges(data=True))
    assert any(d.get("relation") == "INVOLVES" for _, _, d in g.edges(data=True))
    assert doc["stats"]["events"] == len(events)


@pytest.mark.asyncio
async def test_store_builds_once_and_reuses(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.services.temporal import store

    monkeypatch.setattr(settings, "TEMPORAL_DATA_DIR", str(tmp_path))
    first = await store.get_or_build("case-x", chunks=RUDUL)
    assert (tmp_path / "case-x.json").exists()
    again = await store.get_or_build("case-x", chunks=[])  # would be empty if rebuilt
    assert again["events"] == first["events"]
    store.delete("case-x")
    assert not (tmp_path / "case-x.json").exists()


def test_store_rejects_path_traversal():
    from app.services.temporal import store

    with pytest.raises(ValueError):
        store.graph_path("../etc/passwd")
    assert store.load("../x") is None
