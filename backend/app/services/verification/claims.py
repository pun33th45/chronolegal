"""Claim extraction from a generated legal answer.

The answer is markdown with inline citation markers ("... in 1996 [2].").
Each sentence (or bullet item) that states something about the case is a
claim; its [n] markers are recorded as the passages it cites and removed
from the claim text. Sentences joined by ";" are split when both halves
are substantial. Not claims: headings, questions, meta statements about
the documents or the answer itself, and disclaimers.

Markdown tables: the header row and the |---| delimiter row are not claims.
Each data row is one claim (cells joined: "3 June 1968: The petitioner was
acquitted …"), block "table_row", with a span covering the row's content
inside the outer pipes, so correcting the answer keeps the table valid.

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

# "X does not state/provide ..." is about the sources only when X is the
# sources (or the judgment/Court speaking in them). "Article 21 does not
# provide a remedy" is a legal claim and must be verified (P1-7).
_SOURCE_SUBJECT = re.compile(
    r"\b(?:judgments?|passages?|sources?|documents?|context|record|excerpts?|materials?|text|extracts?"
    r"|court|bench|judges?|opinion|order|affidavit|corpus|evidence)\b",
    re.I,
)


def _is_absence(text: str) -> bool:
    m = _NOT_STATED.search(text)
    if m is None:
        return False
    if not re.match(r"do(?:es)?\s", m.group(0), re.I):
        return True  # "is not stated", "not mentioned in the", "no information is given"
    return bool(_SOURCE_SUBJECT.search(text[: m.start()]))


# GFM table delimiter row: "|---|:---:|" / "--- | ---".
_TABLE_DELIM = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")


@dataclass
class Claim:
    claim_id: str
    text: str  # citation markers removed
    start: int  # span in the original answer (incl. markers)
    end: int
    cited_documents: list[int] = field(default_factory=list)
    kind: str = "factual"  # factual | absence (the answer says the sources do not state X)
    block: str = "text"  # text | table_row (one claim per data row; span = the row's cell content)

    def to_dict(self) -> dict:
        return asdict(self)


def _table_lines(lines: list[str]) -> dict[int, str]:
    """Line index -> "header" | "delimiter" | "row" for every line that is
    part of a GFM table (a header line containing "|", a delimiter row, and
    the consecutive "|" lines after it)."""
    roles: dict[int, str] = {}
    i = 0
    while i < len(lines):
        if i > 0 and "|" in lines[i - 1] and _TABLE_DELIM.match(lines[i]) and i - 1 not in roles:
            roles[i - 1], roles[i] = "header", "delimiter"
            j = i + 1
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                roles[j] = "row"
                j += 1
            i = j
        else:
            i += 1
    return roles


def _row_claim(line: str, line_start: int) -> tuple[str, int, int, list[int]] | None:
    """A table data row as one claim: its cells joined into a sentence
    ("25 March 1967: Rudul Sah was received …"), and the span of the row's
    content between the outer pipes (so a correction never touches them)."""
    left = len(line) - len(line.lstrip())
    if line[left:left + 1] == "|":
        left += 1
    body = line.rstrip("\r\n")
    right = len(body.rstrip())
    if right > left and body[right - 1] == "|":
        right -= 1
    cells = [c.strip() for c in line[left:right].split("|")]
    cited = _citations(line[left:right])
    words = [_strip_markup(_CITE.sub("", c)).strip(" ;") for c in cells]
    words = [w for w in words if w and not re.fullmatch(r"[-–—]+", w)]
    if not words:
        return None
    text = words[0] + (": " + " ".join(words[1:]) if len(words) > 1 else "")
    # Keep the span tight around the content (no edge whitespace).
    while left < right and line[left].isspace():
        left += 1
    while right > left and line[right - 1].isspace():
        right -= 1
    return text, line_start + left, line_start + right, cited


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
    lines = (answer or "").splitlines(keepends=True)
    table = _table_lines(lines)
    for idx, line in enumerate(lines):
        stripped = line.strip()
        line_start = offset
        offset += len(line)
        role = table.get(idx)
        if role in ("header", "delimiter"):
            continue  # column titles and the |---| row are layout, not statements
        if role == "row":
            row = _row_claim(line, line_start)
            if row is None:
                continue
            text, start, end, cited = row
            if len(text.split()) < 4 or (_META.match(text) and not cited):
                continue
            claims.append(Claim(
                claim_id=f"C{len(claims) + 1}", text=text, start=start, end=end, cited_documents=cited,
                kind="absence" if _is_absence(text) else "factual", block="table_row",
            ))
            continue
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
                kind = "absence" if _is_absence(text) else "factual"
                claims.append(Claim(
                    claim_id=f"C{len(claims) + 1}", text=text,
                    start=line_start + s + ps, end=line_start + s + pe,
                    cited_documents=cited, kind=kind,
                ))
    # Markers that close a whole bullet/paragraph apply to its last claim only;
    # a claim with no marker inherits nothing (uncited claims are reported).
    return claims
