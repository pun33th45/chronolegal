"""Legal event extraction (Module A).

Input: one judgment's indexed passages (the same chunks retrieval uses),
in reading order. Output: a list of events, each traceable to the exact
passage and sentence it was read from.

Method (deterministic, rule-based — no model can invent an event or a date):

1. **Stitch** the overlapping passages back into one text, keeping a map
   from every character to the passage(s) that contain it. Passages overlap
   by ~100 characters, so without this the same sentence would yield the
   same event twice and sentences cut at a passage boundary would lose
   their date.
2. **Split** into sentences (legal-abbreviation aware).
3. **Detect triggers**: a lexicon of legal procedural actions (filing of a
   petition / appeal, registration of a complaint, notice, order, hearing,
   affidavit / evidence, judgment delivery, arrest, release, acquittal ...).
4. **Attach dates**: each trigger takes the first date after it (before the
   next trigger) or else the nearest date before it, inside the sentence.
   Dates come only from temporal_expressions; an event with no date in its
   sentence keeps ``event_date = None``.
5. **Generic dated events**: a day/month-precise date in a sentence with no
   trigger still marks an event ("letter dated May 10, 1974"), with a low
   confidence and type ``OTHER``.
6. **Cues**: "thereafter", "on that date", "in response to the notice" ...
   become explicit relations to an earlier event (see relations.py).
7. **Scope**: events narrated from a *cited* precedent ("In that case, X was
   tortured ...") are marked ``narrative_scope = "cited_case"`` so temporal
   reasoning about *this* case can exclude them.

The confidence is a transparent feature score (trigger strength, date
precision, trigger-date distance, scope), not a calibrated probability;
the features are returned in ``confidence_basis``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.services.ai.judgment_date import extract_judgment_date
from app.services.temporal.sentences import split_sentences
from app.services.temporal.source_attribution import attribute, quoted_spans
from app.services.temporal.temporal_expressions import (
    TemporalExpression,
    find_temporal_expressions,
    interval,
    relative_cue_relation,
)

# rule-1.4: events carry ``attribution`` (quoted document / party submission / denial;
# None = the Court's narrative), and such events are not merged with the Court's own.
EXTRACTOR_VERSION = "rule-1.4"

# (type, human label, trigger pattern). Earlier entries win ties.
EVENT_TYPES: list[tuple[str, str, str]] = [
    ("JUDGMENT_DELIVERED", "Judgment delivered",
     r"judge?ment\s+(?:of\s+the\s+court\s+)?(?:was\s+|is\s+)?(?:delivered|pronounced|rendered)"
     r"|date\s+of\s+(?:the\s+)?judge?ment|decided\s+on|pronounced\s+on"),
    ("APPEAL_FILED", "Appeal filed",
     r"(?:criminal|civil)\s+appeals?\s*(?:\([^)]{1,20}\)\s*)?nos?\.?\s*[\d\-–]+(?=\s+of\s+\d{4})"
     r"|(?:filed|preferred|lodged|instituted)\s+(?:an?\s+|the\s+|this\s+|his\s+|their\s+)?(?:criminal\s+|civil\s+|first\s+|second\s+)?appeal"
     r"|appeals?\s+(?:was|were|has\s+been|had\s+been|is)\s+(?:filed|preferred|lodged|instituted)"
     r"|special\s+leave\s+petition\s+(?:was\s+|were\s+)?(?:filed|preferred)"
     r"|(?:special\s+)?leave\s+(?:to\s+appeal\s+)?(?:was\s+)?granted"
     r"|appealed\s+(?:to|against)"),
    ("COMPLAINT_REGISTERED", "Complaint / FIR registered",
     r"(?:lodged|filed|registered|made)\s+(?:an?\s+|the\s+)?(?:written\s+)?(?:complaint|FIR|first\s+information\s+report)"
     r"|(?:complaint|FIR|first\s+information\s+report)\s+(?:was|were|had\s+been|has\s+been)\s+(?:lodged|filed|registered|made|recorded)"
     r"|(?:a\s+)?case\s+(?:was|were|had\s+been)\s+registered|registered\s+a\s+case"),
    ("PETITION_FILED", "Petition filed",
     r"(?:writ\s+petition|special\s+leave\s+petition|petition)\s*(?:\([^)]{1,20}\)\s*)?nos?\.?\s*[\d\-–]+(?=\s+of\s+\d{4})"
     r"|(?:filed|preferred|moved|instituted)\s+(?:an?\s+|the\s+|this\s+|his\s+|their\s+)?"
     r"(?:writ\s+|habeas\s+corpus\s+|review\s+|transfer\s+|bail\s+|criminal\s+|civil\s+|public\s+interest\s+)?"
     r"(?:petition|application|suit|writ)"
     r"|(?:petition|application|suit)\s+(?:was|were|has\s+been|had\s+been)\s+(?:filed|preferred|moved|instituted)"
     r"|approached\s+(?:this|the)\s+(?:court|high\s+court|supreme\s+court|tribunal)"
     r"|treated\s+as\s+a\s+writ\s+petition"),
    ("COMMUNICATION", "Letter / communication",
     r"addressed\s+(?:a\s+)?letter|letter\s+(?:was\s+)?(?:addressed|written|sent|received)"
     r"|wrote\s+(?:a\s+)?letter|(?:was|were)\s+communicated|communicated\s+to|(?:was|were)\s+sent\s+to"),
    ("NOTICE_ISSUED", "Notice issued",
     r"notice\s+(?:was|were|had\s+been|has\s+been)\s+issued|issued\s+(?:a\s+)?(?:show\s+cause\s+)?notice"
     r"|show\s+cause\s+notice\s+(?:was\s+)?issued"),
    ("EVIDENCE_SUBMITTED", "Evidence / affidavit filed",
     r"filed\s+(?:an?\s+|the\s+|his\s+|its\s+|their\s+)?(?:counter[-\s]?)?(?:affidavit|counter|reply|return|written\s+statement|charge[-\s]?sheet)"
     r"|(?:affidavits?|counter[-\s]?affidavits?|charge[-\s]?sheets?|written\s+statements?)\s+(?:was|were|had\s+been|has\s+been|have\s+been)\s+(?:filed|submitted|placed\s+on\s+record)"
     r"|submitted\s+(?:a|the|its|his|their)\s+(?:\w+\s+)?reports?|reports?\s+(?:was|were)\s+submitted"
     r"|produced\s+(?:the\s+)?(?:evidence|documents|records)|(?:evidence|witnesses?)\s+(?:was|were)\s+(?:led|examined|recorded)"),
    ("DECISION", "Decision (allowed / dismissed)",
     r"(?:dismissed|allowed|disposed\s+of|rejected|quashed|upheld|set\s+aside)\s+(?:the\s+|his\s+|her\s+|their\s+|its\s+)?"
     r"(?:writ\s+|criminal\s+|civil\s+|bail\s+|review\s+)?(?:petition|appeal|application|suit|revision|complaint)"
     r"|(?:petition|appeal|application|suit|revision)\s+(?:was|were|had\s+been|has\s+been)\s+(?:dismissed|allowed|disposed\s+of|rejected)"
     r"|which\s+(?:was|were|had\s+been)\s+(?:earlier\s+|subsequently\s+|later\s+)?(?:dismissed|rejected|allowed)"),
    ("ORDER_PASSED", "Order passed",
     r"(?:passed|made|issued)\s+(?:an?\s+|the\s+)?(?:specific\s+|following\s+|interim\s+|final\s+)?orders?"
     r"|orders?\s+(?:was|were|had\s+been|has\s+been)\s+(?:passed|made)|\border\s+dated"
     r"|(?:this\s+court|the\s+court|high\s+court|we|bench)\s+directed|directed\s+that"),
    ("HEARING", "Hearing / listing",
     r"came\s+up\s+(?:for\s+hearing\s+)?before|(?:was|were)\s+(?:listed|heard|taken\s+up|posted)\b"
     r"|listed\s+before|adjourned|hearing\s+(?:was\s+)?(?:held|concluded)|arguments\s+were\s+heard"),
    ("ARREST", "Arrest / custody",
     r"(?:was|were)\s+arrested|arrested\s+(?:him|her|them|the)|taken\s+into\s+(?:police\s+)?custody"
     r"|(?:was|were)\s+detained|remanded\s+to"),
    ("RELEASE", "Release",
     r"(?:was|were|been)\s+released|released\s+from|enlarged\s+on\s+bail|granted\s+(?:\w+\s+)?bail"),
    ("ACQUITTAL", "Acquittal",
     r"(?:was|were)\s+acquitted|acquitted\s+(?:him|her|them|the)|order\s+of\s+acquittal"),
    ("CONVICTION", "Conviction / sentence",
     r"(?:was|were)\s+convicted|convicted\s+(?:him|her|them|the)|(?:was|were)\s+sentenced|sentenced\s+(?:him|her|them|to)"),
    ("DEATH", "Death", r"\bdied\b|was\s+killed|death\s+occurred|succumbed"),
    ("RECEIPT", "Received / produced",
     r"(?:was|were)\s+received\s+(?:on|from|in)|(?:was|were)\s+produced\s+before"),
    ("REPORT", "Report / finding", r"reported\s+(?:on|that)"),
    ("PUBLICATION", "Publication", r"(?:news\s+items?\s+)?published\s+in"),
]
EVENT_LABELS = {t: label for t, label, _ in EVENT_TYPES} | {
    "OTHER": "Dated event",
    "DEADLINE": "Deadline / compliance date",
}
# Types that record something that happened (vs. a date set for the future).
OCCURRENCE_TYPES = {t for t, _, _ in EVENT_TYPES} | {"OTHER"}
_TRIGGERS = [(t, re.compile(p, re.I)) for t, _, p in EVENT_TYPES]

# Noun in a cue ("in response to the notice") -> type of the event it points at.
_CUE_NOUN_TYPE = {
    "notice": "NOTICE_ISSUED", "order": "ORDER_PASSED", "direction": "ORDER_PASSED",
    "directions": "ORDER_PASSED", "letter": "COMMUNICATION", "judgment": "JUDGMENT_DELIVERED",
    "complaint": "COMPLAINT_REGISTERED", "petition": "PETITION_FILED", "appeal": "APPEAL_FILED",
    "report": "EVIDENCE_SUBMITTED", "affidavit": "EVIDENCE_SUBMITTED",
}

# Only cues that introduce a precedent's own FACTS start a cited narrative.
# A sentence that merely cites a precedent for its holding ("X Vs. Y
# [1994 (4) SCC 260] held that ...") does not: the next sentence is usually
# this case's own narrative again.
_CITED_CASE_CUE = re.compile(
    r"\bin\s+that\s+case\b|\bthe\s+facts\s+of\s+that\s+case\b|\bin\s+the\s+said\s+case\b|\bis\s+an\s+apt\s+case\b"
    r"|\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?['’?]s\s+case\s*(?:\(\s*supra\s*\)\s*)?(?:involved|concerned|arose)\b"
    r"|\bthe\s+facts\s+(?:in|of)\s+[A-Z][\w.]+(?:\s+[\w.]+){0,4}\s+(?:Vs?\.?|v\.)\s",
)
# Only explicit references to the judgment's own matter end a cited-case
# narrative ("the petitioner" is used inside precedents too).
_THIS_CASE_CUE = re.compile(
    r"\binstant\s+case\b|\bpresent\s+case\b|\bcase\s+(?:in\s+hand|at\s+hand|before\s+us)\b"
    r"|\bthis\s+(?:writ\s+)?(?:petition|appeal)\b|\b(?:came|come)\s+up\s+before\s+us\b",
    re.I,
)
_CITED_NARRATIVE_SENTENCES = 6
# Inside a precedent's narrative, these keep it going ("the deceased", "at the trial").
_CITED_CONTINUES = re.compile(r"\bthe\s+deceased\b|\bat\s+the\s+trial\b|\btrial\s+court\b|\bthe\s+said\s+case\b", re.I)
_MODAL = re.compile(r"\b(?:may|shall|must|should|can|cannot)\b", re.I)
_DIRECTED = re.compile(r"\b(?:directed|required|called\s+upon)\s+to\b|\bto\s+be\s+\w+ed\b", re.I)
_DEADLINE = re.compile(r"\b(?:by|before|on\s+or\s+before|within|latest\s+by|till|until)\s*$", re.I)
# Cues that may sit anywhere near the trigger vs. ones that only order the
# event when they open the sentence or directly precede the trigger.
_STRONG_CUE = re.compile(r"that\s+(?:date|day)|same\s+(?:date|day)|response|pursuance|pursuant|compliance", re.I)


def _cue_for(cues: list, t_start: int, t_end: int, lo_bound: int) -> Any:
    for c in cues:
        strong = bool(_STRONG_CUE.search(c.text))
        if strong and lo_bound <= c.start <= t_start and t_start - c.end <= 120:
            return c
        if strong and 0 <= c.start - t_end <= 40:
            return c
        if not strong and c.end <= t_start and (c.start <= 30 or t_start - c.end <= 25) and c.start >= lo_bound:
            return c
    return None

# An undated mention that only refers back to an earlier action: "had
# already been released", "after his acquittal", "more than 14 years after
# he was acquitted" (Rudul Sah: the last one produced a second, undated
# "Acquittal" next to the dated one).
_RESTATEMENT = re.compile(
    r"\balready\b|\bhad\s+(?:already\s+)?been\b|\bafter\s+(?:his|her|their)\b"
    r"|\b(?:after|since)\s+(?:he|she|they|it|the\s+\w+)\s+(?:was|were|had\s+been|had)\b",
    re.I,
)

_PERSON = re.compile(
    r"\b(?:Shri|Smt\.?|Sri|Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Justice)\s+((?:[A-Z][A-Za-z.\-]*\s?){1,4})"
)
_JUDGE = re.compile(r"\b([A-Z][A-Za-z.\-]+(?:\s+[A-Z][A-Za-z.\-]+)?),?\s+(?:C\.\s?J\.?|J\.)(?=\W|$)")
_ROLE = re.compile(
    r"\b(petitioners?|appellants?|respondents?|accused|complainants?|detenue?s?|prosecution|"
    r"defendants?|plaintiffs?)\b", re.I,
)
_COURT = re.compile(
    r"\b(Supreme\s+Court(?:\s+of\s+India)?|High\s+Court(?:\s+of\s+[A-Z][a-z]+)?|Court\s+of\s+Sessions"
    r"|Sessions\s+Court|(?:Additional\s+|Chief\s+)?(?:Sessions|District)\s+Judge|(?:Judicial\s+|Chief\s+Judicial\s+)?Magistrate"
    r"|this\s+Court|Tribunal|Privy\s+Council)\b", re.I,
)
_ORG = re.compile(
    r"\b(Government\s+of\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?|State\s+of\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?|Union\s+of\s+India"
    r"|Law\s+Department|[A-Z][a-z]+\s+(?:Central\s+)?Jail|(?:[A-Z][a-z]+\s+)?Police\s+Station(?:\s+[A-Z][a-z]+)?"
    r"|Legal\s+Aid\s+Services(?:,\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)?|[A-Z][a-z]+\s+Commission|Ministry\s+of\s+[A-Z][a-z]+)"
)
_PROVISION = re.compile(
    r"\b(?:Section|Sec\.|S\.)\s*\d+[A-Z]?(?:\s*\(\w+\))*(?:\s+of\s+the\s+[A-Z][A-Za-z.\s]{2,40}?(?:Act|Code)(?:,\s*\d{4})?)?"
    r"|\bArticles?\s+\d+[A-Z]?(?:\s*\(\w+\))*"
    r"|\b(?:[A-Z][a-z]+\s+){1,5}(?:Act|Code)(?:,?\s+\d{4})?"
)


@dataclass
class _Segment:
    chunk_index: int
    chunk_id: str
    page_number: int | None
    text: str  # whitespace-normalised passage text
    cover_start: int  # global span this passage covers (incl. overlap)
    cover_end: int


@dataclass
class StitchedDocument:
    case_id: str
    case_name: str
    text: str
    segments: list[_Segment] = field(default_factory=list)

    def passage_for(self, start: int, end: int, anchor: int | None = None) -> _Segment | None:
        """The earliest passage containing [start, end) entirely, else the
        one containing ``anchor`` (the trigger) — every event gets a passage."""
        for seg in self.segments:
            if seg.cover_start <= start and end <= seg.cover_end:
                return seg
        point = anchor if anchor is not None else start
        for seg in self.segments:
            if seg.cover_start <= point < seg.cover_end:
                return seg
        return self.segments[-1] if self.segments else None


def _normalise(text: str) -> str:
    return " ".join((text or "").split())


def _overlap(prev: str, cur: str, max_k: int = 600) -> int:
    for k in range(min(len(prev), len(cur), max_k), 19, -1):
        if prev.endswith(cur[:k]):
            return k
    return 0


def stitch_passages(case_id: str, chunks: list[tuple[str, dict]]) -> StitchedDocument:
    """Join overlapping passages (in chunk order) into one text."""
    ordered = sorted(chunks, key=lambda p: int((p[1] or {}).get("chunk_index", 0)))
    case_name = next((m.get("case_name") for _, m in ordered if m and m.get("case_name")), case_id)
    doc = StitchedDocument(case_id=case_id, case_name=case_name, text="")
    parts: list[str] = []
    pos = 0
    prev = ""
    for raw, meta in ordered:
        meta = meta or {}
        cur = _normalise(raw)
        if not cur:
            continue
        k = _overlap(prev, cur) if prev else 0
        new = cur[k:]
        if parts and k == 0:
            parts.append(" ")
            pos += 1
        cover_start = pos - k
        parts.append(new)
        pos += len(new)
        idx = int(meta.get("chunk_index", 0))
        doc.segments.append(_Segment(
            chunk_index=idx, chunk_id=f"{case_id}__chunk_{idx}", page_number=meta.get("page_number"),
            text=cur, cover_start=cover_start, cover_end=cover_start + len(cur),
        ))
        prev = cur
    doc.text = "".join(parts)
    return doc


def _unique(values: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for v in values:
        v = _normalise(v).strip(" ,.;:")
        if len(v) >= 2 and v.lower() not in seen:
            seen[v.lower()] = v
    return list(seen.values())


def extract_entities(text: str) -> dict[str, list[str]]:
    persons = [m.group(0).strip() for m in _PERSON.finditer(text)]
    persons += [m.group(0).strip() for m in _JUDGE.finditer(text)]
    return {
        "persons": _unique(persons),
        "parties": _unique([m.group(1).lower() for m in _ROLE.finditer(text)]),
        "courts": _unique([m.group(1) for m in _COURT.finditer(text)]),
        "organizations": _unique([m.group(1) for m in _ORG.finditer(text)]),
        "legal_provisions": _unique([m.group(0) for m in _PROVISION.finditer(text)])[:8],
    }


_HAS_DATE = re.compile(r"\b(?:1[6-9]|20)\d\d\b|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}")


@dataclass
class _Trigger:
    type: str
    start: int
    end: int
    text: str


def _find_triggers(sentence: str) -> list[_Trigger]:
    found: list[_Trigger] = []
    for etype, pattern in _TRIGGERS:
        for m in pattern.finditer(sentence):
            if any(m.start() < t.end and t.start < m.end() for t in found):
                continue
            found.append(_Trigger(etype, m.start(), m.end(), m.group(0)))
    found.sort(key=lambda t: t.start)
    # Two triggers of the same type within 40 chars describe one action
    # ("filed a petition ... which was treated as a writ petition") — unless
    # a date separates them ("came up before us on April 26, 1983 when we
    # adjourned it to August 1983" is two hearings).
    merged: list[_Trigger] = []
    for t in found:
        if (merged and merged[-1].type == t.type and t.start - merged[-1].end < 40
                and not _HAS_DATE.search(sentence[merged[-1].end:t.start])):
            continue
        merged.append(t)
    return merged


def _assign_dates(
    triggers: list[_Trigger], dates: list[TemporalExpression]
) -> dict[int, TemporalExpression]:
    """trigger position -> its date expression (within one sentence)."""
    assigned: dict[int, TemporalExpression] = {}
    used: set[int] = set()
    window = 140
    for i, trig in enumerate(triggers):
        next_start = triggers[i + 1].start if i + 1 < len(triggers) else 10**9
        prev_end = triggers[i - 1].end if i > 0 else -1
        after = [d for d in dates if trig.end <= d.start < next_start and d.start - trig.end <= window
                 and id(d) not in used]
        if after:
            assigned[i] = after[0]
            used.add(id(after[0]))
            continue
        before = [d for d in dates if prev_end <= d.start and d.end <= trig.start and trig.start - d.end <= window
                  and id(d) not in used]
        if before:
            assigned[i] = before[-1]
            used.add(id(before[-1]))
    return assigned


def _clause(sentence: str, start: int, end: int, lo: int, hi: int, cap: int = 320) -> tuple[int, int]:
    """A readable verbatim window around [start, end) inside [lo, hi)."""
    left = max(lo, start - 160)
    cut = max(sentence.rfind(";", left, start), sentence.rfind(":", left, start))
    if cut != -1 and start - cut < 160:
        left = cut + 1
    right = min(hi, end + 160)
    stop = sentence.find(";", end, right)
    if stop != -1:
        right = stop
    if right - left > cap:
        right = left + cap
    return left, right


def _confidence(event_type: str, precision: str | None, distance: int | None, scope: str) -> tuple[float, dict]:
    basis = {
        "trigger": 0.3 if event_type in ("OTHER", "DEADLINE") else 0.55,
        "date_precision": {"day": 0.3, "month": 0.2, "range": 0.2, "year": 0.08}.get(precision or "", 0.0),
        "trigger_date_proximity": 0.05 if distance is not None and distance <= 60 else 0.0,
        "scope_penalty": -0.25 if scope == "cited_case" else 0.0,
    }
    return round(min(0.95, max(0.05, sum(basis.values()))), 2), basis


def extract_events(
    case_id: str,
    chunks: list[tuple[str, dict]],
    facts_region: float = 0.35,
    facts_chars: int = 8000,
) -> list[dict[str, Any]]:
    """Events of one judgment, in document order.

    ``chunks`` are (passage text, metadata) pairs as stored in the vector
    index (metadata needs ``chunk_index``; ``case_name`` and
    ``page_number`` are used when present)."""
    doc = stitch_passages(case_id, chunks)
    if not doc.text:
        return []
    text = doc.text
    total = len(text)
    events: list[dict[str, Any]] = []
    quoted = quoted_spans(text)
    cited_ttl = 0  # sentences left in a cited-precedent narrative

    for s_start, s_end in split_sentences(text):
        sentence = text[s_start:s_end]
        if _CITED_CASE_CUE.search(sentence) and not re.search(
            r"\b(?:petitioner|appellant|detenu|instant\s+case|present\s+case|this\s+(?:writ\s+)?petition)\b", sentence, re.I
        ):
            cited_ttl = _CITED_NARRATIVE_SENTENCES
        elif _THIS_CASE_CUE.search(sentence):
            cited_ttl = 0
        elif cited_ttl > 0 and _CITED_CONTINUES.search(sentence):
            cited_ttl = _CITED_NARRATIVE_SENTENCES
        scope = "cited_case" if cited_ttl > 0 else "this_case"
        cited_ttl = max(0, cited_ttl - 1)

        exprs = find_temporal_expressions(sentence)
        dates = [e for e in exprs if e.kind in ("date", "range")]
        cues = [e for e in exprs if e.kind in ("relative", "anaphoric")]
        triggers = _find_triggers(sentence)
        assigned = _assign_dates(triggers, dates)
        used_dates = {id(d) for d in assigned.values()}

        items: list[tuple[str, int, int, TemporalExpression | None, str]] = []
        for i, trig in enumerate(triggers):
            items.append((trig.type, trig.start, trig.end, assigned.get(i), trig.text))
        # Dated sentences with no trigger: a generic event per precise date.
        for d in dates:
            if id(d) in used_dates or d.precision not in ("day", "month", "range"):
                continue
            # "shall be complied with by 31st December, 2006": a date set
            # for the future, not something that happened on it.
            deadline = _DEADLINE.search(sentence[max(0, d.start - 25):d.start]) and (
                _MODAL.search(sentence[:d.start]) or _DIRECTED.search(sentence[:d.start])
            )
            items.append(("DEADLINE" if deadline else "OTHER", d.start, d.end, d, ""))
        items.sort(key=lambda it: it[1])

        for k, (etype, t_start, t_end, date_expr, trig_text) in enumerate(items):
            in_facts = s_start <= min(total * facts_region, facts_chars)
            cue = _cue_for(cues, t_start, t_end, lo_bound=items[k - 1][2] if k > 0 else 0)
            if date_expr is None:
                # An undated action counts only where it is anchored in the
                # narrative: an ordering cue, or the facts at the start —
                # and not when it merely restates an earlier action
                # ("had already been released", "after his acquittal") or
                # states a rule rather than an occurrence ("any police
                # officer may arrest ... against whom a complaint has been made").
                if etype == "OTHER" or scope != "this_case" or not (cue or in_facts):
                    continue
                if _RESTATEMENT.search(sentence[max(0, t_start - 30):t_end + 5]):
                    continue
                if _MODAL.search(sentence[:t_start]):
                    continue
            lo = items[k - 1][2] if k > 0 else 0
            hi = items[k + 1][1] if k + 1 < len(items) else len(sentence)
            span_start = min(t_start, date_expr.start if date_expr else t_start)
            span_end = max(t_end, date_expr.end if date_expr else t_end)
            c_start, c_end = _clause(sentence, span_start, span_end, lo, hi)
            description = sentence[c_start:c_end].strip(" ,;:")
            g_start, g_end = s_start + c_start, s_start + c_end
            seg = doc.passage_for(s_start, s_end, anchor=s_start + t_start) or doc.passage_for(g_start, g_end)
            distance = None
            if date_expr is not None:
                distance = max(0, date_expr.start - t_end) if date_expr.start >= t_end else max(0, t_start - date_expr.end)
            confidence, basis = _confidence(etype, date_expr.precision if date_expr else None, distance, scope)
            if date_expr is None:
                basis["undated_anchor"] = "cue" if cue else "facts_region"
            attribution = attribute(text, quoted, s_start + t_start, sentence, s_start)
            if attribution is not None:
                # Reported, not stated by the Court: kept, but never ranked above the Court's own account.
                confidence = round(confidence * 0.9, 3)
                basis["attribution"] = attribution["kind"]
            events.append({
                "event_id": "",
                "event_type": etype,
                "event_label": EVENT_LABELS.get(etype, etype.title()),
                "event_description": description,
                "trigger": trig_text or None,
                "event_date": date_expr.iso if date_expr else None,
                "event_date_end": (
                    date_expr.value_end.isoformat() if date_expr and date_expr.precision == "range" and date_expr.value_end else None
                ),
                "date_precision": date_expr.precision if date_expr else "unknown",
                "date_qualifier": date_expr.qualifier if date_expr else None,
                "temporal_expression": (date_expr.text if date_expr else (cue.text if cue else None)),
                "entities": extract_entities(description),
                "source_document": {"case_id": case_id, "case_name": doc.case_name},
                "source_passage": {
                    "chunk_id": seg.chunk_id if seg else None,
                    "chunk_index": seg.chunk_index if seg else None,
                    "page_number": seg.page_number if seg else None,
                    "sentence": sentence.strip(),
                },
                "confidence": confidence,
                "confidence_basis": basis,
                "narrative_scope": scope,
                "doc_position": s_start + t_start,
                "cue": (
                    {"text": cue.text, "relation": relative_cue_relation(cue.text), "antecedent": None}
                    if cue and relative_cue_relation(cue.text) else None
                ),
                "extraction_method": "rule",
                "attribution": attribution,
            })

    events = _add_judgment_date_event(doc, events)
    events = _dedupe(events)
    events.sort(key=lambda e: e["doc_position"])
    for n, e in enumerate(events, start=1):
        e["event_id"] = f"E{n:03d}"
    _resolve_cue_antecedents(events)
    return events


def _add_judgment_date_event(doc: StitchedDocument, events: list[dict]) -> list[dict]:
    """The decision date as the court states it (header / "decided on" /
    signature block) — added only if no trigger already produced it."""
    found = extract_judgment_date(doc.text)
    if not found:
        return events
    iso = found.value.isoformat()
    if any(e["event_type"] == "JUDGMENT_DELIVERED" and e["event_date"] == iso for e in events):
        return events
    pos = doc.text.find(found.raw)
    if pos == -1:
        return events
    seg = doc.passage_for(pos, pos + len(found.raw))
    lo = max(0, pos - 120)
    description = doc.text[lo:pos + len(found.raw)].strip()
    confidence, basis = _confidence("JUDGMENT_DELIVERED", "day", 0, "this_case")
    basis["judgment_date_source"] = found.source
    events.append({
        "event_id": "", "event_type": "JUDGMENT_DELIVERED", "event_label": EVENT_LABELS["JUDGMENT_DELIVERED"],
        "event_description": description, "trigger": f"judgment date ({found.source})",
        "event_date": iso, "event_date_end": None, "date_precision": "day", "date_qualifier": None,
        "temporal_expression": found.raw, "entities": extract_entities(description),
        "source_document": {"case_id": doc.case_id, "case_name": doc.case_name},
        "source_passage": {
            "chunk_id": seg.chunk_id if seg else None, "chunk_index": seg.chunk_index if seg else None,
            "page_number": seg.page_number if seg else None, "sentence": description,
        },
        "confidence": confidence, "confidence_basis": basis, "narrative_scope": "this_case",
        "doc_position": pos, "cue": None, "extraction_method": "rule",
    })
    return events


_STOP = {
    "the", "and", "was", "were", "that", "this", "with", "from", "for", "his", "her", "their", "had",
    "has", "have", "been", "which", "who", "into", "upon", "said", "also", "than", "more", "they",
}


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _STOP}


_SINGLETON_TYPES = {"JUDGMENT_DELIVERED"}
_RESTATEMENT_WINDOW = 1500  # chars: an undated same-type mention this close restates a dated one


def _is_duplicate(k: dict, e: dict) -> bool:
    if (
        e["event_type"] == "OTHER" and e["event_date"] and e["event_date"] == k["event_date"]
        and abs(e["doc_position"] - k["doc_position"]) <= 400
    ):
        return True  # the bare date of an action already typed nearby (signature line)
    if k["event_type"] != e["event_type"] or k["narrative_scope"] != e["narrative_scope"]:
        return False
    ka, ea = (k.get("attribution") or {}).get("kind"), (e.get("attribution") or {}).get("kind")
    if "party_denial" in (ka, ea) and ka != ea:
        return False  # a denial of an event is not a restatement of it
    if ka != ea and k["event_date"] != e["event_date"]:
        return False  # different speakers, different dates: both accounts are kept
    if e["event_date"] is None and k["event_date"] is not None:
        # Undated restatement of a dated event ("The Judgment of the Court
        # was delivered by ...", "after he was acquitted"). An undated event
        # anchored by its own ordering cue is a separate action.
        if e["event_type"] in _SINGLETON_TYPES:
            return True
        if e.get("cue") is not None or not (0 <= e["doc_position"] - k["doc_position"] <= _RESTATEMENT_WINDOW):
            return False
        a, b = _tokens(k["event_description"]), _tokens(e["event_description"])
        return bool(a and b and len(a & b) / min(len(a), len(b)) >= 0.25)
    if e["event_date"] is None or k["event_date"] is None:
        return False
    if k["event_date"] != e["event_date"]:
        # "order dated 31st October, 2013" restated as "our aforesaid order
        # dated ... October, 2013": a less precise date inside the other's.
        ik = interval(k["date_precision"], k["event_date"], k.get("event_date_end"))
        ie = interval(e["date_precision"], e["event_date"], e.get("event_date_end"))
        if not ik or not ie or k["date_precision"] == e["date_precision"]:
            return False
        inner, outer = (ik, ie) if (ik[1] - ik[0]) <= (ie[1] - ie[0]) else (ie, ik)
        if not (outer[0] <= inner[0] and inner[1] <= outer[1]):
            return False
        a, b = _tokens(k["event_description"]), _tokens(e["event_description"])
        return bool(a and b and len(a & b) / min(len(a), len(b)) >= 0.3)
    if e["date_precision"] == "day":
        return True  # same action type on the same stated day
    a, b = _tokens(k["event_description"]), _tokens(e["event_description"])
    return bool(a and b and len(a & b) / min(len(a), len(b)) >= 0.5)


def _dedupe(events: list[dict]) -> list[dict]:
    """One event per (type, day) — and no undated restatements of a dated
    event; keep the more confident mention, remember where else it was
    stated, and keep any ordering cue a duplicate carried."""
    kept: list[dict] = []
    for e in sorted(events, key=lambda x: (-x["confidence"], x["doc_position"])):
        dup = next((k for k in kept if _is_duplicate(k, e)), None)
        if dup is None:
            e.setdefault("also_stated_in", [])
            kept.append(e)
        else:
            cid = e["source_passage"]["chunk_id"]
            if cid and cid != dup["source_passage"]["chunk_id"] and cid not in dup["also_stated_in"]:
                dup["also_stated_in"].append(cid)
            if dup.get("cue") is None and e.get("cue") is not None and e["doc_position"] > dup["doc_position"]:
                dup["cue"] = e["cue"]
    return kept


def _resolve_cue_antecedents(events: list[dict]) -> None:
    """Point each cue at the earlier event it refers back to.

    "in response to the notice"  -> latest earlier NOTICE_ISSUED
    "on that date"               -> latest earlier event with a date
    "thereafter" / "earlier"     -> the immediately preceding event"""
    for i, e in enumerate(events):
        cue = e.get("cue")
        if not cue:
            continue
        earlier = [p for p in events[:i] if p["narrative_scope"] == e["narrative_scope"]]
        target = None
        noun = re.search(r"(?:the|that|this|said)\s+(\w+)$", cue["text"].lower())
        if noun and noun.group(1) in _CUE_NOUN_TYPE:
            wanted = _CUE_NOUN_TYPE[noun.group(1)]
            target = next((p for p in reversed(earlier) if p["event_type"] == wanted), None)
        elif noun and re.search(r"response|pursuan|compliance", cue["text"].lower()):
            target = None  # "in pursuance of the <something else>": no event to point at
        elif cue["relation"] == "SIMULTANEOUS":
            target = next((p for p in reversed(earlier) if p["event_date"]), None)
        elif earlier:
            target = earlier[-1]
        if target is None or target["event_id"] == e["event_id"]:
            e["cue"] = None
            continue
        cue["antecedent"] = target["event_id"]
