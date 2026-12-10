"""Typed case knowledge graph for one judgment (rule-based, no LLM).

Nodes: case, court, judge, party, order, event, statute.
Edges (directional, labelled), each with the passage it rests on:

  PARTY_INVOLVED_IN_CASE   party  -> case     "PETITIONER: … Vs. RESPONDENT: …" header
  COURT_DECIDED_CASE       court  -> case     court named in the header
  JUDGE_PARTICIPATED_IN    judge  -> case     "BENCH:" header
  JUDGE_AUTHORED_OPINION   judge  -> case     "The Judgment of the Court was delivered by X"
                                              and separate / dissenting opinion markers
  COURT_ISSUED_ORDER       court  -> order    the order's own sentence names the court acting
                                              (graph_questions.attributed_courts); "we" is the
                                              bench delivering this judgment
  EVENT_PRECEDES_EVENT     event  -> event    temporal relations (stated cue or computed from dates)
  EVENT_SAME_TIME_AS       event  -> event    stated simultaneity ("on that date")
  EVENT_DURING             event  -> event    one event's date inside the other's period
  CASE_REFERENCES_CASE     case   -> case     a case cited in the judgment body; also later cases
                                              that refer to this one when the report's citator
                                              note lists them (marked editorial, not the court's)
  CASE_INVOKES_PROVISION   case   -> statute  "(Under Article 32 …)" and provisions the body discusses
  EVENT_MENTIONS_PROVISION event  -> statute  provision named in the event's sentence

Nothing is added without a matching passage; a relationship the text does
not state is left out rather than guessed. Separate opinions are detected by
explicit markers only; when one is found, "we" inside it is not attributed to
the Court.
"""

from __future__ import annotations

import bisect
import re
from typing import Any

from app.services.temporal.event_extractor import StitchedDocument, extract_entities, stitch_passages
from app.services.temporal.graph_questions import (
    DECISION_TYPES, THIS_BENCH, attributed_courts, is_header_judgment, learned_judge_antecedent,
)
from app.services.temporal.sentences import split_sentences

CASE_GRAPH_VERSION = 2  # 2: dash / "I"-opening dissent markers, heading words stripped, quoted-document basis

# Orders and decisions (a hearing is not an order: "we adjourned it" is a hearing the court held).
ORDER_TYPES = {"ORDER_PASSED", "DECISION", "ACQUITTAL", "CONVICTION", "NOTICE_ISSUED", "JUDGMENT_DELIVERED"}
assert ORDER_TYPES - {"JUDGMENT_DELIVERED"} <= DECISION_TYPES

EDGE_LABELS = {
    "PARTY_INVOLVED_IN_CASE": "is a party to",
    "COURT_DECIDED_CASE": "decided",
    "JUDGE_PARTICIPATED_IN": "sat on the bench of",
    "JUDGE_AUTHORED_OPINION": "wrote",
    "COURT_ISSUED_ORDER": "issued",
    "COURT_HELD_HEARING": "heard",
    "EVENT_PRECEDES_EVENT": "precedes",
    "EVENT_SAME_TIME_AS": "same time as",
    "EVENT_DURING": "during",
    "CASE_REFERENCES_CASE": "refers to",
    "CASE_INVOKES_PROVISION": "invokes",
    "EVENT_MENTIONS_PROVISION": "names",
}

# JUDIS / SCR style citator codes (editorial: what LATER cases did with this one).
_CITATOR_TREATMENT = {
    "F": "followed", "RF": "referred to", "R": "relied on", "E": "explained", "D": "distinguished",
    "O": "overruled", "C": "cited", "APL": "applied", "AF": "affirmed", "MV": "modified",
}

_SMALL = {"of", "and", "the", "in", "for", "on", "at", "by", "to", "an", "a", "vs", "v"}


