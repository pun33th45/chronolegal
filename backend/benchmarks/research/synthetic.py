"""Synthetic judgments with events, dates and relations known by construction.

Purpose: a controlled test of the temporal pipeline (extraction -> graph ->
reasoning) where the correct answer is certain, including the hard cases:
month/year precision, undated events ordered only by a cue ("Thereafter",
"On that date", "In response to the notice"), dates in several formats,
law-report citation years, statute years, and a cited precedent's own
narrative (which must not enter this case's chronology).

Limitation (reported with every result): the sentence templates were written
by the same author as the extraction rules, so phrasing is closer to the
rules than real judgments are. Real-judgment results (data/event_gold.json)
are the measure of extraction quality; synthetic results mainly measure the
reasoning given the text.

The gold relation between two events is derived from what the TEXT states
(stated precision + cues), by an implementation independent of the app's.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]

TEMPLATES: dict[str, list[str]] = {
    "COMPLAINT_REGISTERED": ["The complainant lodged a complaint {d} at the Kotwali police station.",
                             "A first information report was registered {d} against the accused."],
    "ARREST": ["The accused was arrested {d}.", "The appellant was taken into custody {d}."],
    "RELEASE": ["He was released on bail {d}.", "The accused was enlarged on bail {d}."],
    "PETITION_FILED": ["The accused filed a petition before the High Court {d}.", "A writ petition was filed {d}."],
    "NOTICE_ISSUED": ["Notice was issued to the respondents {d}."],
    "EVIDENCE_SUBMITTED": ["The State filed a counter affidavit {d}.", "The prosecution filed a charge-sheet {d}."],
    "HEARING": ["The matter came up for hearing before the Sessions Court {d}.", "The case was heard {d}."],
    "ORDER_PASSED": ["The court passed an interim order {d}.", "An order was passed {d} directing a medical examination."],
    "CONVICTION": ["The Sessions Judge convicted the accused {d}.", "The accused was convicted {d}."],
    "APPEAL_FILED": ["The accused filed an appeal against the conviction {d}.", "An appeal was preferred {d}."],
}
ANCHOR_PHRASE = {
    "COMPLAINT_REGISTERED": "the complaint", "ARREST": "the arrest", "RELEASE": "the release on bail",
    "PETITION_FILED": "the filing of the petition", "NOTICE_ISSUED": "the issue of notice",
    "EVIDENCE_SUBMITTED": "the filing of the counter affidavit", "HEARING": "the hearing",
    "ORDER_PASSED": "the interim order", "CONVICTION": "the conviction", "APPEAL_FILED": "the filing of the appeal",
    "JUDGMENT_DELIVERED": "the judgment",
}
ORDER_TYPES = ["COMPLAINT_REGISTERED", "ARREST", "RELEASE", "PETITION_FILED", "NOTICE_ISSUED",
               "EVIDENCE_SUBMITTED", "HEARING", "ORDER_PASSED", "CONVICTION", "APPEAL_FILED"]
DISTRACTORS = [
    "This Court in Joginder Kumar Vs. State of U.P. [1994 (4) SCC, 260] held that no arrest can be made merely because it is lawful.",
    "Chapter V of the Code of Criminal Procedure, 1973 deals with the powers of arrest.",
    "The guarantee under Article 21 of the Constitution extends to every person in custody.",
]
CITED_NARRATIVE = (
    "State of M.P. Vs. Shyamsunder Trivedi [1995 (3) Scale, 343] is an apt case. In that case, the deceased was "
    "arrested on {d1} and was released from custody on {d2}."
)


@dataclass
class SynEvent:
    id: str
    type: str
    true_date: date
    stated: str | None  # what the text states: ISO at stated precision, or None
    precision: str  # day | month | year | unknown
    cue: tuple[str, str] | None = None  # (relation, antecedent id)
    sentence_index: int = 0


@dataclass
class SynDoc:
    key: str
    case_id: str
    text: str
    chunks: list[tuple[str, dict]]
    events: list[SynEvent]
    relations: dict[tuple[str, str], str] = field(default_factory=dict)
    questions: list[dict] = field(default_factory=list)


def _fmt_day(d: date, rng: random.Random) -> str:
    style = rng.randrange(4)
    if style == 0:
        return f"on {d.day} {MONTHS[d.month - 1]} {d.year}"
    if style == 1:
        return f"on {MONTHS[d.month - 1]} {d.day}, {d.year}"
    if style == 2:
        return f"on {d.day}.{d.month}.{d.year}"
    suffix = "th" if 11 <= d.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    return f"on {d.day}{suffix} {MONTHS[d.month - 1]}, {d.year}"


def _interval(e: SynEvent) -> tuple[date, date] | None:
    if e.stated is None:
        return None
    if e.precision == "day":
        return e.true_date, e.true_date
    if e.precision == "month":
        first = e.true_date.replace(day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        return first, nxt - timedelta(days=1)
    return date(e.true_date.year, 1, 1), date(e.true_date.year, 12, 31)


def gold_relation(a: SynEvent, b: SynEvent, events: dict[str, SynEvent]) -> str:
    """What the text lets a careful reader conclude about a vs b: the stated
    dates at their stated precision, plus the cue chain of undated events."""
    if a.id == b.id:
        return "SIMULTANEOUS"
    if a.cue and a.cue[1] == b.id:
        return a.cue[0]
    if b.cue and b.cue[1] == a.id:
        return _flip(b.cue[0])
    if a.stated is None and a.cue and a.cue[0] == "SIMULTANEOUS":
        return gold_relation(events[a.cue[1]], b, events)
    if b.stated is None and b.cue and b.cue[0] == "SIMULTANEOUS":
        return gold_relation(a, events[b.cue[1]], events)
    if a.stated is None and a.cue and a.cue[0] == "AFTER":
        # a is after its antecedent: so a is after b if the antecedent is not before b.
        return "AFTER" if gold_relation(events[a.cue[1]], b, events) in ("AFTER", "SIMULTANEOUS") else "UNDETERMINED"
    if b.stated is None and b.cue and b.cue[0] == "AFTER":
        return "BEFORE" if gold_relation(a, events[b.cue[1]], events) in ("BEFORE", "SIMULTANEOUS") else "UNDETERMINED"
    ia, ib = _interval(a), _interval(b)
    if not (ia and ib):
        return "UNDETERMINED"
    if ia[1] < ib[0]:
        return "BEFORE"
    if ia[0] > ib[1]:
        return "AFTER"
    if ia == ib and a.precision == b.precision == "day":
        return "SIMULTANEOUS"
    return "UNDETERMINED"


CHUNK_SIZE, CHUNK_OVERLAP = 420, 100
CHUNK_STEP = CHUNK_SIZE - CHUNK_OVERLAP


def _chunk(text: str) -> list[str]:
    """Overlapping passages, like the indexer's (which also overlap)."""
    out, start = [], 0
    while start < len(text):
        out.append(text[start:start + CHUNK_SIZE])
        if start + CHUNK_SIZE >= len(text):
            break
        start += CHUNK_STEP
    return out


