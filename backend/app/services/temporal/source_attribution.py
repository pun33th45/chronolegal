"""Who states an event: the Court's own narrative, a document the judgment
quotes (an affidavit, a letter, an order), or a party's submission.

A judgment reports many statements it does not adopt. "Shorn of its formal
recitals, the affidavit reads thus: '2. That the petitioner was received on
25.3.67 …'" is the jailor's account, quoted; "Learned counsel for the State
contended that the detention was justified" is an argument, not a finding.
An event read from such a sentence keeps that attribution, so the timeline,
the case graph and the question engine can say "stated in an affidavit
quoted in the judgment" instead of "stated in the judgment".

Deterministic and conservative: only explicit markers are used
(an introducing phrase followed by an opening quote; "contended / submitted /
argued / alleged / denied that"). Text without such a marker is the Court's
narrative. No model and no guessing of speakers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# "the affidavit reads thus: "…", "the letter stated as follows: "…", "passed the following order: "…"
_QUOTE_INTRO = re.compile(
    r"\b(?P<what>(?:counter[- ]?)?affidavit|written\s+statement|statement|deposition|letter|report|reply"
    r"|representation|complaint|petition|application|order|judg(?:e)?ment|notice|memorandum|telegram|note)\b"
    r"[^\"“”.;]{0,120}?:\s*(?=[\"“])",
    re.I,
)
_OWN_VOICE = re.compile(r"\b(?:we|us|our)\b|\bthis\s+court\b", re.I)
_OPEN = {'"', "“"}
_CLOSE = {'"', "”"}

# "Learned counsel for the State contended that …", "The respondent denied that …"
_SPEAKER = (
    r"(?:(?:the\s+)?learned\s+(?:senior\s+)?(?:counsel|advocate)(?:\s+(?:for|appearing\s+for|on\s+behalf\s+of)\s+the\s+"
    r"(?:\w+\s+){0,3}?(?:petitioners?|respondents?|appellants?|state|accused|prosecution|complainants?|defence|union))?"
    r"|(?:the\s+)?(?:counsel|advocate)(?:\s+(?:for|appearing\s+for|on\s+behalf\s+of)\s+the\s+(?:\w+\s+){0,3}?"
    r"(?:petitioners?|respondents?|appellants?|state|accused|prosecution|complainants?|defence|union))?"
    r"|(?:the\s+)?(?:learned\s+)?(?:attorney|solicitor|advocate)[- ]general|(?:the\s+)?amicus(?:\s+curiae)?"
    r"|(?:shri|mr\.?|ms\.?|smt\.?)\s+[A-Z][\w.]*(?:\s+[A-Z][\w.]*){0,3}"
    r"|the\s+(?:petitioners?|respondents?|appellants?|state(?:\s+of\s+\w+)?|prosecution|defence|accused|complainants?"
    r"|plaintiffs?|defendants?|applicants?))"
)
_SUBMISSION = re.compile(
    rf"(?P<who>{_SPEAKER})\s*(?:,[^,.;]{{0,80}},\s*)?(?:has\s+|had\s+|have\s+|also\s+|further\s+|strenuously\s+|vehemently\s+)?"
    # Pure speech verbs report an argument whatever follows; the others ("submitted an application",
    # "claimed compensation", "denied bail") report one only when followed by "that" or ":".
    r"(?P<verb>contended|contends|argued|argues|urged|urges|canvassed"
    r"|(?:submitted|submits|alleged|alleges|averred|avers|pleaded|pleads|maintained|maintains|claimed|claims"
    r"|asserted|asserts|denied|denies|disputed|disputes)"
    r"(?=\s+(?:before\s+(?:us|this\s+court|the\s+\w+\s+court)\s+|on\s+behalf\s+of\s+[^,.;]{1,60}\s+)?(?:that\b|:)))\b",
    re.I,
)
_IMPERSONAL = re.compile(
    r"\bit\s+(?:was|is|has\s+been|had\s+been)\s+(?:also\s+|further\s+)?"
    r"(?P<verb>contended|submitted|argued|urged|alleged|averred|pleaded|canvassed|asserted|denied)\b"
    r"|\b(?P<acc>according\s+to\s+the\s+(?:petitioners?|respondents?|appellants?|prosecution|defence|state|accused))\b"
    r"|\b(?P<case>(?:it\s+is|it\s+was)\s+the\s+case\s+of\s+the\s+(?:petitioners?|respondents?|appellants?|prosecution|"
    r"defence|state))\b",
    re.I,
)
# "which, according to paragraph 3 of the affidavit, was sent …": the Court reporting a document's account.
_PER_DOCUMENT = re.compile(
    r"\b(?:according\s+to|as\s+per|as\s+stated\s+in|as\s+averred\s+in)\s+(?:paragraph|para\.?)?\s*(?:\d+\s+of\s+)?"
    r"the\s+(?P<doc>(?:counter[- ]?)?affidavit|written\s+statement|letter|report|return|reply|complaint|FIR)\b",
    re.I,
)
# "The affidavit was filed by Shri Alakh Deo Singh, Jailor" / "Shri Alakh Deo Singh, Jailor, … filed an affidavit"
_DEPONENT = re.compile(
    r"(?P<n>(?:Shri|Sri|Mr\.?|Smt\.?|Ms\.?)\s+[A-Z][\w.]*(?:\s+[A-Z][\w.]*){0,3})\s*,\s*(?P<r>[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
    r"[^.]{0,80}?\bfiled\s+(?:an?\s+|the\s+|his\s+|her\s+)?(?:counter[- ]?)?affidavit"
)

ATTRIBUTION_LABELS = {
    "quoted_document": "stated in a document quoted in the judgment",
    "party_submission": "a party's submission, as reported in the judgment",
    "party_denial": "a party's denial, as reported in the judgment",
}


@dataclass
class QuotedSpan:
    start: int  # first character inside the opening quote
    end: int  # position of the closing quote
    document: str  # "affidavit", "letter", "order" …
    by: str | None  # who made the document, when the text names them


def _scan_quote(text: str, open_at: int, limit: int = 12000) -> int | None:
    """Position of the quote that closes the one opened at ``open_at``; nested quotes are tracked.
    An opening quote follows whitespace / "(" / ":" and precedes a non-space; a closing quote
    follows a non-space. None if it never closes within ``limit`` characters."""
    depth = 0
    i = open_at
    end = min(len(text), open_at + limit)
    while i < end:
        ch = text[i]
        if ch in _OPEN | _CLOSE:
            prev = text[i - 1] if i > 0 else " "
            nxt = text[i + 1] if i + 1 < len(text) else " "
            opening = ch == "“" or (ch == '"' and (prev.isspace() or prev in "(:[—–-") and not nxt.isspace())
            if opening:
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    return None


def _deponent(text: str, intro_start: int) -> str | None:
    window = text[max(0, intro_start - 400):intro_start]
    found = list(_DEPONENT.finditer(window))
    if not found:
        return None
    m = found[-1]
    return f"{m.group('n')}, {m.group('r')}"


def quoted_spans(text: str) -> list[QuotedSpan]:
    """Outermost quoted documents in the text, in order."""
    spans: list[QuotedSpan] = []
    pos = 0
    while True:
        m = _QUOTE_INTRO.search(text, pos)
        if not m:
            break
        q = m.end()
        close = _scan_quote(text, q)
        if close is None:
            pos = m.end()
            continue
        what = " ".join(m.group("what").lower().split())
        lead = text[max(0, m.start() - 80):m.start()]
        if what in ("order", "judgment", "judgement") and _OWN_VOICE.search(lead):
            # "we passed the following order: …" quotes the Court's own order: its narrative.
            pos = close + 1
            continue
        by = _deponent(text, m.start()) if "affidavit" in what else None
        spans.append(QuotedSpan(q + 1, close, what, by))
        pos = close + 1
    return spans


def submission_in_sentence(sentence: str, offset: int) -> dict | None:
    """A party's submission or denial that governs the text at ``offset`` (an index into
    ``sentence``): the marker must come before it in the same sentence."""
    best = None
    for m in _SUBMISSION.finditer(sentence):
        if m.end() <= offset:
            best = ("named", m)
    for m in _IMPERSONAL.finditer(sentence):
        if m.end() <= offset and (best is None or m.start() > best[1].start()):
            best = ("impersonal", m)
    if best is None:
        return None
    kind, m = best
    verb = (m.groupdict().get("verb") or "").lower()
    denial = verb.startswith(("deni", "disput"))
    if kind == "named":
        who = " ".join(m.group("who").split())
    elif m.groupdict().get("acc"):
        who = re.sub(r"(?i)^according\s+to\s+", "", " ".join(m.group("acc").split()))
    elif m.groupdict().get("case"):
        who = re.sub(r"(?i)^it\s+(?:is|was)\s+the\s+case\s+of\s+", "", " ".join(m.group("case").split()))
    else:
        who = None
    return {
        "kind": "party_denial" if denial else "party_submission",
        "by": who,
        "marker": " ".join(m.group(0).split()),
    }


def attribute(text: str, spans: list[QuotedSpan], position: int, sentence: str, sentence_start: int) -> dict | None:
    """Attribution of the event whose trigger is at global ``position``; None = the Court's narrative."""
    for s in spans:
        if s.start <= position < s.end:
            out = {"kind": "quoted_document", "document": s.document, "by": s.by,
                   "marker": f"quoted {s.document}" + (f" of {s.by}" if s.by else "")}
            out["label"] = (f"stated in the {s.document} of {s.by}, quoted in the judgment" if s.by
                            else f"stated in a {s.document} quoted in the judgment")
            return out
    offset = position - sentence_start
    per_doc = [m for m in _PER_DOCUMENT.finditer(sentence) if m.end() <= offset]
    if per_doc:
        m = per_doc[-1]
        doc = " ".join(m.group("doc").lower().split())
        # The deponent of the last quoted affidavit before this point, if the judgment named one.
        by = next((s.by for s in reversed(spans) if s.end <= position and s.document == doc and s.by), None)
        return {"kind": "quoted_document", "document": doc, "by": by, "marker": " ".join(m.group(0).split()),
                "label": f"according to the {doc}" + (f" of {by}" if by else "") + ", as the judgment reports it"}
    sub = submission_in_sentence(sentence, offset)
    if sub:
        sub["label"] = (f"{ATTRIBUTION_LABELS[sub['kind']]}" + (f" ({sub['by']})" if sub.get("by") else ""))
        return sub
    return None