def _title(s: str) -> str:
    """'STATE OF BIHAR AND ANOTHER' -> 'State of Bihar and Another' (only for all-caps text)."""
    s = " ".join(s.split()).strip(" ,;:")
    if not s.isupper():
        return s

    def cap(i: int, w: str) -> str:
        if re.fullmatch(r"(?:[a-z]\.)+[a-z]?\.?", w):
            return w.upper()  # initials: "y.v." -> "Y.V."
        return w if (i and w in _SMALL) else w[:1].upper() + w[1:]

    return " ".join(cap(i, w) for i, w in enumerate(s.lower().split()))


class _Text:
    """Stitched judgment text with passage lookup and sentence evidence."""

    def __init__(self, doc: StitchedDocument):
        self.doc = doc
        self.text = doc.text
        self.sents = split_sentences(doc.text)
        self.starts = [s for s, _ in self.sents]

    def sentence_at(self, pos: int) -> tuple[int, int]:
        i = max(0, bisect.bisect_right(self.starts, pos) - 1)
        return self.sents[i] if self.sents else (0, len(self.text))

    def evidence(self, start: int, end: int, window: bool = False) -> dict[str, Any]:
        if window:  # header lines are not sentences: quote the matched span itself
            s0, s1 = start, end
        else:
            s0, s1 = self.sentence_at(start)
            if end > s1:
                s1 = end
        seg = self.doc.passage_for(s0, s1, anchor=start)
        return {
            "text": self.text[s0:s1].strip()[:600],
            "chunk_id": seg.chunk_id if seg else None,
            "chunk_index": seg.chunk_index if seg else None,
            "page_number": seg.page_number if seg else None,
        }


def _event_evidence(e: dict) -> dict[str, Any]:
    sp = e.get("source_passage") or {}
    return {"text": sp.get("sentence") or e.get("event_description", ""), "chunk_id": sp.get("chunk_id"),
            "chunk_index": sp.get("chunk_index"), "page_number": sp.get("page_number")}


def _chunk_index(chunk_id: str | None) -> int | None:
    m = re.search(r"__chunk_(\d+)$", chunk_id or "")
    return int(m.group(1)) if m else None


# ─── Header (JUDIS / SCR layout; absent in other layouts → nothing added) ─────

_HEADER_LIMIT = 2500
_COURT_HDR = re.compile(r"\b(?:IN\s+THE\s+)?(SUPREME\s+COURT\s+OF\s+INDIA|HIGH\s+COURT\s+OF\s+[A-Z][A-Z ]{2,40}?)(?=\s+(?:Page|AT|CIVIL|CRIMINAL|PETITIONER|APPELLANT|ORIGINAL)\b|\s*$|\s{2,}|\n)")
_PARTIES = re.compile(
    r"\b(?P<prole>PETITIONER|APPELLANT)S?\s*:\s*(?P<p>.+?)\s+[Vv](?:[Ss]|ersus|ERSUS)?\.?\s+(?P<rrole>RESPONDENT)S?\s*:\s*(?P<r>.+?)"
    r"\s+(?=DATE\s+OF\s+JUDG)", re.S,
)
_BENCH = re.compile(r"BENCH\s*:\s*(?P<b>.+?)\s+(?=CITATION\s*:|ACT\s*:|HEADNOTE\s*:|JUDGMENT\s*:|CITATOR)", re.S)
_JUDGE_MARK = re.compile(r"\(+\s*(C\.?\s?J|J)\s*\)")
_CITATOR = re.compile(r"CITATOR\s+INFO\s*:\s*(?P<c>.+?)\s+(?=ACT\s*:|HEADNOTE\s*:|JUDGMENT\s*:)", re.S)
_CITATOR_ROW = re.compile(r"\b(?P<code>[A-Z]{1,3})\s+(?P<cit>\d{4}\s+[A-Z]{2,4}\s*\d+)\s*(?:\(\d+\))?")
_BODY_START = re.compile(r"\bJUDGMENT\s*:", re.I)