def generate(n_docs: int = 40, seed: int = 7) -> list[SynDoc]:
    rng = random.Random(seed)
    docs = []
    for k in range(n_docs):
        types = rng.sample(ORDER_TYPES, rng.randint(5, 8))
        types.sort(key=ORDER_TYPES.index)
        d = date(rng.randint(1990, 2012), rng.randint(1, 12), rng.randint(1, 28))
        events: list[SynEvent] = []
        for i, t in enumerate(types):
            d = d + timedelta(days=rng.randint(20, 240))
            roll = rng.random()
            if i > 0 and roll < 0.12:
                ante = events[-1]
                events.append(SynEvent(f"S{i + 1}", t, d, None, "unknown", ("AFTER", ante.id)))
            elif i > 0 and roll < 0.2 and events[-1].stated and events[-1].precision == "day":
                ante = events[-1]
                events.append(SynEvent(f"S{i + 1}", t, ante.true_date, None, "unknown", ("SIMULTANEOUS", ante.id)))
            elif roll < 0.32:
                events.append(SynEvent(f"S{i + 1}", t, d, f"{d.year}-{d.month:02d}", "month"))
            elif roll < 0.4:
                events.append(SynEvent(f"S{i + 1}", t, d, str(d.year), "year"))
            else:
                events.append(SynEvent(f"S{i + 1}", t, d, d.isoformat(), "day"))
        jd = events[-1].true_date + timedelta(days=rng.randint(30, 400))
        judgment = SynEvent(f"S{len(types) + 1}", "JUDGMENT_DELIVERED", jd, jd.isoformat(), "day")

        sentences = [f"IN THE SUPREME COURT OF INDIA. DATE OF JUDGMENT: {jd.day:02d}/{jd.month:02d}/{jd.year}. J U D G M E N T."]
        for e in events:
            tpl = rng.choice(TEMPLATES[e.type])
            if e.stated is None and e.cue and e.cue[0] == "AFTER":
                body = tpl.replace(" {d}", "")
                if e.type == "EVIDENCE_SUBMITTED" and any(x.type == "NOTICE_ISSUED" and x.id == e.cue[1] for x in events):
                    s = "In response to the notice, " + body[0].lower() + body[1:]
                else:
                    s = "Thereafter, " + body[0].lower() + body[1:]
            elif e.stated is None:
                s = "On that date, " + tpl.replace(" {d}", "")[0].lower() + tpl.replace(" {d}", "")[1:]
            elif e.precision == "day":
                s = tpl.format(d=_fmt_day(e.true_date, rng))
            elif e.precision == "month":
                s = tpl.format(d=f"in {MONTHS[e.true_date.month - 1]} {e.true_date.year}")
            else:
                s = tpl.format(d=f"in {e.true_date.year}")
            if rng.random() < 0.3:
                sentences.append(rng.choice(DISTRACTORS))
            e.sentence_index = len(sentences)
            sentences.append(s)
        if rng.random() < 0.5:
            d1 = date(rng.randint(1980, 1989), rng.randint(1, 12), rng.randint(1, 28))
            sentences.append(CITED_NARRATIVE.format(d1=_fmt_day(d1, rng)[3:], d2=_fmt_day(d1 + timedelta(days=3), rng)[3:]))
        sentences.append("In the result, the appeal is disposed of in the above terms.")
        text = " ".join(sentences)
        case_id = f"synthetic_{k:03d}"
        chunks = [(c, {"case_id": case_id, "case_name": f"Synthetic {k}", "chunk_index": i}) for i, c in enumerate(_chunk(text))]
        all_events = events + [judgment]
        judgment.sentence_index = 0
        by_id = {e.id: e for e in all_events}
        doc = SynDoc(f"syn{k:03d}", case_id, text, chunks, all_events)
        for i, a in enumerate(all_events):
            for b in all_events[i + 1:]:
                doc.relations[(a.id, b.id)] = gold_relation(a, b, by_id)
        doc.questions = _questions(doc, rng, by_id)
        docs.append(doc)
    return docs


