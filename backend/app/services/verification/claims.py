"""Claim extraction from a generated legal answer.

The answer is markdown with inline citation markers ("... in 1996 [2].").
Each sentence (or bullet item) that states something about the case is a
claim; its [n] markers are recorded as the passages it cites and removed
from the claim text. Sentences joined by ";" are split when both halves
are substantial. Not claims: headings, questions, meta statements about
the documents or the answer itself, and disclaimers.

Every claim keeps its character span in the original answer so the answer
can be corrected in place.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from app.services.temporal.sentences import split_sentences

# "[1]", "[1, 2]" and the "【1】" form some models (e.g. gpt-oss) emit.
_CITE = re.compile(r"\s*[\[【](\d{1,2}(?:\s*[,，]\s*\d{1,2})*)[\]】]")
_HEADING = re.compile(r"^\s*(?:#{1,6}\s|\*\*[^*]+\*\*\s*:?\s*$|[A-Z][^.!?]{0,60}:\s*$)")
_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_META = re.compile(
    r"^(?:based\s+on|according\s+to\s+the\s+(?:provided|retrieved|available)|the\s+(?:provided|retrieved|available)\s+"
    r"(?:documents?|passages?|context|sources?)|i\s+(?:could\s*n[o']t|cannot|can't|am\s+unable)|there\s+is\s+(?:no|not\s+enough|insufficient)"
    r"|the\s+uploaded\s+legal\s+corpus|note\s*:|disclaimer|this\s+(?:answer|response|summary)\s+is|in\s+summary,?\s*$"
    r"|please\s+consult|this\s+is\s+not\s+legal\s+advice|here\s+(?:is|are)\s+|the\s+following\b|below\s+(?:is|are))",
    re.I,
)
_NOT_STATED = re.compile(
    r"\b(?:do(?:es)?\s+not\s+(?:state|mention|specify|say|contain|provide|indicate)|is\s+not\s+(?:stated|mentioned|specified)"
    r"|not\s+(?:stated|mentioned|specified)\s+in\s+the|no\s+(?:information|mention|evidence)\s+(?:is|was)\s+(?:given|provided|available))\b",
    re.I,
)


@dataclass
class Claim:
    claim_id: str
    text: str  # citation markers removed
    start: int  # span in the original answer (incl. markers)
    end: int
    cited_documents: list[int] = field(default_factory=list)
    kind: str = "factual"  # factual | absence (the answer says the sources do not state X)

    def to_dict(self) -> dict:
        return asdict(self)


def _strip_markup(text: str) -> str:
    text = re.sub(r"\*\*|__|`", "", text)
    text = _BULLET.sub("", text)
    return " ".join(text.split()).strip()


def _citations(text: str) -> list[int]:
    nums: list[int] = []
    for grp in _CITE.findall(text):
        for n in re.split(r"[,，]", grp):
            v = int(n.strip())
            if v not in nums:
                nums.append(v)
    return nums


def extract_claims(answer: str) -> list[Claim]:
    claims: list[Claim] = []
    offset = 0
    for line in (answer or "").splitlines(keepends=True):
        stripped = line.strip()
        line_start = offset
        offset += len(line)
        if not stripped or _HEADING.match(stripped) or set(stripped) <= set("-*_|: "):
            continue
        for s, e in split_sentences(line):
            raw = line[s:e]
            # A citation marker after the full stop belongs to this sentence.
            tail = _CITE.match(line, e)
            if tail:
                e = tail.end()
                raw = line[s:e]
            pieces = [(0, len(raw))]
            if ";" in raw:
                cut = raw.index(";")
                left, right = _strip_markup(_CITE.sub("", raw[:cut])), _strip_markup(_CITE.sub("", raw[cut + 1:]))
                if len(left.split()) >= 5 and len(right.split()) >= 5:
                    pieces = [(0, cut + 1), (cut + 1, len(raw))]
            for ps, pe in pieces:
                part = raw[ps:pe]
                cited = _citations(part)
                text = _strip_markup(_CITE.sub("", part)).strip(" ;")
                if part.strip().endswith("?") or len(text.split()) < 4:
                    continue
                if _META.match(text) and not cited:
                    continue
                kind = "absence" if _NOT_STATED.search(text) else "factual"
                claims.append(Claim(
                    claim_id=f"C{len(claims) + 1}", text=text,
                    start=line_start + s + ps, end=line_start + s + pe,
                    cited_documents=cited, kind=kind,
                ))
    # Markers that close a whole bullet/paragraph apply to its last claim only;
    # a claim with no marker inherits nothing (uncited claims are reported).
    return claims
