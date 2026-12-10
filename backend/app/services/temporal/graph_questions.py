"""Graph questions beyond chronology, for the case Events tab (no LLM).

Two question kinds the chronology engine (reasoning.py) does not cover:

- COURT: "Which court issued the order of release?" - the courts named in the
  source sentence of the decision/order events (or of the one event the
  question names). A court that the sentence does not name is reported as
  not stated, never guessed.
- CITED: "Which cases are referred to in this judgment?" - events the
  extractor attributed to a cited precedent (narrative_scope "cited_case"),
  kept apart from this case's own events, each with its source sentence.

Everything else goes to reasoning.answer_temporal_question unchanged. This
module is used only by POST /temporal/{case_id}/query; Research Chat keeps
using reasoning.classify_intent, so chat answers are not affected.

The answer has the same shape as reasoning.answer_temporal_question, so the
frontend renders it with the same view; events carry an extra "courts" list.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.temporal.reasoning import (
    _BETWEEN,
    TemporalIntent,
    _clean_anchor,
    _gap,
    _summary,
    anchor_types,
    answer_temporal_question,
    classify_intent,
    resolve_anchor,
)

# Only questions that ASK for a court ("which court…", "who passed…"); a
# chronology question that merely mentions one ("what happened after the
# court passed the order?") stays with the chronology engine.
_VERBS = (
    r"issued|passed|made|delivered|decided|gave|pronounced|ordered|acquitted|convicted|dismissed|allowed"
    r"|heard|adjourned|granted|released|directed"
)
_COURT = re.compile(
    rf"^\s*(?:(?:which|what)\s+court|who\s+(?:{_VERBS}))\b|\b(?:by|from|in)\s+which\s+court\b",
    re.I,
)
_CITED = re.compile(
    r"^\s*(?:which|what|list|name)\b.*\b(?:cases?|judgments?|decisions?|precedents?)\b.*"
    r"\b(?:cited|referred|relied|discussed|mentioned)\b"
    r"|\b(?:cited|referred(?:\s+to)?|relied(?:\s+(?:up)?on)?)\s+(?:cases?|judgments?|decisions?|precedents?)\b"
    r"|^\s*(?:which|what)\s+precedents?\b",
    re.I,
)
# Anchor for COURT questions: the verb and what follows it. The verb is kept:
# "acquitted the petitioner" names the acquittal, while "the petitioner"
# alone would match any event about him.
_COURT_ANCHOR = re.compile(rf"\b(?P<a>(?:{_VERBS})\s+.+?)(?:\?|$)", re.I)
# Events whose court is the natural question ("who decided / ordered").
DECISION_TYPES = {"JUDGMENT_DELIVERED", "DECISION", "ORDER_PASSED", "ACQUITTAL", "CONVICTION", "HEARING", "NOTICE_ISSUED"}
# Orders and decisions proper (no hearings), for "the order(s)" and "two decisions".
ORDER_TYPES = {"ORDER_PASSED", "DECISION", "ACQUITTAL", "CONVICTION", "NOTICE_ISSUED", "JUDGMENT_DELIVERED"}
_ANCHOR_MIN = 0.4
# Words that do not single out one event: "issued the order", "passed the orders in this case".
_GENERIC = {"the", "a", "an", "this", "that", "these", "those", "all", "any", "order", "orders", "in", "case",
            "matter", "court", "which", "of", "its", "final", "said"}
_NOUN_TYPES = {
    "order": ORDER_TYPES - {"JUDGMENT_DELIVERED"}, "orders": ORDER_TYPES - {"JUDGMENT_DELIVERED"},
    "judgment": {"JUDGMENT_DELIVERED"}, "judgement": {"JUDGMENT_DELIVERED"},
    "hearing": {"HEARING"}, "hearings": {"HEARING"},
}

# "What was the sequence of proceedings?" — court proceedings only, not every event of the story.
_PROCEEDINGS = re.compile(
    r"\b(?:sequence|order|history|course|chronology|stages?|steps?|timeline)\s+of\s+(?:the\s+)?"
    r"(?:court\s+)?(?:proceedings|litigation|hearings)\b|\bprocedural\s+(?:history|steps|sequence)\b"
    r"|\bproceedings\s+in\s+(?:this|the)\s+(?:case|matter)\b",
    re.I,
)
PROCEEDING_TYPES = {
    "PETITION_FILED", "APPEAL_FILED", "COMPLAINT_REGISTERED", "HEARING", "ORDER_PASSED", "DECISION",
    "NOTICE_ISSUED", "EVIDENCE_SUBMITTED", "ACQUITTAL", "CONVICTION", "JUDGMENT_DELIVERED",
}
# "What changed between two decisions?" / "… between the acquittal and the release?"
_CHANGE = re.compile(r"\b(?:what|anything)\s+(?:has\s+|had\s+)?(?:changed|was\s+different)\b|\bchanges?\s+between\b",
                     re.I)
_GENERIC_PAIR = re.compile(r"^(?:the\s+)?(?:two|both|consecutive|successive)?\s*(?:decisions?|orders?|judg(?:e)?ments?)$",
                           re.I)


def classify_graph_question(question: str) -> str | None:
    q = " ".join((question or "").split())
    if _COURT.search(q):
        return "COURT"
    if _CITED.search(q):
        return "CITED"
    if _PROCEEDINGS.search(q):
        return "PROCEEDINGS"
    if _CHANGE.search(q):
        return "CHANGE"
    return None


def _base(question: str, kind: str, doc: dict[str, Any]) -> dict[str, Any]:
    events_all = doc.get("events", [])
    return {
        "intent": {"kind": kind, "anchors": [], "asserted_relation": None}, "question": question,
        "status": "answered", "case_id": doc.get("case_id"), "case_name": doc.get("case_name"),
        "anchors": [], "events": [], "undetermined": [], "relation": None, "gap": None,
        "excluded_cited_events": sum(1 for e in events_all if e["narrative_scope"] == "cited_case"),
        "contradictions": [], "explanation": "", "evidence_chunk_ids": [],
    }


THIS_BENCH = "this Court (the bench delivering this judgment)"


def attributed_courts(e: dict) -> list[str]:
    """Courts the source sentence names as the ACTOR of this event - not every
    court in the sentence. "acquitted by the Court of Sessions … he was
    released …" attributes the acquittal to the Court of Sessions, but not
    the release. Accepted patterns: "<trigger> … by (the) <court>" and
    "<court> … <trigger>" a few words apart; "we <trigger>" is the bench
    writing this judgment."""
    s = e["source_passage"].get("sentence") or ""
    low = s.lower()
    trig = (e.get("trigger") or "").lower().strip()
    t0 = low.find(trig) if trig else -1
    if t0 < 0:
        return []
    t1 = t0 + len(trig)
    out: list[str] = []
    if re.search(r"\bwe\s+(?:have\s+|had\s+|then\s+)?$", low[max(0, t0 - 16):t0]) or trig.startswith("we "):
        out.append(THIS_BENCH)
    for court in (e.get("entities") or {}).get("courts") or []:
        c = court.lower()
        for m in re.finditer(re.escape(c), low):
            if t0 <= m.start() and m.end() <= t1:  # the trigger itself names the court ("High Court directed")
                out.append(court)
                break
            after = low[t1:m.start()] if m.start() >= t1 else None
            before = low[m.end():t0] if m.end() <= t0 else None
            if after is not None and len(after) <= 60 and not re.search(r"[.;]", after) \
                    and re.search(r"\bby\s+(?:the\s+)?(?:learned\s+)?$", after):
                out.append(court)
                break
            if before is not None and len(before) <= 40 and not re.search(r"[.;,]", before):
                out.append(court)
                break
    if not out and learned_judge_antecedent(e):
        out.append(learned_judge_antecedent(e))
    return out


_LEARNED = re.compile(r"\bthe\s+learned\s+(?:trial\s+)?(?:judge|magistrate)\s+$")
# Page headers the law report inserts into the running text ("http://JUDIS.NIC.IN SUPREME COURT OF INDIA Page 3 of 6").
_PAGE_HEADER = re.compile(r"judis\.nic\.in\s+supreme\s+court\s+of\s+india\s+page\s+\d+\s+of\s+\d+", re.I)


def learned_judge_antecedent(e: dict) -> str | None:
    """'… before the Additional Sessions Judge, Muzaffarpur and on 30.8.68 the learned Judge passed …':
    'the learned Judge' right before the trigger refers back to the one judge / magistrate named
    earlier in the SAME sentence. None when there is no such judge or more than one."""
    s = (e["source_passage"].get("sentence") or "").lower()
    trig = (e.get("trigger") or "").lower().strip()
    t0 = s.find(trig) if trig else -1
    if t0 < 0 or not _LEARNED.search(s[max(0, t0 - 40):t0]):
        return None
    judges = {c.lower(): c for c in (e.get("entities") or {}).get("courts") or []
              if re.search(r"judge|magistrate", c, re.I) and 0 <= s.find(c.lower()) < t0}
    return next(iter(judges.values())) if len(judges) == 1 else None


def mentioned_courts(e: dict) -> list[str]:
    """Courts named in the sentence, minus those that only appear in an inserted page header."""
    s = _PAGE_HEADER.sub(" ", e["source_passage"].get("sentence") or "").lower()
    return [c for c in (e.get("entities") or {}).get("courts") or [] if c.lower() in s]


def _separate_opinion(e: dict, doc: dict | None) -> dict | None:
    return ((doc or {}).get("case_graph") or {}).get("event_opinion", {}).get(e["event_id"])


def acting_courts(e: dict, doc: dict | None = None) -> list[str]:
    """attributed_courts, except that "we" inside a separate opinion is that judge, not the Court."""
    courts = attributed_courts(e)
    if _separate_opinion(e, doc):
        courts = [c for c in courts if c != THIS_BENCH]
    return courts


def is_header_judgment(e: dict) -> bool:
    """The judgment under review, dated by the report header's "DATE OF JUDGMENT" field."""
    return (e.get("event_type") == "JUDGMENT_DELIVERED" and e.get("narrative_scope") == "this_case"
            and "DATE OF JUDGMENT" in ((e.get("source_passage") or {}).get("sentence") or "").upper())


