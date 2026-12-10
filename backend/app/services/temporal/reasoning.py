"""Temporal reasoning over a judgment's event graph (Module B).

1. ``classify_intent`` recognises what a question asks about time:

   SEQUENCE  "What is the chronological sequence of events?"
   BEFORE    "What happened before the filing of the appeal?"
   AFTER     "What happened after the initial complaint?"
   BETWEEN   "Which events occurred between the complaint and the judgment?"
   ORDER     "Was the order passed before or after the petition?"
   GAP       "How long was it between the acquittal and the release?"
   WHEN      "When was the affidavit filed?"

2. ``resolve_anchor`` maps a phrase ("the initial complaint") to an
   extracted event: event-type keywords + word overlap with the event's own
   source sentence; "first/initial" and "final/last" pick the earliest /
   latest candidate.

3. ``answer_temporal_question`` reasons over a happens-before graph built
   from (a) every determinable date comparison and (b) the judgment's own
   ordering cues, with SIMULTANEOUS cue pairs merged. Order is derived by
   graph reachability (transitivity), not by an LLM.

Rules of honesty:
* Imprecise dates (month/year) never give an exact day count — only bounds.
* A relation that the dates cannot settle is reported as undetermined.
* Contradictions involving the events used are returned, never resolved.
* Events narrated from cited precedents are excluded (and counted).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import networkx as nx
from dateutil.relativedelta import relativedelta

from app.services.temporal.relations import date_relation, event_interval, order_graph
from app.services.temporal.temporal_expressions import find_temporal_expressions

INTENTS = ("SEQUENCE", "BEFORE", "AFTER", "BETWEEN", "ORDER", "GAP", "WHEN")

_Q_END = r"(?:\?|$|,|\s+in\s+(?:this|the)\s+(?:case|judgment|matter))"
_GAP = re.compile(
    r"\b(?:how\s+long|time\s+gap|gap\s+between|how\s+many\s+(?:days|weeks|months|years)|time\s+(?:elapsed|taken|between)"
    r"|duration|delay\s+between|interval\s+between|how\s+much\s+time)\b", re.I,
)
_ORDER_BOA = re.compile(r"^(?:was|were|did|is|had)\s+(?P<a>.+?)\s+(?:passed|filed|issued|made|delivered|held|registered|lodged|done|happen(?:ed)?|occur(?:red)?|take\s+place|come)?\s*(?:before\s+or\s+after|after\s+or\s+before)\s+(?P<b>.+?)" + _Q_END, re.I)
_ORDER_FIRST = re.compile(r"which\s+(?:came|happened|occurred|was)\s+(?:first|earlier)[,:]?\s*(?P<a>.+?)\s+or\s+(?P<b>.+?)" + _Q_END, re.I)
_ORDER_YN = re.compile(
    r"^(?:was|were|did|is|had)\s+(?P<a>.+?)\s+(?P<rel>before|after|prior\s+to|earlier\s+than|later\s+than)\s+(?P<b>.+?)" + _Q_END, re.I
)
_BETWEEN = re.compile(r"\bbetween\s+(?P<a>.+?)\s+and\s+(?P<b>.+?)" + _Q_END, re.I)
_FROM_TO = re.compile(r"\bfrom\s+(?P<a>.+?)\s+(?:to|until|till)\s+(?P<b>.+?)" + _Q_END, re.I)
_AFTER_DID = re.compile(r"\bafter\s+(?P<a>.+?)\s+(?:did|was|were)\s+(?P<b>.+?)" + _Q_END, re.I)
_SEQUENCE = re.compile(
    r"chronolog|sequence\s+of\s+(?:the\s+)?events|order\s+of\s+(?:the\s+)?events|\btimeline\b|in\s+what\s+order"
    r"|series\s+of\s+events|procedural\s+history|history\s+of\s+(?:the\s+)?(?:case|litigation|proceedings)"
    r"|sequence\s+in\s+which|list\s+(?:all\s+)?(?:the\s+)?(?:key\s+)?events|key\s+dates", re.I,
)
_BEFORE = re.compile(r"\b(?:before|prior\s+to|preceding|leading\s+up\s+to|earlier\s+than)\s+(?P<a>.+?)" + _Q_END, re.I)
_AFTER = re.compile(r"\b(?:after|following|subsequent\s+to|since|later\s+than)\s+(?P<a>.+?)" + _Q_END, re.I)
_WHAT_HAPPENED = re.compile(
    r"\b(?:what|which|list|describe|name|identify)\b.*\b(?:happen\w*|occur\w*|events?|steps?|took\s+place|take\s+place"
    r"|done|actions?|developments?|proceedings?)\b", re.I,
)
_WHEN = re.compile(
    r"^\s*(?:when|on\s+what\s+date|on\s+which\s+date|in\s+(?:what|which)\s+year|what\s+(?:was|is)\s+the\s+date\s+(?:of|on\s+which))"
    r"\s+(?:was|were|did|is|had)?\s*(?P<a>.+?)" + _Q_END, re.I,
)

# Word-initial matches only ("petition" must not fire on "petitioner").
_TYPE_WORDS: list[tuple[str, str]] = [
    (r"\bappeal|\bspecial\s+leave|\bslp\b|\bleave\s+granted", "APPEAL_FILED"),
    (r"\bcomplaint|\bfir\b|\bfirst\s+information", "COMPLAINT_REGISTERED"),
    (r"\bpetition(?!er)|\bwrit\b|\bhabeas\b|\bapplication|\bapproach", "PETITION_FILED"),
    (r"\bjudge?ment|\bdecision|\bverdict|\bdecided|\bpronounce", "JUDGMENT_DELIVERED"),
    (r"\bdismiss|\ballowed|\bdisposed|\breject|\bquash|\bupheld|\bset\s+aside|\bdecided|\bdecision", "DECISION"),
    (r"\border\b|\borders\b|\bdirect", "ORDER_PASSED"),
    (r"\bhearing|\bheard\b|\blisted\b|\badjourn|\bcame\s+up", "HEARING"),
    (r"\bnotice", "NOTICE_ISSUED"),
    (r"\baffidavit|\bcounter\b|\bevidence|\bcharge[\s-]?sheet|\breport\s+(?:was\s+)?submitted|\bsubmitted\s+(?:a|the|its)\s+report",
     "EVIDENCE_SUBMITTED"),
    (r"\breport(?:ed)?\b", "REPORT"),
    (r"\breceived\b|\bproduced\s+before", "RECEIPT"),
    (r"\barrest|\bcustody|\bdetain|\bdetention", "ARREST"),
    (r"\breleas|\bbail\b", "RELEASE"),
    (r"\bacquit", "ACQUITTAL"),
    (r"\bconvict|\bsentenc", "CONVICTION"),
    (r"\bdeath|\bdied\b|\bkilled\b", "DEATH"),
    (r"\bletter|\bwrote\b|\bcommunicat|\bsent\s+to", "COMMUNICATION"),
    (r"\bpublish|\bnews", "PUBLICATION"),
    (r"\bdeadline|\bcompl(?:y|iance)", "DEADLINE"),
]
_STOP = {
    "the", "a", "an", "of", "in", "on", "by", "to", "and", "or", "was", "were", "is", "did", "had", "has", "been",
    "this", "that", "case", "court", "judgment", "first", "initial", "original", "final", "last", "latest", "earliest",
    "what", "which", "when", "happened", "events", "event", "filing", "filed", "passing", "passed", "issue",
    "issued", "date", "time", "between", "before", "after", "with", "for", "from", "its", "it", "be",
}
_EARLIEST = re.compile(r"\b(?:first|initial|original|earliest|initially)\b", re.I)
_LATEST = re.compile(r"\b(?:final|last|latest|ultimate|finally)\b", re.I)


@dataclass
class TemporalIntent:
    kind: str | None
    anchors: list[str] = field(default_factory=list)
    asserted_relation: str | None = None  # ORDER yes/no questions: "BEFORE"/"AFTER"
    question: str = ""

    @property
    def is_temporal(self) -> bool:
        return self.kind is not None

    def to_dict(self) -> dict:
        return {"kind": self.kind, "anchors": self.anchors, "asserted_relation": self.asserted_relation}


def _clean_anchor(text: str) -> str:
    text = re.sub(r"^(?:the|a|an)\s+", "", text.strip(" ?.,'\""), flags=re.I)
    return re.sub(r"\s+(?:happen(?:ed)?|occur(?:red)?|take\s+place|took\s+place)$", "", text, flags=re.I).strip()


def classify_intent(question: str) -> TemporalIntent:
    q = " ".join((question or "").split())
    if not q:
        return TemporalIntent(None, question=q)
    if _GAP.search(q):
        for pat in (_BETWEEN, _FROM_TO, _AFTER_DID):
            m = pat.search(q)
            if m:
                return TemporalIntent("GAP", [_clean_anchor(m.group("a")), _clean_anchor(m.group("b"))], question=q)
        return TemporalIntent("GAP", [], question=q)
    for pat in (_ORDER_BOA, _ORDER_FIRST):
        m = pat.search(q)
        if m:
            return TemporalIntent("ORDER", [_clean_anchor(m.group("a")), _clean_anchor(m.group("b"))], question=q)
    m = _ORDER_YN.search(q)
    if m:
        rel = "AFTER" if re.match(r"after|later", m.group("rel"), re.I) else "BEFORE"
        return TemporalIntent("ORDER", [_clean_anchor(m.group("a")), _clean_anchor(m.group("b"))], rel, question=q)
    m = _BETWEEN.search(q)
    if m and _WHAT_HAPPENED.search(q):
        return TemporalIntent("BETWEEN", [_clean_anchor(m.group("a")), _clean_anchor(m.group("b"))], question=q)
    if _SEQUENCE.search(q):
        return TemporalIntent("SEQUENCE", [], question=q)
    if _WHAT_HAPPENED.search(q):
        m = _BEFORE.search(q)
        if m:
            return TemporalIntent("BEFORE", [_clean_anchor(m.group("a"))], question=q)
        m = _AFTER.search(q)
        if m:
            return TemporalIntent("AFTER", [_clean_anchor(m.group("a"))], question=q)
    m = _WHEN.search(q)
    if m:
        return TemporalIntent("WHEN", [_clean_anchor(m.group("a"))], question=q)
    return TemporalIntent(None, question=q)


def _content_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOP}


def anchor_types(phrase: str) -> set[str]:
    return {t for pat, t in _TYPE_WORDS if re.search(pat, phrase, re.I)}


def resolve_anchor(phrase: str, events: list[dict]) -> tuple[dict | None, float, list[dict]]:
    """Best-matching event for an anchor phrase, its score (0-1), and the
    scored candidates. Only events of this case are considered."""
    pool = [e for e in events if e["narrative_scope"] == "this_case"]
    if not phrase or not pool:
        return None, 0.0, []
    types = anchor_types(phrase)
    toks = _content_tokens(phrase)
    phrase_spans = [
        (t.value_start, t.value_end) for t in find_temporal_expressions(phrase, include_relative=False) if t.value_start
    ]
    scored = []
    for e in pool:
        type_score = 1.0 if e["event_type"] in types else 0.0
        desc = _content_tokens(e["event_description"] + " " + (e.get("trigger") or ""))
        lex = len(toks & desc) / len(toks) if toks else 0.0
        score = 0.55 * type_score + 0.45 * lex
        iv = event_interval(e)
        if phrase_spans:
            # "the order of 14.8.1987" / "decided in 2014": the date named in
            # the question must be compatible with the event's own date.
            if iv and any(lo <= iv[0] and iv[1] <= hi or iv[0] <= lo and hi <= iv[1] for lo, hi in phrase_spans):
                score += 0.5
            elif iv:
                score -= 0.5
            else:
                # An undated event cannot be shown to be the one dated in the question.
                score -= 0.3
        scored.append((score, e))
    # Rank on the uncapped score (capping first made "the order of 30.8.68" tie with an
    # undated order and resolve by document position); report capped scores.
    scored.sort(key=lambda s: (-s[0], s[1]["doc_position"]))

    def cand_list() -> list[dict]:
        return [{"event_id": e["event_id"], "score": round(min(s, 1.0), 3)} for s, e in scored[:3]]

    best_score = scored[0][0]
    if best_score < 0.4:
        return None, round(min(best_score, 1.0), 3), cand_list()
    tied = [e for s, e in scored if abs(s - best_score) < 1e-9]
    if len(tied) > 1:
        # "hearing of the appeal": the head noun (before "of") names the event; the rest qualifies it.
        head = re.split(r"\s+(?:of|in|on|for|against|by|from)\s+", phrase.strip(), maxsplit=1, flags=re.I)[0]
        head_types = anchor_types(head)
        by_head = [e for e in tied if e["event_type"] in head_types]
        if head_types and len(by_head) == 1:
            tied = by_head
            scored.sort(key=lambda s: (s[1] is not by_head[0], -s[0], s[1]["doc_position"]))
    if (len(tied) > 1 and not _EARLIEST.search(phrase) and not _LATEST.search(phrase)
            and len({(e.get("event_date"), e.get("event_type")) for e in tied}) > 1):
        # Two different events match equally well: say so instead of picking one by position.
        cands = [{"event_id": e["event_id"], "score": round(min(best_score, 1.0), 3), "tied": True,
                  "event_label": e["event_label"], "event_date": e["event_date"]} for e in tied]
        return None, round(min(best_score, 1.0), 3), cands
    scored = [(min(s, 1.0), e) for s, e in scored]
    best_score = scored[0][0]
    close = [e for s, e in scored if s >= best_score - 0.15 and s >= 0.4]

    def chrono_key(e: dict) -> tuple:
        iv = event_interval(e)
        return (iv[0] if iv else date.max, e["doc_position"])

    if _EARLIEST.search(phrase):
        chosen = min(close, key=chrono_key)
    elif _LATEST.search(phrase):
        chosen = max(close, key=lambda e: (event_interval(e)[1] if event_interval(e) else date.min, e["doc_position"]))
    else:
        chosen = scored[0][1]
    score = next(s for s, e in scored if e is chosen)
    return chosen, round(score, 3), [{"event_id": e["event_id"], "score": round(s, 3)} for s, e in scored[:3]]


class _Order:
    """Happens-before reasoning with SIMULTANEOUS groups merged."""

    def __init__(self, events: list[dict], relations: list[dict]) -> None:
        self.events = {e["event_id"]: e for e in events}
        g = order_graph(events, relations)
        self.group: dict[str, str] = {e: e for e in self.events}
        for r in relations:
            if r["relation"] == "SIMULTANEOUS" and r["basis"] == "textual_cue":
                a, b = self._find(r["source"]), self._find(r["target"])
                if a != b:
                    self.group[a] = b
        reps = {e: self._find(e) for e in self.events}
        self.g = nx.DiGraph()
        self.g.add_nodes_from(set(reps.values()))
        for u, v in g.edges():
            ru, rv = reps[u], reps[v]
            if ru != rv:
                self.g.add_edge(ru, rv)
        self.reps = reps
        self.members: dict[str, list[str]] = {}
        for e, r in reps.items():
            self.members.setdefault(r, []).append(e)
        self.acyclic = nx.is_directed_acyclic_graph(self.g)

    def _find(self, x: str) -> str:
        while self.group[x] != x:
            self.group[x] = self.group[self.group[x]]
            x = self.group[x]
        return x

    def _expand(self, reps: set[str]) -> set[str]:
        return {m for r in reps for m in self.members.get(r, [])}

    def before(self, eid: str) -> set[str]:
        return self._expand(nx.ancestors(self.g, self.reps[eid]))

    def after(self, eid: str) -> set[str]:
        return self._expand(nx.descendants(self.g, self.reps[eid]))

    def same_time(self, eid: str) -> set[str]:
        return set(self.members[self.reps[eid]]) - {eid}

    def effective_date(self, eid: str) -> tuple[dict | None, str | None]:
        """The event's own date, or one inferred from a SIMULTANEOUS cue."""
        e = self.events[eid]
        if e["event_date"]:
            return e, None
        for other in self.same_time(eid):
            o = self.events[other]
            if o["event_date"]:
                return o, f"date inferred: stated as simultaneous with {other} (\"{(e.get('cue') or {}).get('text', '')}\")"
        return None, None

    def relation(self, a: str, b: str) -> tuple[str | None, str]:
        if a == b:
            return "SIMULTANEOUS", "same event"
        if b in (self.events[a].get("possible_same_act") or ()) or a in (self.events[b].get("possible_same_act") or ()):
            return None, ("these may be the same act stated with two different dates (see the date conflict); "
                          "the judgment does not reconcile them, so no order between them is asserted")
        if b in self.same_time(a):
            return "SIMULTANEOUS", "the judgment states they happened at the same time"
        if b in self.after(a):
            return "BEFORE", "derived from the stated dates and ordering cues (transitive)"
        if b in self.before(a):
            return "AFTER", "derived from the stated dates and ordering cues (transitive)"
        ea, ra = self.effective_date(a)
        eb, rb = self.effective_date(b)
        if ea and eb:
            rel, reason = date_relation(ea, eb)
            return rel, reason
        return None, "at least one of the events has no stated date and no ordering cue linking it to the other"


