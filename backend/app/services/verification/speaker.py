"""Whose words support a claim: the Court, a separate (e.g. dissenting) opinion, or a party.

An NLI model scores whether a passage *entails* a claim; it does not know who is
speaking. "Khanna J. (dissenting): … the State has got no power to deprive a person of
his life or liberty without the authority of law" entails "the State has no power …"
with high confidence, but it is not the holding of the Court. "Learned counsel for the
State contended that the detention was lawful" is an argument, not a finding.

This module labels, deterministically and from explicit markers only:

* the **claim's speaker** - what the claim says it reports: the Court ("the Court
  held / found / directed …", "it was held"), a dissent ("in his dissent", "the
  dissenting opinion"), or a party ("counsel contended", "the petitioner argued").
  A claim that names no speaker is ``None``.
* the **evidence speaker** of a window of a retrieved passage:
    - ``"dissent"`` (or another separate opinion) when an opinion marker before the
      window, in the same passage, opens a separate opinion ("KHANNA, J. (dissenting)",
      "Y, J. - I am unable to agree"), or the window itself is introduced by one;
    - ``"party"`` when the sentence that carries the claim's content is a reported
      submission ("Learned counsel … contended that …", "according to the petitioner");
    - ``"unknown"`` when the passage has no opinion marker but another retrieved passage
      of the same judgment does: the judgment has more than one opinion and this passage
      cannot be placed in one of them;
    - ``"court"`` otherwise.

The verifier uses these labels so that a dissent never supports "the Court held", a
party's argument is never treated as a finding, and support whose opinion is unknown
is shown as uncertain. It uses no model and does not guess speakers.
"""

from __future__ import annotations

import re

from app.services.temporal.case_graph import _AUTHOR, _SEPARATE, _opening_kind
from app.services.temporal.sentences import split_sentences
from app.services.temporal.source_attribution import submission_in_sentence

COURT = "court"
DISSENT = "dissent"
PARTY = "party"
UNKNOWN = "unknown"

_COURT_CLAIM = re.compile(
    r"\b(?:the\s+)?(?:(?:hon'?ble\s+)?supreme\s+court|high\s+court|apex\s+court|court|bench|majority|judgment)"
    r"(?:\s+in\s+[A-Z][^,]{0,80}?)?\s+(?:has\s+|had\s+|have\s+)?(?:also\s+|further\s+|clearly\s+|expressly\s+|unanimously\s+)?"
    r"(?:held|holds|ruled|rules|found|finds|decided|decides|concluded|concludes|declared|declares|directed|directs"
    r"|ordered|orders|laid\s+down|lays\s+down|observed|observes|recognised|recognized|recognises|recognizes"
    r"|affirmed|affirms|rejected|rejects|accepted|accepts|answered)\b"
    r"|\bit\s+(?:was|has\s+been|is)\s+(?:held|ruled|declared|laid\s+down)\b"
    r"|\b(?:the\s+)?court'?s\s+(?:holding|ruling|finding|conclusion|decision|direction)\b"
    r"|\baccording\s+to\s+the\s+(?:supreme\s+|high\s+)?court\b",
    re.I,
)
_DISSENT_CLAIM = re.compile(
    r"\bdissent\w*\b|\bminority\s+(?:opinion|view|judg(?:e)?ment)\b|\bseparate\s+opinion\b|\bconcurring\s+opinion\b",
    re.I,
)
_PARTY_CLAIM = re.compile(
    r"\b(?:counsel|advocate|amicus|petitioners?|respondents?|appellants?|prosecution|defence|defense|state|accused"
    r"|attorney[- ]general|solicitor[- ]general|complainants?)\s+(?:had\s+|has\s+|have\s+)?(?:also\s+|further\s+)?"
    r"(?:contended|contends|argued|argues|urged|urges|canvassed"
    r"|(?:submitted|submits|alleged|alleges|claimed|claims|pleaded|pleads|maintained|maintains|averred|avers"
    r"|asserted|asserts)(?=\s+(?:that\b|:)))\b"
    r"|\bit\s+was\s+(?:contended|argued|submitted|urged|alleged)\b|\baccording\s+to\s+the\s+"
    r"(?:petitioners?|respondents?|appellants?|prosecution|defence|state)\b",
    re.I,
)
_WORD = re.compile(r"[a-z]{4,}")
# Words of the claim's framing, not its content ("The Court held that …").
_NON_CONTENT = {"court", "held", "holds", "that", "this", "with", "from", "found", "finds", "ruled", "judgment",
                "supreme", "high", "bench", "majority", "said", "says", "observed", "decided", "directed"}