def _deciding_court(doc: dict | None) -> str | None:
    """The court the judgment's header names as deciding the case (case graph), if any."""
    cg = (doc or {}).get("case_graph") or {}
    labels = {n["id"]: n["label"] for n in cg.get("nodes", [])}
    for ed in cg.get("edges", []):
        if ed.get("type") == "COURT_DECIDED_CASE":
            return labels.get(ed["source"])
    return None


def _with_courts(e: dict, doc: dict | None = None) -> dict:
    named = mentioned_courts(e)
    acting = acting_courts(e, doc)
    deciding = _deciding_court(doc)
    if deciding and THIS_BENCH in acting:
        # "we" / "this Court" is the bench delivering the judgment; name the court
        # the header says decided the case, and say how it was attributed.
        acting = [f"{deciding} (this bench)" if c == THIS_BENCH else c for c in acting]
    out = {**_summary(e), "courts": acting, "courts_mentioned": named, "narrative_scope": e["narrative_scope"]}
    if deciding and not acting and is_header_judgment(e):
        acting = [deciding]
        out = {**out, "courts": acting}
        out["court_note"] = f"this judgment; its header names the court ({deciding}) and the date of judgment"
    if deciding and f"{deciding} (this bench)" in acting:
        out["court_note"] = (f"“we” / “this Court” is the bench delivering this judgment; the judgment’s header "
                             f"names the court as {deciding}")
    ante = learned_judge_antecedent(e)
    if ante and ante in acting:
        out["court_note"] = f"“the learned Judge” in this sentence refers back to {ante}, named earlier in the same sentence"
    op = _separate_opinion(e, doc)
    if op:
        out["opinion"] = op
    if not acting:
        authority = acting_authority(e)
        if authority:
            out["authorities"] = [authority]
    att = e.get("attribution")
    if att:
        out["attribution"] = att.get("label")
    return out


