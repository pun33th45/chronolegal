"""Regression tests for the P0 temporal attribution errors in
docs/research-readiness/FINAL_PRE_RELEASE_AUDIT.md, on the REAL Rudul Sah passages
(fixtures/rudul_sah_1983_passages.json), plus small synthetic texts for source attribution
(quoted affidavits, party submissions, denials). No LLM, no expected answer hard-coded
in the code under test: each assertion checks what the passage itself says.
"""

import json
from pathlib import Path

import pytest

from app.services.temporal.event_extractor import extract_events
from app.services.temporal.graph_questions import acting_authority, answer_question, directs
from app.services.temporal.knowledge_graph import build_graph_document
from app.services.temporal.reasoning import answer_temporal_question, resolve_anchor
from app.services.temporal.source_attribution import attribute, quoted_spans
from app.services.temporal.store import build_from_chunks

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def rudul():
    spec = json.loads((FIX / "rudul_sah_1983_passages.json").read_text(encoding="utf-8"))
    meta = {"case_id": spec["case_id"], "case_name": spec["case_name"]}
    chunks = [(p["text"], {**meta, "chunk_index": p["chunk_index"], "page_number": p["page_number"]})
              for p in spec["passages"]]
    return build_from_chunks(spec["case_id"], chunks)


def _ev(doc, **kw):
    return [e for e in doc["events"] if all(e.get(k) == v for k, v in kw.items())]


def chunks_of(*texts):
    return [(t, {"case_id": "c", "case_name": "X v. Y", "chunk_index": i}) for i, t in enumerate(texts)]


# ─── P0-2: "Which court issued the order of release?" ────────────────────────

@pytest.mark.parametrize("q", [
    "Which court issued the order of release?",
    "Who directed the release of the petitioner?",
    "Which court ordered the release?",
])
def test_release_was_directed_by_an_executive_authority_not_a_court(rudul, q):
    ans = answer_question(q, rudul)
    # Never the Supreme Court (or any court): the judgment names the Law Department.
    assert ans["events"] == [], ans["events"]
    assert ans["status"] == "answered_not_a_court"
    [auth] = ans["authority_events"]
    assert auth["authorities"] == ["Law Department of the Government of Bihar"]
    assert auth["event_date"] == "1982-10-14" and not auth["courts"]
    # (the report's page number sits inside the source line: "Law 512 Department")
    assert "Department of the Government of Bihar directed" in auth["sentence"] and "released" in auth["sentence"]
    assert "does not state that a court made this direction" in ans["explanation"]
    # The answer links to the passage that says so.
    assert auth["chunk_id"] in ans["evidence_chunk_ids"]
    # The release itself is listed, with why no actor is attributed to it.
    act = next(u for u in ans["undetermined"] if u["event_type"] == "RELEASE")
    assert "act itself" in act["reason"]


def test_an_order_merely_mentioning_the_release_is_not_an_order_of_release(rudul):
    """'…we passed an order … to the effect that the release of the petitioner cannot be the
    end of the matter' mentions the release; it does not direct it."""
    order = next(e for e in rudul["events"] if e["event_type"] == "ORDER_PASSED"
                 and "cannot be the end of the matter" in e["source_passage"]["sentence"])
    assert not directs(order, "RELEASE")
    law = next(e for e in rudul["events"] if e["event_date"] == "1982-10-14" and e["event_type"] == "ORDER_PASSED")
    assert directs(law, "RELEASE")
    assert acting_authority(law) == "Law Department of the Government of Bihar"
    assert acting_authority(order) is None  # "we" is the bench, not an executive body


# ─── P1-16: "Which court decided the case?" ──────────────────────────────────

@pytest.mark.parametrize("q", ["Which court decided the case?", "Which court decided this petition?"])
def test_case_decider_is_the_header_court_not_the_trial_courts(rudul, q):
    ans = answer_question(q, rudul)
    assert [e["courts"] for e in ans["events"]] == [["Supreme Court of India"]]
    assert ans["events"][0]["event_type"] == "JUDGMENT_DELIVERED" and ans["events"][0]["event_date"] == "1983-08-01"
    # Trial-court acts are reported as earlier steps, each with its date and event id, not as the answer.
    assert any("Court of Sessions" in o for o in ans["other_decisions"])
    assert "not the decision of this case" in ans["explanation"]


# ─── P1-17: "the order of 30.8.68" must match the order of that date ────────

def test_dated_anchor_matches_the_event_of_that_date(rudul):
    ev, score, _ = resolve_anchor("the order of 30.8.68", rudul["events"])
    assert ev is not None and ev["event_date"] == "1968-08-30" and ev["event_type"] == "ORDER_PASSED"