# "The Judgment of the Court was delivered by CHANDRACHUD, C.J.:"
_AUTHOR = re.compile(
    r"(?i:(?:judg(?:e)?ment|opinion)\s+of\s+the\s+court\s+was\s+delivered\s+by)\s*:?\s*"
    r"(?:(?i:dr|mr)\.?\s+)?(?P<n>[A-Z][A-Za-z.'\- ]{0,40}?),?\s+(?P<r>C\.\s?J\.?|J\.)",
)
# Separate opinions: explicit markers only. Names are matched case-sensitively (capitalised words),
# so a lowercase run of the preceding sentence is never taken for a judge's name.
_DASH = r"[\-\u2013\u2014]"  # hyphen, en dash, em dash
_SEPARATE = [
    # "KHANNA, J. (dissenting)" / "KHANNA, J. — dissenting" / "Khanna J.–(Dissenting)"
    re.compile(r"(?<![A-Za-z])(?P<n>[A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){0,4}),?\s*J\.\s*"
               rf"(?:\(\s*|{_DASH}+\s*\(?\s*)"
               r"(?P<k>(?i:dissenting|concurring|partly\s+dissenting))\s*\)?"),
    # "KHANNA, J.: I have had the advantage of reading …" / "KHANNA, J. — I am unable to agree …"
    re.compile(
        rf"(?P<n>[A-Z][A-Z.'\- ]{{0,40}}),\s*J\.\s*(?::|{_DASH})*\s*I\s+(?P<open>have\s+had\s+the\s+(?:advantage|benefit|privilege)\s+of\s+"
        r"(?:reading|perusing)|regret(?:fully)?\s+(?:that\s+)?(?:I\s+)?(?:am\s+unable|cannot)|am\s+unable\s+to\s+(?:agree|concur)"
        r"|(?:respectfully\s+)?(?:dissent|differ)\b|respectfully\s+(?:dis)?agree)"
    ),
    re.compile(r"(?<![A-Za-z])(?P<n>[A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){0,4}),\s*J\.\s+(?i:delivered\s+(?:a|the\s+following))\s+"
               r"(?P<k>(?i:dissenting|separate|concurring))\s+(?i:judg(?:e)?ment|opinion)"),
]
# Words of an opinion HEADING that are not part of the judge's name ("MAJORITY OPINION. ANAND, J.").
_HEADING_WORDS = re.compile(
    r"^(?:.*?\b(?:majority|minority|dissenting|concurring|separate|lead)\s+(?:opinion|judg(?:e)?ment|view)\b\.?\s*"
    r"|(?:per|opinion|judg(?:e)?ment)\b\.?\s*)+",
    re.I,
)


def _judge_name(raw: str) -> tuple[str, str | None]:
    """The judge's name without heading words, and the opinion kind the heading states, if any."""
    m = _HEADING_WORDS.match(raw.strip())
    head = m.group(0) if m else ""
    kind = None
    if re.search(r"dissent", head, re.I):
        kind = "dissenting"
    elif re.search(r"concurr", head, re.I):
        kind = "concurring"
    elif re.search(r"majority|lead", head, re.I):
        kind = "lead"
    return _title(raw.strip()[len(head):]), kind


def _same_judge(a: str, b: str) -> bool:
    la = [w.lower() for w in re.findall(r"[A-Za-z]{2,}", a)]
    lb = [w.lower() for w in re.findall(r"[A-Za-z]{2,}", b)]
    if not la or not lb:
        return a.strip(" .").lower() == b.strip(" .").lower()
    return la[-1] == lb[-1]


def _opening_kind(opening: str | None) -> str:
    """'I am unable to agree' / 'I regret I cannot' / 'I respectfully dissent' open a dissent;
    'I respectfully agree' a concurrence; 'I have had the advantage of reading' says neither."""
    o = (opening or "").lower()
    if re.search(r"unable|cannot|dissent|differ|disagree", o):
        return "dissenting"
    if re.search(r"\bagree", o):
        return "concurring"
    return "separate"