def _summary(e: dict, inferred: tuple[dict | None, str | None] | None = None) -> dict:
    out = {
        "event_id": e["event_id"], "event_label": e["event_label"], "event_type": e["event_type"],
        "event_date": e["event_date"], "date_precision": e["date_precision"],
        "temporal_expression": e.get("temporal_expression"),
        "event_description": e["event_description"], "confidence": e["confidence"],
        "chunk_id": e["source_passage"].get("chunk_id"), "chunk_index": e["source_passage"].get("chunk_index"),
        "sentence": e["source_passage"].get("sentence"),
    }
    if (e.get("attribution") or {}).get("label"):
        out["attribution"] = e["attribution"]["label"]  # not the Court's own narrative
    if inferred and inferred[1]:
        out["inferred_date"] = inferred[0]["event_date"] if inferred[0] else None
        out["inferred_precision"] = inferred[0]["date_precision"] if inferred[0] else None
        out["inference_note"] = inferred[1]
    return out


def _gap(a: dict, b: dict, note_a: str | None, note_b: str | None) -> dict:
    ia, ib = event_interval(a), event_interval(b)
    if ia is None or ib is None:
        return {"computable": False, "reason": "one of the events has no stated date"}
    exact = a["date_precision"] == "day" and b["date_precision"] == "day"
    if exact:
        start, end = ia[0], ib[0]
        days = (end - start).days
        rd = relativedelta(max(start, end), min(start, end))
        return {
            "computable": True, "exact": True, "days": days,
            "breakdown": {"years": rd.years, "months": rd.months, "days": rd.days},
            "from": start.isoformat(), "to": end.isoformat(),
            "notes": [n for n in (note_a, note_b) if n],
        }
    lo = (ib[0] - ia[1]).days
    hi = (ib[1] - ia[0]).days
    return {
        "computable": True, "exact": False, "min_days": lo, "max_days": hi,
        "reason": (
            f"not exact: {a['event_id']} is dated to the {a['date_precision']} ({a['event_date']}) and "
            f"{b['event_id']} to the {b['date_precision']} ({b['event_date']}); only bounds can be given"
        ),
        "notes": [n for n in (note_a, note_b) if n],
    }