def claim_speaker(claim: str) -> str | None:
    """Whom the claim reports: ``"dissent"``, ``"party"``, ``"court"`` or None (no speaker named)."""
    if _DISSENT_CLAIM.search(claim):
        return DISSENT
    if _PARTY_CLAIM.search(claim):
        return PARTY
    if _COURT_CLAIM.search(claim):
        return COURT
    return None


def _opinion_markers(text: str) -> list[tuple[int, str, str | None]]:
    """(position, kind, author) of each explicit opinion marker in the text, in order."""
    out: list[tuple[int, str, str | None]] = []
    for m in _AUTHOR.finditer(text):
        out.append((m.start(), "court", " ".join(m.group("n").split())))
    for pat in _SEPARATE:
        for m in pat.finditer(text):
            k = m.groupdict().get("k")
            kind = " ".join(k.split()).lower() if k else _opening_kind(m.groupdict().get("open"))
            out.append((m.start(), kind, " ".join(m.group("n").split())))
    out.sort(key=lambda x: x[0])
    return out


def has_separate_opinion(text: str) -> bool:
    return any(kind != "court" for _, kind, _ in _opinion_markers(text))


def _best_sentence(window: str, claim: str) -> tuple[str, int]:
    """The window's sentence sharing most content words with the claim, and its offset."""
    ctoks = set(_WORD.findall(claim.lower()))
    spans = split_sentences(window) or [(0, len(window))]
    best = max(spans, key=lambda s: (len(ctoks & set(_WORD.findall(window[s[0]:s[1]].lower()))), -s[0]))
    return window[best[0]:best[1]], best[0]


def evidence_speaker(passage_text: str, window: str, claim: str, case_has_separate: bool) -> dict:
    """Who speaks in ``window`` (a span of ``passage_text``) where it carries the claim's content."""
    sentence, s_off = _best_sentence(window, claim)
    at = passage_text.find(window[:80])
    at = at if at >= 0 else 0
    # Where the claim's content starts in that sentence: a heading can share the sentence
    # ("… delivered by RAY, C.J.: The State has got no power …").
    words = set(_WORD.findall(claim.lower())) - _NON_CONTENT
    hits = [m.start() for m in _WORD.finditer(sentence.lower()) if m.group(0) in words]
    content_at = at + s_off + (min(hits) if hits else 0)
    markers = [m for m in _opinion_markers(passage_text) if m[0] <= content_at]
    if markers:
        pos, kind, author = markers[-1]
        if kind != "court":
            return {"speaker": DISSENT, "opinion_kind": kind, "author": author,
                    "note": f"this text is in {author}, J.'s {kind.replace('_', ' ')} opinion, not the judgment of the Court"}
    sub = submission_in_sentence(sentence, len(sentence))
    if sub:
        who = f" ({sub['by']})" if sub.get("by") else ""
        what = "denial" if sub["kind"] == "party_denial" else "submission"
        return {"speaker": PARTY, "by": sub.get("by"), "marker": sub.get("marker"),
                "note": f"this sentence reports a party's {what}{who}, not a finding of the Court"}
    if markers:
        return {"speaker": COURT, "note": None}
    if case_has_separate:
        return {"speaker": UNKNOWN,
                "note": "this judgment has more than one opinion, and the passage does not show which opinion it "
                        "belongs to"}
    return {"speaker": COURT, "note": None}


def compatible(claim_sp: str | None, evidence_sp: str) -> bool:
    """Can evidence spoken by ``evidence_sp`` support a claim attributed to ``claim_sp``?
    ``unknown`` evidence is compatible but uncertain (the caller marks it)."""
    if claim_sp is None or evidence_sp == UNKNOWN:
        return True
    return claim_sp == evidence_sp