_CAPS_AUTHOR = re.compile(
    r"(?<![A-Za-z])(?:DR\.\s+|MR\.\s+)?(?P<n>[A-Z]{3,}(?:[ .]+[A-Z][A-Z.]*)*),\s*(?P<r>C\.\s?J\.|J\.)\s*:?\s+(?=[A-Z][a-z]|I\s)"
)

# ─── Citations in the judgment body ───────────────────────────────────────────

_W = r"(?:[A-Z][\w.&'\-]*|of|and|the|&)"
_CASE_NAME = re.compile(rf"\b(?P<a>[A-Z][\w.&'\-]*(?:\s+{_W}){{0,6}})\s+v(?:s)?\.\s+(?P<b>[A-Z][\w.&'\-]*(?:\s+{_W}){{0,6}})")
_REPORTER = re.compile(
    r"AIR\s+\d{4}\s+[A-Z][A-Za-z]*\.?\s*\d+|\(\d{4}\)\s+\d+\s+SCC\s+\d+|\d{4}\s+\(\d+\)\s+SCC\s+\d+"
    r"|\[\d{4}\]\s+\d+\s+S\.?C\.?R\.?\s+\d+|\(\d{4}\)\s+\d+\s+S\.?C\.?R\.?\s+\d+|\d{4}\s+SCR\s+\(\d+\)\s+\d+"
)
_TRAIL = re.compile(r"(?:\s+(?:of|and|the|&))+$")
_UNDER = re.compile(
    r"\(?\s*[Uu]nder\s+(?P<p>Articles?\s+\d+[A-Z]?(?:\s+of\s+the\s+Constitution(?:\s+of\s+India)?)?"
    r"|Sections?\s+\d+[A-Z]?(?:\s+of\s+the\s+[A-Z][\w.\s]{2,40}?(?:Act|Code)(?:,\s*\d{4})?)?)"
)


_LEAD_WORDS = re.compile(r"^(?:(?:In|See|Also|Cf|Vide|Following|Reliance|Relying|Thus|Then|And|But|The\s+decision\s+in"
                         r"|In\s+the\s+case\s+of|Case\s+of)\b\.?\s+)+")


def _clean_party(s: str, side: str) -> str:
    """Trim a party name: leading connector words, and (on the second party) anything after a
    sentence-ending word ("Guyana. Reliance" -> "Guyana")."""
    s = s.strip()
    if side == "a":
        s = _LEAD_WORDS.sub("", s)
    else:
        words = s.split()
        for i, w in enumerate(words):
            if w.endswith(".") and len(w.rstrip(".")) > 3 and not re.fullmatch(r"(?:[A-Z]\.)+", w):
                s = " ".join(words[: i + 1]).rstrip(".")
                break
    return _TRAIL.sub("", s).strip(" ,;:")


def _norm_provision(p: str) -> str:
    p = " ".join(p.split()).strip(" ,.;:")
    p = p.lstrip("(")
    if p.count(")") > p.count("("):
        p = p.rstrip(")")
    if p.count("(") > p.count(")"):
        p += ")"
    p = re.sub(r"^Articles\b", "Article", p)
    p = re.sub(r"^Sections\b", "Section", p)
    return p


def _provision_key(p: str) -> str:
    # "Article 32 of the Constitution of India" and "Article 32" are the same node.
    m = re.match(r"(Article|Section)\s+(\d+[A-Z]?)", _norm_provision(p), re.I)
    return f"STAT:{m.group(1).lower()} {m.group(2).lower()}" if m else f"STAT:{_norm_provision(p).lower()}"


class _Builder:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}
        self.edges: list[dict] = []
        self._edge_keys: set[tuple] = set()

    def node(self, nid: str, ntype: str, label: str, **attrs: Any) -> str:
        if nid not in self.nodes:
            self.nodes[nid] = {"id": nid, "type": ntype, "label": label, **attrs}
        return nid

    def edge(self, src: str, dst: str, etype: str, basis: str, evidence: list[dict], **attrs: Any) -> None:
        key = (src, dst, etype)
        if key in self._edge_keys or src not in self.nodes or dst not in self.nodes:
            return
        self._edge_keys.add(key)
        self.edges.append({
            "id": f"{etype}:{src}>{dst}", "source": src, "target": dst, "type": etype,
            "label": attrs.pop("label", None) or EDGE_LABELS.get(etype, etype.lower()),
            "basis": basis, "evidence": [ev for ev in evidence if ev and ev.get("text")], **attrs,
        })