def _date_key(e: dict) -> tuple:
    return (e["event_date"] is None, e["event_date"] or "", e["doc_position"])


# ─── Who acted, when it was not a court ──────────────────────────────────────
# "It was on October 14, 1982 that the Law Department of the Government of Bihar
# directed that the petitioner should be released": an executive authority, not a court.
_EXECUTIVE = re.compile(
    r"\b(?:department|government|ministry|minister|secretary|police|superintendent|jail(?:or|er)?|collector"
    r"|commissioner|inspector[- ]general|i\.\s?g\.|governor|administration|district\s+magistrate|union\s+of\s+india"
    r"|state\s+of\s+[a-z]+)\b",
    re.I,
)
_JUDICIAL = re.compile(r"\b(?:court|judge|bench|tribunal|justice|judicial)\b", re.I)


def _clean_actor(s: str) -> str:
    # A leading date phrase is not part of the actor ("On 3 June 1985 the Home Department …").
    s = re.sub(r"^\s*(?:it\s+was\s+)?(?:on|in|dated|by)\s+.*?\b\d{4}\b\s*,?\s*", "", s, flags=re.I)
    s = re.sub(r"\s\d{1,4}(?=\s)", " ", f" {s} ")  # page numbers the law report puts inside a line ("Law 512 Department")
    s = re.sub(r"^\s*(?:the|a|an)\s+", "", " ".join(s.split()), flags=re.I)
    return s.strip(" ,;:")