def test_interval_from_the_order_of_30_8_68_uses_that_date_and_flags_the_conflict(rudul):
    ans = answer_question("How long between the order of 30.8.68 and the release?", rudul)
    g = ans["gap"]
    assert g["computable"] and g["from"] == "1968-08-30" and g["to"] == "1982-10-16"
    assert g["days"] == 5160  # 30 Aug 1968 -> 16 Oct 1982, computed from the dates shown
    assert any("may state the same act" in n for n in g["notes"])
    assert ans["status"] == "answered_with_conflicts"


# ─── P1-14: two dates for (possibly) one acquittal ──────────────────────────

def test_conflicting_acquittal_dates_are_kept_not_normalised(rudul):
    acq = _ev(rudul, event_type="ACQUITTAL", narrative_scope="this_case")
    order = next(e for e in rudul["events"] if e["event_date"] == "1968-08-30")
    assert [a["event_date"] for a in acq] == ["1968-06-03"] and order["event_date"] == "1968-08-30"
    conflict = [c for c in rudul["contradictions"] if c.get("subtype") == "same_act_two_dates"]
    assert conflict and set(conflict[0]["events"]) == {acq[0]["event_id"], order["event_id"]}
    assert "neither date is preferred" in conflict[0]["detail"]
    # No order is asserted between them, in the relations or by the question engine.
    pair = {acq[0]["event_id"], order["event_id"]}
    assert not [r for r in rudul["relations"] if {r["source"], r["target"]} == pair]
    ans = answer_question("Was the order of 30.8.68 before the acquittal?", rudul)
    assert ans["status"] == "undetermined" and ans["relation"]["relation"] is None
    gap = answer_temporal_question("How long between the acquittal and the order of 30.8.68?", rudul)
    assert gap["gap"] and not gap["gap"]["computable"]


# ─── P1-15: statements in a quoted affidavit are attributed to it ────────────

def test_jailor_affidavit_events_are_attributed_to_the_affidavit(rudul):
    order = next(e for e in rudul["events"] if e["event_date"] == "1968-08-30")
    att = order["attribution"]
    assert att and att["kind"] == "quoted_document" and "affidavit" in att["document"].lower()
    assert "Jailor" in att["label"]
    # The judgment's own narrative of the acquittal is NOT attributed to anyone else.
    acq = next(e for e in rudul["events"] if e["event_type"] == "ACQUITTAL" and e["narrative_scope"] == "this_case")
    assert acq["attribution"] is None


def test_quoted_affidavit_party_submission_and_denial_are_distinguished():
    text = ("The respondent filed an affidavit of Shri Ram Lal, Superintendent: \"The petitioner was released on "
            "5 March 1990.\" Learned counsel for the State contended that the petitioner was arrested on "
            "1 January 1989. The petitioner denied that he was arrested on 1 January 1989. "
            "The High Court dismissed the petition on 4 April 1991.")
    events = extract_events("c", chunks_of(text))
    by_type = {}
    for e in events:
        by_type.setdefault(e["event_type"], []).append(e)
    rel = by_type["RELEASE"][0]
    assert rel["attribution"]["kind"] == "quoted_document"
    kinds = {(e["attribution"] or {}).get("kind") for e in by_type.get("ARREST", [])}
    assert "party_submission" in kinds and "party_denial" in kinds  # a denial is never merged into the claim
    dismissed = [e for e in events if e["event_date"] == "1991-04-04"]
    assert dismissed and dismissed[0]["attribution"] is None  # the court's own narrative


def test_the_courts_own_quoted_order_stays_its_narrative():
    text = "On 2 May 1990 we passed the following order: \"The petitioner shall be released forthwith.\""
    spans = quoted_spans(text)
    pos = text.index("released")
    assert attribute(text, spans, pos, text, 0) is None


@pytest.mark.parametrize("text,actor", [
    ("On 3 June 1985 the Home Department of the State Government directed that the petitioner be released.",
     "Home Department of the State Government"),
    ("An order was passed by the District Magistrate on 3 June 1985 that the petitioner be released forthwith.",
     "District Magistrate"),
])
def test_executive_actor_is_named_exactly(text, actor):
    doc = build_graph_document("c", "X v. Y", extract_events("c", chunks_of(text)))
    ans = answer_question("Which court ordered the release?", doc)
    assert ans["events"] == [] and ans["status"] == "answered_not_a_court"
    assert [a["authorities"] for a in ans["authority_events"]] == [[actor]]


def test_a_court_named_as_actor_is_not_an_executive_authority():
    doc = build_graph_document("c", "X v. Y", extract_events("c", chunks_of(
        "On 3 June 1985 the High Court directed that the petitioner be released.")))
    ans = answer_question("Which court ordered the release?", doc)
    assert ans["authority_events"] == [] and [e["courts"] for e in ans["events"]] == [["High Court"]]


def test_head_noun_breaks_anchor_ties():
    events = extract_events("c", chunks_of(
        "The appellant filed an appeal on 2 April 2012.",
        "The appeal was heard on 9 September 2013.",
    ))
    ev, _, _ = resolve_anchor("hearing of the appeal", events)
    assert ev is not None and ev["event_type"] == "HEARING"