def _chrono_key(order: _Order, e: dict) -> tuple:
    src, _ = order.effective_date(e["event_id"])
    iv = event_interval(src) if src else None
    return (0 if iv else 1, iv[0] if iv else date.max, e["doc_position"])


def answer_temporal_question(question: str, graph_doc: dict[str, Any], intent: TemporalIntent | None = None) -> dict[str, Any]:
    """Structured, evidence-linked answer to a temporal question (no LLM)."""
    intent = intent or classify_intent(question)
    events_all = graph_doc.get("events", [])
    relations = graph_doc.get("relations", [])
    events = [e for e in events_all if e["narrative_scope"] == "this_case"]
    result: dict[str, Any] = {
        "intent": intent.to_dict(), "question": question, "status": "answered",
        "case_id": graph_doc.get("case_id"), "case_name": graph_doc.get("case_name"),
        "anchors": [], "events": [], "undetermined": [], "relation": None, "gap": None,
        "excluded_cited_events": sum(1 for e in events_all if e["narrative_scope"] == "cited_case"),
        "contradictions": [], "explanation": "", "evidence_chunk_ids": [],
    }
    if not intent.is_temporal:
        result["status"] = "not_temporal"
        return result
    if not events:
        result["status"] = "no_events"
        result["explanation"] = "No events could be extracted from this judgment."
        return result

    order = _Order(events, [r for r in relations if r["source"] in {e["event_id"] for e in events}
                            and r["target"] in {e["event_id"] for e in events}])
    by_id = order.events

    anchors: list[dict] = []
    for phrase in intent.anchors:
        ev, score, cands = resolve_anchor(phrase, events)
        anchors.append({
            "phrase": phrase, "event_id": ev["event_id"] if ev else None, "score": score,
            "event_label": ev["event_label"] if ev else None, "event_date": ev["event_date"] if ev else None,
            "candidates": cands,
        })
    result["anchors"] = anchors
    missing = [a["phrase"] for a in anchors if a["event_id"] is None]
    needs = {"BEFORE": 1, "AFTER": 1, "WHEN": 1, "BETWEEN": 2, "ORDER": 2, "GAP": 2}.get(intent.kind, 0)
    ambiguous = [a for a in anchors if a["event_id"] is None and any(c.get("tied") for c in a["candidates"])]
    if ambiguous:
        # Never compute an order or an interval from a guessed event.
        result["status"] = "anchor_ambiguous"
        result["explanation"] = " ".join(
            f"\"{a['phrase']}\" matches more than one event equally well: "
            + "; ".join(f"{c['event_id']} {c['event_label']} ({c['event_date'] or 'date not stated'})"
                        for c in a["candidates"])
            + ". Name the event more precisely (for example with its date)." for a in ambiguous)
        return result
    if missing or len(anchors) < needs:
        result["status"] = "anchor_not_found"
        result["explanation"] = (
            "The extracted events of this judgment contain no event matching: "
            + ", ".join(f"\"{m}\"" for m in missing or ["(the events named in the question)"]) + "."
        )
        return result

    used: list[str] = []
    kind = intent.kind
    if kind == "SEQUENCE":
        ordered = sorted(events, key=lambda e: _chrono_key(order, e))
        placed = [e for e in ordered if _chrono_key(order, e)[0] == 0]
        unplaced = [e for e in ordered if _chrono_key(order, e)[0] == 1]
        result["events"] = [_summary(e, order.effective_date(e["event_id"])) for e in placed]
        result["undetermined"] = [
            {**_summary(e), "reason": "no stated date and no ordering cue; shown in document order"} for e in unplaced
        ]
        used = [e["event_id"] for e in placed]
        if not order.acyclic:
            result["status"] = "contradiction"
    elif kind in ("BEFORE", "AFTER"):
        anchor = anchors[0]["event_id"]
        ids = order.before(anchor) if kind == "BEFORE" else order.after(anchor)
        chosen = sorted((by_id[i] for i in ids), key=lambda e: _chrono_key(order, e))
        result["events"] = [_summary(e, order.effective_date(e["event_id"])) for e in chosen]
        result["undetermined"] = [
            {**_summary(e), "reason": order.relation(e["event_id"], anchor)[1]}
            for e in events
            if e["event_id"] != anchor and e["event_id"] not in ids
            and e["event_id"] not in order.same_time(anchor)
            and order.relation(e["event_id"], anchor)[0] is None and e["event_date"]
        ]
        used = [anchor] + [e["event_id"] for e in chosen]
        if not chosen:
            result["status"] = "answered_empty"
    elif kind == "BETWEEN":
        a, b = anchors[0]["event_id"], anchors[1]["event_id"]
        rel, _ = order.relation(a, b)
        if rel == "AFTER":
            a, b = b, a
            result["note"] = "the second event precedes the first; the range was taken in chronological order"
        ids = order.after(a) & order.before(b)
        chosen = sorted((by_id[i] for i in ids), key=lambda e: _chrono_key(order, e))
        result["events"] = [_summary(e, order.effective_date(e["event_id"])) for e in chosen]
        used = [a, b] + [e["event_id"] for e in chosen]
        if rel is None:
            result["status"] = "undetermined"
    elif kind == "ORDER":
        a, b = anchors[0]["event_id"], anchors[1]["event_id"]
        rel, reason = order.relation(a, b)
        result["relation"] = {"source": a, "target": b, "relation": rel, "reason": reason}
        if intent.asserted_relation and rel in ("BEFORE", "AFTER"):
            result["relation"]["answer"] = "yes" if rel == intent.asserted_relation else "no"
        result["events"] = [_summary(by_id[a], order.effective_date(a)), _summary(by_id[b], order.effective_date(b))]
        used = [a, b]
        if rel is None:
            result["status"] = "undetermined"
    elif kind == "GAP":
        a, b = anchors[0]["event_id"], anchors[1]["event_id"]
        ea, na = order.effective_date(a)
        eb, nb = order.effective_date(b)
        result["events"] = [_summary(by_id[a], (ea, na)), _summary(by_id[b], (eb, nb))]
        used = [a, b]
        if ea is None or eb is None:
            result["status"] = "insufficient_dates"
            result["gap"] = {"computable": False, "reason": "the judgment states no date for at least one of the two events"}
        elif b in (by_id[a].get("possible_same_act") or ()) or a in (by_id[b].get("possible_same_act") or ()):
            result["status"] = "undetermined"
            result["gap"] = {"computable": False, "reason": "these may be the same act stated with two different "
                             "dates; the judgment does not reconcile them, so no interval is computed"}
        else:
            result["gap"] = _gap(ea, eb, na, nb)
            # An endpoint whose date conflicts with another statement of the same act: keep the
            # interval (it is computed from the dates shown) but say which date it rests on.
            for eid in (a, b):
                for other in by_id[eid].get("possible_same_act") or ():
                    o = by_id.get(other)
                    if o and result["gap"].get("computable"):
                        result["gap"].setdefault("notes", []).append(
                            f"{eid} is dated {by_id[eid]['event_date']}, but the judgment may state the same act as "
                            f"{other} on {o['event_date']}; this interval uses {by_id[eid]['event_date']} only")
    elif kind == "WHEN":
        a = anchors[0]["event_id"]
        src, note = order.effective_date(a)
        result["events"] = [_summary(by_id[a], (src, note))]
        used = [a]
        if src is None:
            result["status"] = "insufficient_dates"

    involved = set(used)
    result["contradictions"] = [c for c in graph_doc.get("contradictions", []) if involved & set(c.get("events", []))]
    if result["contradictions"] and result["status"] == "answered":
        result["status"] = "answered_with_conflicts"
    seen: list[str] = []
    for eid in used:
        cid = by_id[eid]["source_passage"].get("chunk_id")
        if cid and cid not in seen:
            seen.append(cid)
    result["evidence_chunk_ids"] = seen
    result["explanation"] = explain(result)
    return result