def acting_authority(e: dict) -> str | None:
    """A non-court body the event's OWN clause names as the actor: the subject right before
    the trigger ("… that the Law Department of the Government of Bihar directed …") or the
    agent after it ("directed by the State Government"). None when the clause names a court,
    "we", or no executive body."""
    s = e["source_passage"].get("sentence") or ""
    low = s.lower()
    trig = (e.get("trigger") or "").lower().strip()
    t0 = low.find(trig) if trig else -1
    if t0 < 0 or attributed_courts(e):
        return None
    before = s[:t0]
    cut = max(before.rfind("."), before.rfind(";"), before.rfind(":"), before.rfind(","),
              before.lower().rfind(" that ") + 5 if " that " in before.lower() else -1)
    subject = before[cut + 1:] if cut >= 0 else before
    if len(subject) <= 90 and _EXECUTIVE.search(subject) and not _JUDICIAL.search(subject):
        return _clean_actor(subject)
    after = s[t0 + len(trig):t0 + len(trig) + 90]
    # "… passed by the District Magistrate on 3 June 1985 that …": the agent ends before a date,
    # a clause ("that …") or a preposition.
    m = re.match(r"[^.;]*?\bby\s+(?P<a>(?:the\s+)?[A-Z](?:(?!\s(?:on|in|at|dated|that|to|for|and|vide|under|whereby)\b)"
                 r"[^.;,\d]){2,70})", after)
    if m and _EXECUTIVE.search(m.group("a")) and not _JUDICIAL.search(m.group("a")):
        return _clean_actor(m.group("a"))
    return None


# What an order directs: "directed that the petitioner should be released", "ordered his release".
_DIRECTED_ACT = {
    "RELEASE": r"releas\w*|set\s+at\s+liberty|set\s+free|freed",
    "ARREST": r"arrest\w*|taken\s+into\s+custody",
}


def directs(e: dict, etype: str) -> bool:
    """Does the order's own clause (after its trigger) direct ``etype``? A clause that only
    mentions it ("…to the effect that the release of the petitioner cannot be the end of the
    matter") does not."""
    pat = _DIRECTED_ACT.get(etype)
    s = e["source_passage"].get("sentence") or ""
    trig = (e.get("trigger") or "").lower().strip()
    t0 = s.lower().find(trig) if trig else -1
    if not pat or t0 < 0:
        return False
    content = s[t0 + len(trig):t0 + len(trig) + 200].split(". ")[0]
    return bool(
        re.search(rf"\b(?:should|shall|must|be|to\s+be|is\s+to\s+be)\s+(?:be\s+)?(?:forthwith\s+|immediately\s+)?(?:{pat})",
                  content, re.I)
        or re.match(rf"\s*(?:that\s+)?(?:the\s+|his\s+|her\s+|their\s+)?(?:immediate\s+)?(?:{pat})\b", content, re.I)
    )


# "Which court decided the case?" — the case-level decision, not every decision in the story.
_CASE_DECIDER = re.compile(
    r"\b(?:decided|disposed\s+of|delivered|pronounced|gave|rendered)\s+(?:the|this)\s+"
    r"(?:case|matter|petition|writ\s+petition|appeal|judg(?:e)?ment)\b",
    re.I,
)