def build_case_graph(case_id: str, case_name: str, chunks: list[tuple[str, dict]], events: list[dict],
                     relations: list[dict]) -> dict[str, Any]:
    doc = stitch_passages(case_id, chunks)
    t = _Text(doc)
    text = doc.text
    head = text[:_HEADER_LIMIT]
    b = _Builder()
    notes: list[str] = []

    case = b.node(f"CASE:{case_id}", "case", case_name, role="this_case")

    # Court that decided the case (header).
    deciding: str | None = None
    m = _COURT_HDR.search(head)
    if m:
        deciding = b.node(f"COURT:{_title(m.group(1)).lower()}", "court", _title(m.group(1)))
        b.edge(deciding, case, "COURT_DECIDED_CASE", "document_header", [t.evidence(m.start(1), m.end(1), window=True)])
    else:
        notes.append("No court is named in a recognised header, so no court is linked as deciding the case.")

    # Parties (header).
    m = _PARTIES.search(head)
    if m:
        for role_key, grp in (("prole", "p"), ("rrole", "r")):
            name = _title(re.sub(r"\s*,\s*", ", ", m.group(grp)))
            role = m.group(role_key).lower()
            pid = b.node(f"PARTY:{name.lower()}", "party", name, role=role)
            b.edge(pid, case, "PARTY_INVOLVED_IN_CASE", "document_header",
                   [t.evidence(m.start(grp), m.end(grp), window=True)], label=f"{role} in")
    else:
        notes.append("Parties are not listed in a recognised header (PETITIONER / RESPONDENT).")

    # Bench (header): the last "BENCH:" block before the citation / headnote.
    judges: dict[str, str] = {}  # surname (lower) -> node id
    bench = list(_BENCH.finditer(head))
    if bench:
        bm = bench[-1]
        # JUDIS repeats the label ("BENCH: A BENCH: A B C"): the last list is the full bench.
        block = re.split(r"BENCH\s*:", bm.group("b"))[-1]
        pieces: list[tuple[str, str | None]] = []
        pos = 0
        for jm in _JUDGE_MARK.finditer(block):
            pieces.append((block[pos:jm.start()], jm.group(1).replace(".", "").replace(" ", "")))
            pos = jm.end()
        if block[pos:].strip():
            pieces.append((block[pos:], None))
        ev = t.evidence(bm.start("b"), bm.end("b"), window=True)
        # Without role markers the names are comma-separated ("KULDIP SINGH, A.S. ANAND"); a part that is
        # only initials belongs to the name before it ("CHANDRACHUD, Y.V.").
        names: list[tuple[str, str | None]] = []
        marked = any(role for _, role in pieces)  # "(J)" / "((CJ)" end each name: commas are inside names
        for raw, role in pieces:
            parts = [" ".join(raw.split()).strip(" ,;:")] if marked else [" ".join(p.split()).strip(" ;:") for p in raw.split(",")]
            merged: list[str] = []
            for p in parts:
                if not p:
                    continue
                if merged and re.fullmatch(r"(?:[A-Za-z]\.\s?)+", p):
                    merged[-1] = f"{merged[-1]}, {p}"
                else:
                    merged.append(p)
            names += [(n, role if i == len(merged) - 1 else None) for i, n in enumerate(merged)]
        for name, role in names:
            if not name or len(name) > 60:
                continue
            label = _title(name) + (" (Chief Justice)" if role == "CJ" else "")
            jid = b.node(f"JUDGE:{name.lower()}", "judge", label)
            for w in re.findall(r"[A-Za-z]{3,}", name):
                judges.setdefault(w.lower(), jid)
            b.edge(jid, case, "JUDGE_PARTICIPATED_IN", "document_header", [ev])
    else:
        notes.append("No bench is listed in a recognised header, so no judges are shown.")

    # Opinions: the judgment of the Court and any explicitly marked separate opinion.
    body_m = _BODY_START.search(text)
    body_start = body_m.end() if body_m else 0
    opinions: list[dict] = []
    am = _AUTHOR.search(text, body_start)
    if am:
        opinions.append({"author": _title(am.group("n")), "kind": "court", "start": am.start(),
                         "evidence": t.evidence(am.start(), am.end())})
    for pat in _SEPARATE:
        for sm in pat.finditer(text, body_start):
            name, _ = _judge_name(sm.group("n"))
            # The same heading matched by more than one pattern; a different judge nearby is a new opinion.
            if any(abs(o["start"] - sm.start()) < 200 and _same_judge(o["author"], name) for o in opinions):
                continue
            k = sm.groupdict().get("k")
            kind = (" ".join(k.split()) if k else _opening_kind(sm.groupdict().get("open"))).lower().replace(
                "partly ", "partly_")
            opinions.append({"author": name, "kind": kind, "start": sm.start(),
                             "evidence": t.evidence(sm.start(), sm.end())})
    # Opinion headings in capitals ("DR. ANAND, J." / "CHANDRACHUD, C.J.:" followed by the text): the
    # first is the lead opinion unless already found; a later heading by another judge starts a
    # separate opinion.
    for hm in _CAPS_AUTHOR.finditer(text, body_start):
        name, stated = _judge_name(hm.group("n"))
        if not name:
            continue
        last = name.split(",")[0].split()[-1].lower()
        if any(abs(o["start"] - hm.start()) < 20 or last in o["author"].lower() for o in opinions):
            continue
        kind = stated or ("lead" if not opinions else "separate")
        opinions.append({"author": name, "kind": kind, "start": hm.start(),
                         "evidence": t.evidence(hm.start(), hm.end())})
    opinions.sort(key=lambda o: o["start"])
    for i, o in enumerate(opinions):
        o["end"] = opinions[i + 1]["start"] if i + 1 < len(opinions) else len(text)
        words = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", o["author"])]
        jid = next((judges[w] for w in reversed(words) if w in judges), None) \
            or b.node(f"JUDGE:{o['author'].lower()}", "judge", o["author"])
        what = {"court": "the judgment of the Court", "lead": "the judgment (lead opinion)"}.get(
            o["kind"], f"a {o['kind'].replace('_', ' ')} opinion")
        b.edge(jid, case, "JUDGE_AUTHORED_OPINION", "stated_in_text", [o["evidence"]], label=f"wrote {what}",
               opinion_kind=o["kind"])
    separate = [o for o in opinions if o["kind"] not in ("court", "lead")]
    if opinions and not separate:
        notes.append(
            ("Single opinion: the judgment states it is the judgment of the Court" if opinions[0]["kind"] == "court"
             else f"One opinion heading found ({opinions[0]['author']})")
            + "; no separate, concurring or dissenting opinion markers were found.")
    elif separate:
        notes.append(f"{len(separate)} separate opinion(s) detected; events inside them are not attributed to the Court.")
    elif not opinions:
        notes.append("Authorship of the judgment is not stated in a recognised form; separate opinions cannot be "
                     "ruled out.")

    def opinion_of(pos: int) -> dict | None:
        for o in separate:
            if o["start"] <= pos < o["end"]:
                return o
        return None

    # Events and orders.
    event_opinion: dict[str, dict] = {}
    for e in events:
        ntype = "order" if e["event_type"] in ORDER_TYPES else "event"
        b.node(e["event_id"], ntype, e["event_label"], event_type=e["event_type"], date=e["event_date"],
               date_end=e.get("event_date_end"), date_precision=e["date_precision"],
               date_qualifier=e.get("date_qualifier"), narrative_scope=e["narrative_scope"],
               confidence=e["confidence"], description=e["event_description"], evidence=_event_evidence(e))
        op = opinion_of(e["doc_position"])
        if op:
            event_opinion[e["event_id"]] = {"author": op["author"], "kind": op["kind"]}
            b.nodes[e["event_id"]]["opinion"] = event_opinion[e["event_id"]]

    # Courts acting in orders: only when the order's own sentence names the court as actor.
    for e in events:
        hearing = e["event_type"] == "HEARING"
        if (e["event_type"] not in ORDER_TYPES and not hearing) or e["narrative_scope"] != "this_case":
            continue
        for court in attributed_courts(e):
            if court == THIS_BENCH or court.lower() == "this court":
                if e["event_id"] in event_opinion:
                    continue  # "we" in a separate opinion is that judge, not the Court
                cid = deciding or b.node("COURT:this court", "court", "This Court (the bench delivering this judgment)")
                label = f"{'heard' if hearing else 'issued'} (“we”, the bench delivering this judgment)"
            else:
                cid = b.node(f"COURT:{court.lower()}", "court", court)
                label = None
                if learned_judge_antecedent(e) == court:
                    label = f"{'heard' if hearing else 'issued'} (“the learned Judge”, named earlier in the same sentence)"
            att = (e.get("attribution") or {}).get("label")
            if att:  # e.g. an order the jailor's affidavit reports, not one the judgment itself narrates
                label = f"{label or ('heard' if hearing else 'issued')} ({att})"
            b.edge(cid, e["event_id"], "COURT_HELD_HEARING" if hearing else "COURT_ISSUED_ORDER",
                   "stated_in_quoted_document" if att else "stated_in_text", [_event_evidence(e)], label=label)
        # The judgment itself, dated in the header ("DATE OF JUDGMENT"): the header's court delivered it.
        if deciding and is_header_judgment(e) and not attributed_courts(e):
            b.edge(deciding, e["event_id"], "COURT_ISSUED_ORDER", "document_header", [_event_evidence(e)],
                   label="delivered (court and date of judgment from the header)")

    # Temporal relations between events.
    by_id = {e["event_id"]: e for e in events}
    for r in relations:
        s, d, rel = r["source"], r["target"], r["relation"]
        if rel == "AFTER":
            s, d, etype = d, s, "EVENT_PRECEDES_EVENT"
        elif rel == "BEFORE":
            etype = "EVENT_PRECEDES_EVENT"
        elif rel == "SIMULTANEOUS":
            etype = "EVENT_SAME_TIME_AS"
        elif rel == "DURING":
            etype = "EVENT_DURING"
        elif rel == "INCLUDES":
            s, d, etype = d, s, "EVENT_DURING"
        else:
            continue
        stated = r["basis"] == "textual_cue"
        if stated:
            ev = [{"text": r.get("evidence", ""), "chunk_id": r.get("evidence_chunk_id"),
                   "chunk_index": _chunk_index(r.get("evidence_chunk_id")), "page_number": None}]
        else:
            ev = [_event_evidence(by_id[x]) for x in (s, d) if x in by_id]
        b.edge(s, d, etype, "stated_in_text" if stated else "computed_from_dates", ev,
               cue=r.get("cue"), confidence=r.get("confidence"), reasoning=None if stated else r.get("evidence"))

    # Cases referred to in the body (not the header: the citation block names this case).
    own = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", case_name)}
    refs: dict[str, dict] = {}
    for cm in _CASE_NAME.finditer(text, body_start):
        a, bb = _clean_party(cm.group("a"), "a"), _clean_party(cm.group("b"), "b")
        if not a or not bb:
            continue
        name = f"{a} v. {bb}"
        words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", name)}
        if words and len(words & own) / len(words) > 0.6:
            continue  # this case's own name
        tail = text[cm.end():cm.end() + 80]
        cit = _REPORTER.search(tail)
        key = name.lower()
        if key not in refs:
            refs[key] = {"name": name, "citation": " ".join(cit.group(0).split()) if cit else None,
                         "evidence": t.evidence(cm.start(), cm.end())}
    for rm in _REPORTER.finditer(text, body_start):
        cit = " ".join(rm.group(0).split())
        if any(r["citation"] == cit for r in refs.values()):
            continue
        refs.setdefault(cit.lower(), {"name": cit, "citation": cit, "evidence": t.evidence(rm.start(), rm.end())})
    for r in refs.values():
        rid = b.node(f"CASE:ref:{r['name'].lower()}", "case", r["name"], role="cited_case", citation=r["citation"])
        b.edge(case, rid, "CASE_REFERENCES_CASE", "stated_in_text", [r["evidence"]], label="refers to")
    if not refs:
        notes.append("The judgment body cites no other case by name or law-report citation that the rules recognise.")

    # Later cases that referred to this one (the report's citator note — editorial, not the court).
    cm = _CITATOR.search(head)
    later = 0
    if cm:
        ev = t.evidence(cm.start("c"), cm.end("c"), window=True)
        for row in _CITATOR_ROW.finditer(cm.group("c")):
            treatment = _CITATOR_TREATMENT.get(row.group("code"))
            if not treatment:
                continue
            cit = " ".join(row.group("cit").split())
            lid = b.node(f"CASE:later:{cit.lower()}", "case", cit, role="later_case", citation=cit)
            b.edge(lid, case, "CASE_REFERENCES_CASE", "editorial_citator", [ev], label=treatment,
                   note="From the law report's citator note, not from the judgment: a later case that "
                        f"{treatment} this judgment.")
            later += 1

    # Provisions: what the petition was filed under, what the body discusses, what events name.
    for um in _UNDER.finditer(text, body_start, min(len(text), body_start + 600)):
        p = _norm_provision(um.group("p"))
        sid = b.node(_provision_key(p), "statute", p)
        b.edge(case, sid, "CASE_INVOKES_PROVISION", "stated_in_text", [t.evidence(um.start(), um.end())],
               label="filed under")
    counts: dict[str, list] = {}
    for s0, s1 in t.sents:
        if s0 < body_start:
            continue
        for p in extract_entities(text[s0:s1]).get("legal_provisions", []):
            if not re.match(r"(Article|Section)s?\s+\d", p):
                continue
            k = _provision_key(p)
            counts.setdefault(k, [p, 0, s0, s1])
            counts[k][1] += 1
    for k, (p, n, s0, s1) in sorted(counts.items(), key=lambda kv: -kv[1][1])[:8]:
        sid = b.node(k, "statute", _norm_provision(p))
        b.edge(case, sid, "CASE_INVOKES_PROVISION", "stated_in_text", [t.evidence(s0, s1)],
               label=f"discusses ({n} sentence{'s' if n != 1 else ''})", mentions=n)
    for e in events:
        for p in (e.get("entities") or {}).get("legal_provisions", []):
            if not re.match(r"(Article|Section)s?\s+\d", p):
                continue
            sid = b.node(_provision_key(p), "statute", _norm_provision(p))
            b.edge(e["event_id"], sid, "EVENT_MENTIONS_PROVISION", "stated_in_text", [_event_evidence(e)])

    edges_by_type: dict[str, int] = {}
    for ed in b.edges:
        edges_by_type[ed["type"]] = edges_by_type.get(ed["type"], 0) + 1
    return {
        "version": CASE_GRAPH_VERSION,
        "nodes": list(b.nodes.values()),
        "edges": b.edges,
        "opinions": [{k: v for k, v in o.items() if k != "end"} for o in opinions],
        "event_opinion": event_opinion,
        "references": {"cited_in_body": list(refs.values()), "later_cases_from_citator": later},
        "notes": notes,
        "stats": {"nodes": len(b.nodes), "edges": len(b.edges), "edges_by_type": edges_by_type},
    }
