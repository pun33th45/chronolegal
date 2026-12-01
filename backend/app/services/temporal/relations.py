"""Temporal relations between extracted events (Module A/B).

Relations (``a REL b`` reads "a is REL b"):

    BEFORE        a ends before b starts
    AFTER         a starts after b ends
    SIMULTANEOUS  same day (both day-precise) or identical spans
    INCLUDES      a is a span (from X to Y) that contains b
    DURING        inverse of INCLUDES (b contains a)
    OVERLAP       spans that partly overlap

Two sources of evidence, never mixed silently:

* ``date_comparison`` — interval logic on the normalised dates, honouring
  precision. "1983" vs "16 April 1983" has NO order (the year contains the
  day), so no relation is asserted; the pair is reported as undetermined.
* ``textual_cue`` — the judgment itself orders the events ("Thereafter
  ...", "On that date ...", "In response to the notice ...").

When the two disagree, or a chain of relations forms a cycle, the conflict
is reported (``detect_contradictions``) — never resolved by picking one.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import networkx as nx

from app.services.temporal.temporal_expressions import interval

RELATION_TYPES = ("BEFORE", "AFTER", "SIMULTANEOUS", "INCLUDES", "DURING", "OVERLAP")
INVERSE = {
    "BEFORE": "AFTER", "AFTER": "BEFORE", "SIMULTANEOUS": "SIMULTANEOUS",
    "INCLUDES": "DURING", "DURING": "INCLUDES", "OVERLAP": "OVERLAP",
}
_ONCE_PER_MATTER = {"ACQUITTAL", "CONVICTION", "DEATH", "APPEAL_FILED", "COMPLAINT_REGISTERED"}
_PROCEDURAL = {
    "PETITION_FILED", "APPEAL_FILED", "COMPLAINT_REGISTERED", "NOTICE_ISSUED", "EVIDENCE_SUBMITTED",
    "HEARING", "ARREST", "ACQUITTAL", "CONVICTION", "COMMUNICATION",
}


def event_interval(event: dict) -> tuple[date, date] | None:
    return interval(event.get("date_precision"), event.get("event_date"), event.get("event_date_end"))


def _durative(event: dict) -> bool:
    return event.get("date_precision") == "range"


def date_relation(a: dict, b: dict) -> tuple[str | None, str]:
    """Relation of a to b from their dates alone, and the reason."""
    ia, ib = event_interval(a), event_interval(b)
    if ia is None or ib is None:
        missing = [e["event_id"] for e, i in ((a, ia), (b, ib)) if i is None]
        return None, f"no usable date for {', '.join(missing)}"
    if ia[1] < ib[0]:
        return "BEFORE", f"{a['event_date']} ends before {b['event_date']} starts"
    if ia[0] > ib[1]:
        return "AFTER", f"{a['event_date']} starts after {b['event_date']} ends"
    da, db = _durative(a), _durative(b)
    if ia == ib and (da == db) and (da or a["date_precision"] == "day"):
        return "SIMULTANEOUS", f"same date {a['event_date']}"
    if da and ia[0] <= ib[0] and ib[1] <= ia[1] and (db or b["date_precision"] == "day" or ib != ia):
        return "INCLUDES", f"{b['event_date']} falls within {a['event_date']}"
    if db and ib[0] <= ia[0] and ia[1] <= ib[1]:
        return "DURING", f"{a['event_date']} falls within {b['event_date']}"
    if da and db:
        return "OVERLAP", f"{a['event_date']} and {b['event_date']} partly overlap"
    return None, (
        f"dates overlap at the stated precision ({a['event_date']} [{a['date_precision']}] vs "
        f"{b['event_date']} [{b['date_precision']}]); order cannot be determined"
    )


def compatible(textual: str, by_date: str | None) -> bool:
    """Is a cue relation consistent with the date relation?"""
    if by_date is None or textual == by_date:
        return True
    if textual == "SIMULTANEOUS":
        return by_date in ("INCLUDES", "DURING", "OVERLAP")
    if textual == "OVERLAP":
        return by_date in ("SIMULTANEOUS", "INCLUDES", "DURING")
    if textual in ("AFTER", "BEFORE") and by_date == "SIMULTANEOUS":
        return True  # same day, later in the day: not a contradiction
    return False


def _cue_relations(events: list[dict]) -> list[dict]:
    by_id = {e["event_id"]: e for e in events}
    out = []
    for e in events:
        cue = e.get("cue") or {}
        ante = cue.get("antecedent")
        if not ante or ante not in by_id or not cue.get("relation"):
            continue
        strong = any(w in cue["text"].lower() for w in ("that date", "that day", "same", "pursuan", "response", "compliance"))
        out.append({
            "source": e["event_id"], "target": ante, "relation": cue["relation"],
            "basis": "textual_cue", "cue": cue["text"],
            "evidence": e["source_passage"]["sentence"][:400],
            "evidence_chunk_id": e["source_passage"].get("chunk_id"),
            "confidence": round(min(e["confidence"], by_id[ante]["confidence"]) * (0.95 if strong else 0.8), 2),
        })
    return out


def _date_relations(events: list[dict]) -> list[dict]:
    """A readable subset of the date-derived relations: BEFORE between
    chronologically adjacent events (transitive reduction), SIMULTANEOUS
    for same-day events, INCLUDES / OVERLAP for spans. Everything else
    follows by transitivity and is computed on demand by reasoning."""
    out: list[dict] = []
    for scope in ("this_case", "cited_case"):
        dated = [e for e in events if e["narrative_scope"] == scope and event_interval(e)]
        dated.sort(key=lambda e: (event_interval(e)[0], e["doc_position"]))
        rel: dict[tuple[str, str], str | None] = {}
        for a in dated:
            for b in dated:
                if a is not b:
                    rel[(a["event_id"], b["event_id"])] = date_relation(a, b)[0]
        for a in dated:
            after = [b for b in dated if rel.get((a["event_id"], b["event_id"])) == "BEFORE"]
            for b in after:
                if any(rel.get((k["event_id"], b["event_id"])) == "BEFORE" for k in after if k is not b):
                    continue  # implied through an intermediate event
                out.append(_date_edge(a, b, "BEFORE"))
            for b in dated:
                r = rel.get((a["event_id"], b["event_id"]))
                if r == "SIMULTANEOUS" and a["event_id"] < b["event_id"]:
                    out.append(_date_edge(a, b, "SIMULTANEOUS"))
                elif r == "INCLUDES":
                    out.append(_date_edge(a, b, "INCLUDES"))
                elif r == "OVERLAP" and a["event_id"] < b["event_id"]:
                    out.append(_date_edge(a, b, "OVERLAP"))
    return out


def _date_edge(a: dict, b: dict, relation: str) -> dict:
    return {
        "source": a["event_id"], "target": b["event_id"], "relation": relation,
        "basis": "date_comparison", "cue": None,
        "evidence": f"{a['event_date']} ({a['date_precision']}) vs {b['event_date']} ({b['date_precision']})",
        "evidence_chunk_id": None,
        "confidence": round(min(a["confidence"], b["confidence"]), 2),
    }


def build_relations(events: list[dict]) -> list[dict]:
    return _date_relations(events) + _cue_relations(events)


def order_graph(events: list[dict], relations: list[dict]) -> nx.DiGraph:
    """Directed 'happens-before' graph over event ids (u -> v: u before v),
    from every determinable date comparison and every cue relation.
    SIMULTANEOUS events are linked both ways only for cycle checks via
    ``same_time`` attributes, not as order edges."""
    g = nx.DiGraph()
    g.add_nodes_from(e["event_id"] for e in events)
    for scope in ("this_case", "cited_case"):
        dated = [e for e in events if e["narrative_scope"] == scope and event_interval(e)]
        for a in dated:
            for b in dated:
                if a is not b and date_relation(a, b)[0] == "BEFORE":
                    g.add_edge(a["event_id"], b["event_id"], basis="date_comparison")
    for r in relations:
        if r["basis"] != "textual_cue":
            continue
        if r["relation"] == "AFTER":
            g.add_edge(r["target"], r["source"], basis="textual_cue")
        elif r["relation"] == "BEFORE":
            g.add_edge(r["source"], r["target"], basis="textual_cue")
    return g


def _similar(a: str, b: str) -> float:
    import re

    ta = {w for w in re.findall(r"[a-z]{4,}", a.lower())}
    tb = {w for w in re.findall(r"[a-z]{4,}", b.lower())}
    return len(ta & tb) / min(len(ta), len(tb)) if ta and tb else 0.0


def detect_contradictions(events: list[dict], relations: list[dict]) -> list[dict]:
    """Conflicting dates or relations, each with both pieces of evidence.
    Nothing is resolved here: the caller shows both sides."""
    by_id = {e["event_id"]: e for e in events}
    found: list[dict] = []

    # 1. A cue says one order, the dates say another.
    for r in relations:
        if r["basis"] != "textual_cue":
            continue
        a, b = by_id[r["source"]], by_id[r["target"]]
        by_date, reason = date_relation(a, b)
        if not compatible(r["relation"], by_date):
            found.append({
                "type": "RELATION_CONFLICT", "severity": "conflict", "events": [a["event_id"], b["event_id"]],
                "detail": (
                    f"The text orders {a['event_id']} {r['relation']} {b['event_id']} (\"{r['cue']}\"), "
                    f"but the stated dates give {by_date} ({reason})."
                ),
                "evidence": [a["source_passage"]["sentence"][:300], b["source_passage"]["sentence"][:300]],
            })

    # 2. The same action stated with different dates.
    singles: dict[str, list[dict]] = {}
    for e in events:
        if e["narrative_scope"] == "this_case" and e["event_type"] == "JUDGMENT_DELIVERED" and e["event_date"]:
            singles.setdefault(e["event_type"], []).append(e)
    for etype, items in singles.items():
        dates = {e["event_date"] for e in items}
        if len(dates) > 1:
            found.append({
                "type": "DATE_CONFLICT", "severity": "conflict", "events": [e["event_id"] for e in items],
                "detail": f"{etype} is stated with different dates: {', '.join(sorted(dates))}.",
                "evidence": [e["source_passage"]["sentence"][:300] for e in items],
            })
    # Only actions that normally happen once per matter; hearings, orders,
    # letters recur on different dates by nature.
    typed = [e for e in events if e["event_type"] in _ONCE_PER_MATTER and e["date_precision"] == "day"]
    for i, a in enumerate(typed):
        for b in typed[i + 1:]:
            if (a["event_type"] == b["event_type"] and a["narrative_scope"] == b["narrative_scope"]
                    and a["event_date"] != b["event_date"]
                    and _similar(a["event_description"], b["event_description"]) >= 0.6):
                found.append({
                    "type": "DATE_CONFLICT", "severity": "possible", "events": [a["event_id"], b["event_id"]],
                    "detail": (
                        f"Two near-identical descriptions of a {a['event_label'].lower()} carry different dates "
                        f"({a['event_date']} vs {b['event_date']}); they may be one event stated inconsistently."
                    ),
                    "evidence": [a["source_passage"]["sentence"][:300], b["source_passage"]["sentence"][:300]],
                })

    # 3. Cycles in the happens-before order.
    g = order_graph(events, relations)
    try:
        cycle = nx.find_cycle(g)
    except nx.NetworkXNoCycle:
        cycle = []
    if cycle:
        ids = [u for u, _ in cycle]
        found.append({
            "type": "CYCLE", "severity": "conflict", "events": ids,
            "detail": "The stated order is circular: " + " -> ".join(ids + [ids[0]]) + ".",
            "evidence": [by_id[i]["source_passage"]["sentence"][:200] for i in ids],
        })

    # 4. A procedural step of this case dated after its own judgment.
    judgment = next((e for e in events if e["event_type"] == "JUDGMENT_DELIVERED"
                     and e["narrative_scope"] == "this_case" and e["date_precision"] == "day"), None)
    if judgment:
        jd = event_interval(judgment)
        for e in events:
            iv = event_interval(e)
            if (e["narrative_scope"] == "this_case" and e["event_type"] in _PROCEDURAL and iv and jd
                    and iv[0] > jd[1]):
                found.append({
                    "type": "CHRONOLOGY_ANOMALY", "severity": "warning",
                    "events": [e["event_id"], judgment["event_id"]],
                    "detail": (
                        f"{e['event_label']} ({e['event_date']}) is dated after the judgment "
                        f"({judgment['event_date']}); possibly a typo in the source or a later event."
                    ),
                    "evidence": [e["source_passage"]["sentence"][:300], judgment["source_passage"]["sentence"][:300]],
                })
    return found


def relation_summary(relations: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in relations:
        counts[r["relation"]] = counts.get(r["relation"], 0) + 1
    return counts