def _answer_case_decider(result: dict, own: list[dict], doc: dict, deciding: str) -> dict:
    header = next((e for e in own if is_header_judgment(e)), None)
    result["events"] = [_with_courts(header, doc)] if header else []
    result["evidence_chunk_ids"] = [header["source_passage"].get("chunk_id")] if header else []
    others = []
    for e in sorted((x for x in own if x["event_type"] in ORDER_TYPES and x is not header), key=_date_key):
        cs = [c for c in acting_courts(e, doc) if c != THIS_BENCH]
        if cs:
            others.append(f"{', '.join(cs)} ({e['event_label'].lower()}, {e['event_date'] or 'date not stated'}, "
                          f"{e['event_id']})")
    result["other_decisions"] = others
    when = f" on {header['event_date']}" if header and header.get("event_date") else ""
    result["explanation"] = (
        f"{deciding} decided this case{when}: the judgment's header names the court and the date of judgment."
        + (" Earlier steps in the story were taken by other courts and are not the decision of this case: "
           + "; ".join(others) + "." if others else "")
    )
    return result


def answer_court(question: str, doc: dict[str, Any]) -> dict[str, Any]:
    result = _base(question, "COURT", doc)
    own = [e for e in doc.get("events", []) if e["narrative_scope"] == "this_case"]
    if not own:
        result["status"] = "no_events"
        result["explanation"] = "No events could be extracted from this judgment."
        return result
    deciding = _deciding_court(doc)
    if deciding and _CASE_DECIDER.search(question):
        return _answer_case_decider(result, own, doc, deciding)
    pool = sorted((e for e in own if e["event_type"] in DECISION_TYPES), key=_date_key)
    m = _COURT_ANCHOR.search(question)
    directed_types: set[str] = set()
    if m:
        phrase = m.group("a").strip(" ?.,")
        words = re.findall(r"[a-z]+", phrase.lower())[1:]  # after the verb
        # "the order of release" / "directed the release" / "released the petitioner": who ordered
        # the act. Only orders whose own clause DIRECTS it count, plus the act itself.
        directed_types = anchor_types(phrase) & set(_DIRECTED_ACT)
    if m and directed_types:
        directing = [e for e in own if e["event_type"] in ORDER_TYPES and any(directs(e, t) for t in directed_types)]
        acts = [e for e in own if e["event_type"] in directed_types]
        pool = sorted(directing, key=_date_key) + sorted(acts, key=_date_key)
        result["intent"]["anchors"] = [phrase]
        result["anchors"] = [{"phrase": phrase, "event_id": (directing or acts or [{}])[0].get("event_id"),
                              "score": 1.0 if directing or acts else 0.0,
                              "event_label": (directing or acts or [{}])[0].get("event_label"),
                              "event_date": (directing or acts or [{}])[0].get("event_date"),
                              "candidates": [{"event_id": e["event_id"], "score": 1.0} for e in pool[:3]],
                              "matched_by": "orders whose own wording directs the act, and the act itself"}]
    elif m:
        if words and all(w in _GENERIC for w in words):
            # "issued the order" names no particular order: answer for every order, each traceable,
            # instead of picking one arbitrarily.
            nouns = [w for w in words if w in _NOUN_TYPES]
            wanted = _NOUN_TYPES[nouns[0]] if nouns else DECISION_TYPES
            pool = sorted((e for e in own if e["event_type"] in wanted), key=_date_key)
            result["intent"]["anchors"] = []
        else:
            # When the verb itself names an event type ("adjourned" -> hearing,
            # "acquitted" -> acquittal), match among events of that type first.
            verb_types = anchor_types(phrase.split()[0])
            typed = [e for e in own if e["event_type"] in verb_types]
            ev, score, cands = resolve_anchor(phrase, typed or own)
            result["anchors"] = [{
                "phrase": phrase, "event_id": ev["event_id"] if ev and score >= _ANCHOR_MIN else None, "score": score,
                "event_label": ev["event_label"] if ev else None, "event_date": ev["event_date"] if ev else None,
                "candidates": cands,
            }]
            result["intent"]["anchors"] = [phrase]
            if ev and score >= _ANCHOR_MIN:
                pool = [ev]
    summaries = {e["event_id"]: _with_courts(e, doc) for e in pool}
    named = [e for e in pool if summaries[e["event_id"]]["courts"]]
    executive = [e for e in pool if e not in named and summaries[e["event_id"]].get("authorities")]
    result["events"] = [summaries[e["event_id"]] for e in named]
    result["authority_events"] = [summaries[e["event_id"]] for e in executive]
    undetermined = []
    for e in pool:
        if e in named or e in executive:
            continue
        mentioned = mentioned_courts(e)
        orgs = (e.get("entities") or {}).get("organizations") or []
        op = _separate_opinion(e, doc)
        if e["event_type"] in directed_types:
            reason = "this is the act itself; the sentence does not name who ordered or carried it out"
            if mentioned:
                reason += f" (it mentions {', '.join(mentioned)} but does not say it ordered this)"
        elif op and THIS_BENCH in attributed_courts(e):
            reason = f"“we” here is in {op['author']}'s {op['kind']} opinion, not the judgment of the Court"
        elif mentioned:
            reason = f"the sentence mentions {', '.join(mentioned)} but does not say it issued this event"
        elif orgs:
            reason = f"the sentence names {', '.join(orgs)}, not a court"
        else:
            reason = "the source sentence does not name a court"
        undetermined.append({**summaries[e["event_id"]], "reason": reason})
    result["undetermined"] = undetermined
    result["evidence_chunk_ids"] = [e["source_passage"].get("chunk_id") for e in named + executive]
    courts = sorted({c for e in named for c in summaries[e["event_id"]]["courts"]})
    authority_note = ""
    if executive:
        parts = [f"{summaries[e['event_id']]['authorities'][0]} ({e['event_label'].lower()}, "
                 f"{e['event_date'] or 'date not stated'}, {e['event_id']})" for e in executive]
        authority_note = (" The judgment attributes " + ("this" if len(executive) == 1 else "these")
                          + " to an executive authority, not a court: " + "; ".join(parts) + ".")
    if executive and not named:
        result["status"] = "answered_not_a_court"
        result["explanation"] = (
            "The judgment does not state that a court made this direction." + authority_note
            + " Rule-based attribution from one sentence each - check it against the linked passage."
        )
    elif named:
        from_header = sum(1 for e in named if is_header_judgment(e) and not acting_courts(e, doc))
        header_note = (f" For {from_header} of them (this judgment itself) the court is taken from the report header."
                       if from_header else "")
        result["explanation"] = (
            f"The source sentence names the court acting in {len(named)} event(s): {', '.join(courts)}.{header_note}"
            f"{authority_note} Rule-based attribution from one sentence each - check it against the linked passage."
        )
    else:
        result["status"] = "answered_empty"
        result["explanation"] = (
            "No source sentence of the matching event(s) names the court that issued it, so the court is not "
            "stated in the extracted evidence. Courts merely mentioned nearby are listed below, not attributed."
        )
    return result