def _fmt_date(s: dict) -> str:
    if s.get("event_date"):
        p = s.get("date_precision")
        return s["event_date"] + ("" if p == "day" else f" ({p} precision)")
    if s.get("inferred_date"):
        return f"{s['inferred_date']} (inferred)"
    return "date not stated"


def explain(result: dict[str, Any], ref: dict[str, int] | None = None) -> str:
    """Deterministic natural-language rendering. ``ref`` maps chunk ids to
    citation numbers so lines can carry [n] markers."""

    def cite(s: dict) -> str:
        n = (ref or {}).get(s.get("chunk_id") or "")
        return f" [{n}]" if n else ""

    def line(s: dict) -> str:
        return f"- {_fmt_date(s)} — {s['event_label']}: \"{s['event_description'][:180]}\"{cite(s)}"

    kind = result["intent"]["kind"]
    status = result["status"]
    if status in ("not_temporal", "no_events", "anchor_not_found"):
        return result.get("explanation") or ""
    anchors = {a["event_id"]: a for a in result["anchors"]}
    parts: list[str] = []
    if kind == "SEQUENCE":
        parts.append(f"Chronological sequence of {len(result['events'])} dated events:")
        parts += [line(s) for s in result["events"]]
        if result["undetermined"]:
            parts.append(f"{len(result['undetermined'])} further event(s) have no stated date and cannot be placed.")
    elif kind in ("BEFORE", "AFTER", "BETWEEN"):
        names = " and ".join(f"{a['event_label']} ({a['event_date'] or 'undated'})" for a in result["anchors"])
        word = {"BEFORE": "before", "AFTER": "after", "BETWEEN": "between"}[kind]
        if result["events"]:
            parts.append(f"Events {word} {names}:")
            parts += [line(s) for s in result["events"]]
        else:
            parts.append(f"No extracted event can be placed {word} {names}.")
        if result["undetermined"]:
            parts.append(
                f"{len(result['undetermined'])} dated event(s) could not be ordered relative to it "
                "(their dates overlap at the stated precision)."
            )
    elif kind == "ORDER":
        r = result["relation"] or {}
        a, b = result["events"][0], result["events"][1]
        if r.get("relation"):
            parts.append(
                f"{a['event_label']} ({_fmt_date(a)}){cite(a)} is {r['relation']} {b['event_label']} ({_fmt_date(b)}){cite(b)}"
                + (f" — answer: {r['answer']}." if r.get("answer") else ".")
            )
        else:
            parts.append(f"The order of {a['event_label']}{cite(a)} and {b['event_label']}{cite(b)} cannot be determined: {r.get('reason')}.")
    elif kind == "GAP":
        a, b = result["events"][0], result["events"][1]
        g = result.get("gap") or {}
        if not g.get("computable"):
            parts.append(f"The time between {a['event_label']}{cite(a)} and {b['event_label']}{cite(b)} cannot be computed: {g.get('reason')}.")
        elif g.get("exact"):
            bd = g["breakdown"]
            parts.append(
                f"From {a['event_label']} ({g['from']}){cite(a)} to {b['event_label']} ({g['to']}){cite(b)}: "
                f"{abs(g['days'])} days ({bd['years']} years, {bd['months']} months, {bd['days']} days)"
                + (" — the second event is earlier." if g["days"] < 0 else ".")
            )
        else:
            parts.append(
                f"Between {a['event_label']} ({_fmt_date(a)}){cite(a)} and {b['event_label']} ({_fmt_date(b)}){cite(b)}: "
                f"between {g['min_days']} and {g['max_days']} days ({g['reason']})."
            )
        for n in g.get("notes") or []:
            parts.append(f"Note: {n}.")
    elif kind == "WHEN":
        s = result["events"][0]
        if s.get("event_date"):
            parts.append(f"{s['event_label']}: {_fmt_date(s)} (stated as \"{s.get('temporal_expression')}\"){cite(s)}.")
        elif s.get("inferred_date"):
            parts.append(f"{s['event_label']}: {s['inferred_date']} — {s.get('inference_note')}{cite(s)}.")
        else:
            parts.append(f"The judgment does not state when {s['event_label'].lower()} happened{cite(s)}.")
    for c in result.get("contradictions") or []:
        parts.append(f"Conflict in the source ({c['type']}): {c['detail']}")
    if result.get("excluded_cited_events"):
        parts.append(f"({result['excluded_cited_events']} event(s) narrated from cited precedents were excluded.)")
    del anchors
    return "\n".join(parts)