def _questions(doc: SynDoc, rng: random.Random, by_id: dict[str, SynEvent]) -> list[dict]:
    ev = [e for e in doc.events if e.type != "JUDGMENT_DELIVERED"]
    dated = [e for e in ev if e.stated]
    qs: list[dict] = []
    anchor = rng.choice(dated)
    before = sorted(x.id for x in doc.events if x.id != anchor.id
                    and doc.relations.get((x.id, anchor.id), _flip(doc.relations.get((anchor.id, x.id)))) == "BEFORE")
    after = sorted(x.id for x in doc.events if x.id != anchor.id
                   and doc.relations.get((x.id, anchor.id), _flip(doc.relations.get((anchor.id, x.id)))) == "AFTER")
    qs.append({"kind": "BEFORE", "question": f"What happened before {ANCHOR_PHRASE[anchor.type]}?", "gold": {"type": "set", "events": before}})
    qs.append({"kind": "AFTER", "question": f"What happened after {ANCHOR_PHRASE[anchor.type]}?", "gold": {"type": "set", "events": after}})
    if len(ev) >= 2:
        a, b = rng.sample(ev, 2)
        rel = doc.relations.get((a.id, b.id)) or _flip(doc.relations.get((b.id, a.id)))
        qs.append({"kind": "ORDER", "question": f"Was {ANCHOR_PHRASE[a.type]} before or after {ANCHOR_PHRASE[b.type]}?",
                   "gold": {"type": "relation", "value": rel}})
    day = [e for e in dated if e.precision == "day"]
    if len(day) >= 2:
        a, b = sorted(rng.sample(day, 2), key=lambda e: e.true_date)
        qs.append({"kind": "GAP", "question": f"How many days were there between {ANCHOR_PHRASE[a.type]} and {ANCHOR_PHRASE[b.type]}?",
                   "gold": {"type": "gap_days", "value": (b.true_date - a.true_date).days}})
    imprecise = [e for e in dated if e.precision in ("month", "year")]
    if imprecise and day:
        a = rng.choice(imprecise)
        b = rng.choice(day)
        qs.append({"kind": "GAP", "question": f"How long was it between {ANCHOR_PHRASE[a.type]} and {ANCHOR_PHRASE[b.type]}?",
                   "gold": {"type": "gap_inexact"}})
    w = rng.choice(ev)
    qs.append({"kind": "WHEN", "question": f"When was {ANCHOR_PHRASE[w.type]}?",
               "gold": {"type": "date", "value": w.stated} if w.stated else (
                   {"type": "date_inferred", "value": by_id[w.cue[1]].stated} if w.cue and w.cue[0] == "SIMULTANEOUS"
                   else {"type": "no_date"})})
    missing = [t for t in ORDER_TYPES if t not in {e.type for e in doc.events}]
    if missing:
        qs.append({"kind": "WHEN", "question": f"When was {ANCHOR_PHRASE[rng.choice(missing)]}?", "gold": {"type": "unanswerable"}})
    for i, q in enumerate(qs):
        q["id"] = f"{doc.key}-q{i + 1}"
    return qs


def _flip(rel: str | None) -> str | None:
    return {"BEFORE": "AFTER", "AFTER": "BEFORE"}.get(rel, rel) if rel else None


def gold_events_as_dicts(doc: SynDoc) -> list[dict]:
    """Gold events in the event_gold.json shape (chunk = where the sentence starts)."""
    out = []
    for e in doc.events:
        p = max(0, doc.text.find(_needle(doc, e)))
        # Chunks start every CHUNK_STEP characters; the alignment tolerates +-1 chunk.
        out.append({"id": e.id, "type": e.type, "date": e.stated, "precision": e.precision,
                    "chunk": min(p // CHUNK_STEP, len(doc.chunks) - 1)})
    return out


def _needle(doc: SynDoc, e: SynEvent) -> str:
    if e.type == "JUDGMENT_DELIVERED":
        return "DATE OF JUDGMENT"
    for tpl in TEMPLATES[e.type]:
        head = tpl.split(" {d}")[0]
        for variant in (head, head[0].lower() + head[1:]):
            if variant in doc.text:
                return variant
    return e.type