def _references(doc: dict[str, Any]) -> list[dict]:
    """Cases this judgment cites (its body), then later cases that cite it (the report's citator
    note) — kept apart: the first are discussed BY this judgment, the second discuss IT."""
    cg = doc.get("case_graph") or {}
    out = []
    for r in (cg.get("references") or {}).get("cited_in_body", []):
        ev = r.get("evidence") or {}
        out.append({"name": r["name"], "citation": r.get("citation"), "direction": "cited_by_this_judgment",
                    "treatment": "referred to", "sentence": ev.get("text"), "chunk_id": ev.get("chunk_id"),
                    "chunk_index": ev.get("chunk_index"), "source": "judgment"})
    nodes = {n["id"]: n for n in cg.get("nodes", [])}
    for e in cg.get("edges", []):
        if e["type"] == "CASE_REFERENCES_CASE" and e["basis"] == "editorial_citator":
            ev = (e.get("evidence") or [{}])[0]
            n = nodes.get(e["source"], {})
            out.append({"name": n.get("label"), "citation": n.get("citation"), "direction": "cites_this_judgment",
                        "treatment": e.get("label"), "sentence": ev.get("text"), "chunk_id": ev.get("chunk_id"),
                        "chunk_index": ev.get("chunk_index"), "source": "citator_note"})
    return out


def answer_cited(question: str, doc: dict[str, Any]) -> dict[str, Any]:
    result = _base(question, "CITED", doc)
    cited = sorted((e for e in doc.get("events", []) if e["narrative_scope"] == "cited_case"), key=_date_key)
    result["excluded_cited_events"] = 0  # they are the answer here, not excluded
    result["events"] = [_with_courts(e, doc) for e in cited]
    refs = _references(doc)
    result["references"] = refs
    cites = [r for r in refs if r["direction"] == "cited_by_this_judgment"]
    later = [r for r in refs if r["direction"] == "cites_this_judgment"]
    result["evidence_chunk_ids"] = [e["source_passage"].get("chunk_id") for e in cited] + [r["chunk_id"] for r in cites]
    parts = []
    if cites:
        parts.append(f"The judgment refers to {len(cites)} case(s) or law-report citation(s), each linked to its sentence.")
    if cited:
        parts.append(f"{len(cited)} event(s) were attributed to cited precedents - facts of other cases discussed in "
                     "this judgment, not events of this case.")
    if not cites and not cited:
        result["status"] = "answered_empty"
        recognised = "case_graph" in doc and doc.get("case_graph") is not None
        parts.append(
            "No earlier case is cited in the judgment text by a case name (\"X v. Y\") or a law-report citation that "
            "the rules recognise." if recognised else
            "The extractor attributed no events to cited precedents in this judgment.")
        parts.append("That does not prove no case is cited: a citation in another form would be missed.")
    if later:
        parts.append(f"Separately, the law report's citator note lists {len(later)} LATER case(s) that refer to this "
                     "judgment — those cases discuss this one; they are not cited by it.")
    result["explanation"] = " ".join(parts)
    return result


def mark_unordered(summaries: list[dict], by_id: dict[str, dict]) -> int:
    """A month/year-only date that overlaps another listed date cannot be ordered against it
    ("first week of August 1983" vs 1 August 1983). The list stays in date-key order, but such
    events get an inference_note naming what they cannot be ordered against. Returns how many."""
    from app.services.temporal.temporal_expressions import interval

    spans = {}
    for s in summaries:
        e = by_id.get(s["event_id"])
        if e and e.get("event_date"):
            iv = interval(e.get("date_precision"), e["event_date"], e.get("event_date_end"))
            if iv:
                spans[s["event_id"]] = iv
    marked = 0
    for s in summaries:
        e = by_id.get(s["event_id"])
        if not e or e.get("date_precision") == "day" or s["event_id"] not in spans:
            continue
        a0, a1 = spans[s["event_id"]]
        clash = [o for o in summaries if o["event_id"] != s["event_id"] and o["event_id"] in spans
                 and spans[o["event_id"]][0] <= a1 and a0 <= spans[o["event_id"]][1]]
        if clash:
            names = "; ".join(f"{o['event_label']} ({o.get('event_date')})" for o in clash[:3])
            more = f" and {len(clash) - 3} more" if len(clash) > 3 else ""
            said = f" (“{e['temporal_expression']}”)" if e.get("temporal_expression") else ""
            what = "an approximate date" if e.get("date_qualifier") == "approximate" else f"the {e.get('date_precision')}"
            note = (f"Only {what} is stated{said}, so its order relative to {names}{more} cannot be determined; "
                    "listed by the earliest possible date.")
            s["inference_note"] = f"{s['inference_note']} {note}" if s.get("inference_note") else note
            marked += 1
    return marked


def answer_proceedings(question: str, doc: dict[str, Any]) -> dict[str, Any]:
    """The chronological sequence restricted to court proceedings (filings, hearings, orders,
    evidence filed in court, decisions); other events of the story are left out and counted."""
    seq = answer_temporal_question(question, doc, TemporalIntent("SEQUENCE", [], question=question))
    keep = lambda s: s["event_type"] in PROCEEDING_TYPES  # noqa: E731
    left_out = [s for s in seq["events"] + seq["undetermined"] if not keep(s)]
    by_id = {e["event_id"]: e for e in doc.get("events", [])}
    seq["events"] = [{**s, **{k: v for k, v in _with_courts(by_id[s["event_id"]], doc).items()
                              if k in ("courts", "courts_mentioned", "narrative_scope", "opinion")}}
                     for s in seq["events"] if keep(s)]
    seq["undetermined"] = [s for s in seq["undetermined"] if keep(s)]
    unordered = mark_unordered(seq["events"], by_id)
    seq["intent"] = {**seq["intent"], "kind": "PROCEEDINGS"}
    seq["evidence_chunk_ids"] = [s["chunk_id"] for s in seq["events"]]
    if not seq["events"] and seq["status"] == "answered":
        seq["status"] = "answered_empty"
    seq["explanation"] = (
        f"{len(seq['events'])} court proceeding(s) in date order (filings, hearings, orders, affidavits filed, "
        f"decisions). {len(left_out)} other event(s) of the facts (custody, letters, reports …) are left out; ask for "
        "the chronological sequence of events to see everything. Undated proceedings are listed separately."
        + (f" {unordered} proceeding(s) have only a month or year, so their order against events in the same "
           "period cannot be determined (marked)." if unordered else "")
    )
    return seq


def answer_change(question: str, doc: dict[str, Any]) -> dict[str, Any]:
    """'What changed between X and Y?' — the events between two named events (chronology engine);
    'between two decisions' — each pair of consecutive dated decisions with what happened between
    them. Reports what the extracted events show, not a comparison of legal reasoning."""
    q = " ".join(question.split())
    m = _BETWEEN.search(q)
    if m and not (_GENERIC_PAIR.match(_clean_anchor(m.group("a"))) or _GENERIC_PAIR.match(_clean_anchor(m.group("b")))):
        intent = TemporalIntent("BETWEEN", [_clean_anchor(m.group("a")), _clean_anchor(m.group("b"))], question=q)
        res = answer_temporal_question(question, doc, intent)
        res["explanation"] = (res.get("explanation") or "") + (
            "\nThis lists the events recorded between the two; it does not compare their legal reasoning.")
        return res
    result = _base(question, "CHANGE", doc)
    own = [e for e in doc.get("events", []) if e["narrative_scope"] == "this_case" and e["event_type"] in ORDER_TYPES]
    dated = sorted((e for e in own if e["event_date"]), key=_date_key)
    undated = [e for e in own if not e["event_date"]]
    if len(dated) < 2:
        result["status"] = "answered_empty"
        result["explanation"] = "Fewer than two decisions or orders have a stated date, so nothing can be placed between them."
        result["undetermined"] = [{**_with_courts(e, doc), "reason": "no stated date"} for e in undated]
        return result
    start = lambda e: (e["event_date"] + "-01-01")[:10]  # noqa: E731
    story = [e for e in doc.get("events", []) if e["narrative_scope"] == "this_case" and e["event_date"]]
    segments = []
    for a, b in zip(dated, dated[1:]):
        between = sorted((e for e in story if start(a) < start(e) < start(b) and e not in (a, b)), key=_date_key)
        same_act = b["event_id"] in (a.get("possible_same_act") or ())
        gap = ({"computable": False, "reason": "these may be the same act stated with two different dates; no interval "
                "is computed between them"} if same_act else _gap(a, b, None, None))
        seg = {"from": _with_courts(a, doc), "to": _with_courts(b, doc),
               "between": [_summary(e) for e in between], "gap": gap}
        if same_act:
            seg["note"] = "possibly the same act stated with two dates (see the date conflict)"
        segments.append(seg)
    result["events"] = [_with_courts(e, doc) for e in dated]
    result["segments"] = segments
    involved = {e["event_id"] for e in dated}
    result["contradictions"] = [c for c in doc.get("contradictions", []) if involved & set(c.get("events", []))]
    if result["contradictions"]:
        result["status"] = "answered_with_conflicts"
    result["undetermined"] = [{**_with_courts(e, doc), "reason": "no stated date, so it cannot be placed between "
                               "two decisions"} for e in undated]
    result["evidence_chunk_ids"] = [e["source_passage"].get("chunk_id") for e in dated]
    result["explanation"] = (
        f"{len(dated)} dated decision(s) or order(s); for each consecutive pair, the dated events recorded between "
        "them. This shows what happened in between according to the extracted events — it does not compare what "
        "the decisions held. Name two events (\"between the acquittal and the release\") for one pair."
    )
    return result


def answer_question(question: str, doc: dict[str, Any]) -> dict[str, Any]:
    """Events-tab question: graph questions first, then chronology."""
    kind = classify_graph_question(question)
    if kind == "COURT":
        return answer_court(question, doc)
    if kind == "CITED":
        return answer_cited(question, doc)
    if kind == "PROCEEDINGS":
        return answer_proceedings(question, doc)
    if kind == "CHANGE":
        return answer_change(question, doc)
    intent = classify_intent(question)
    result = answer_temporal_question(question, doc, intent)
    if intent.kind == "SEQUENCE":
        by_id = {e["event_id"]: e for e in doc.get("events", [])}
        if mark_unordered(result["events"], by_id):
            result["explanation"] += (" Events with only a month or year are marked where their order against "
                                      "another event in the same period cannot be determined.")
    return result
