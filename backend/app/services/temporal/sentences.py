"""Sentence splitting for Indian judgment text.

Judgments are full of abbreviations that end in a period ("No.", "Art.",
"Vs.", "Cr.P.C.", "J.", initials such as "D.K. Basu") and numbered
references ("16.10.82", "Section 41(1)(b)."). A naive split on ". " breaks
these into fragments, which then lose their trigger verb or their date.

Pure functions, no I/O. Returns character spans so callers can map a
sentence back to the exact source text.
"""

from __future__ import annotations

import re

_ABBREVIATIONS = {
    "no", "nos", "art", "arts", "vs", "v", "sec", "secs", "s", "ss", "cl", "cls",
    "para", "paras", "pp", "p", "vol", "ed", "eds", "mr", "mrs", "ms", "dr", "sh",
    "smt", "shri", "sri", "st", "j", "jj", "cj", "c", "hon", "ltd", "co", "corp",
    "inc", "govt", "dept", "ors", "anr", "etc", "viz", "i.e", "e.g", "cf", "ibid",
    "supp", "crl", "cri", "crim", "civ", "rs", "sl", "ch", "regn", "reg", "addl",
    "asstt", "dy", "supdt", "insp", "const", "hc", "sc", "u", "w.p", "s.l.p",
    "a.i.r", "scc", "scr", "cr.p.c", "i.p.c", "ipc", "crpc", "no.of", "fig",
    "approx", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept",
    "oct", "nov", "dec", "nr", "ex", "exh", "annex",
}

# Candidate boundary: sentence punctuation, optional closing quote/bracket,
# whitespace, then something that can start a sentence.
_BOUNDARY = re.compile(r"([.!?])([\"'”’)\]]*)\s+(?=[\"'“‘(\[]?[A-Z0-9])")


def _is_abbreviation(text: str, dot_index: int) -> bool:
    """True if the period at dot_index ends an abbreviation or initial."""
    start = dot_index
    while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "."):
        start -= 1
    word = text[start:dot_index].lower()
    if not word:
        return False
    if word in _ABBREVIATIONS or word.rstrip(".") in _ABBREVIATIONS:
        return True
    # Single letters / initials ("D.K.", "A.") and dotted acronyms ("U.P.").
    if len(word.replace(".", "")) <= 1:
        return True
    if "." in word and all(len(p) <= 2 for p in word.split(".") if p):
        return True
    # A number followed by a period inside a reference ("Rule 5. of") is
    # rare; a period after a bare number usually ends a paragraph number
    # ("3. The petitioner ...") — treat as a boundary only if long text follows.
    return False


def split_sentences(text: str) -> list[tuple[int, int]]:
    """(start, end) character spans of the sentences in ``text``.

    Spans cover the original text (whitespace between sentences excluded);
    the concatenation of all spans plus gaps reproduces ``text``."""
    spans: list[tuple[int, int]] = []
    start = 0
    n = len(text)
    # Skip leading whitespace.
    while start < n and text[start].isspace():
        start += 1
    for m in _BOUNDARY.finditer(text):
        punct_index = m.start(1)
        end = m.end(2)
        if m.group(1) == "." and _is_abbreviation(text, punct_index):
            continue
        # Paragraph numbers "12." at the very start of a sentence are not a
        # sentence of their own.
        candidate = text[start:end].strip()
        if re.fullmatch(r"\(?\d{1,3}[.)]", candidate):
            continue
        if end > start:
            spans.append((start, end))
        start = m.end()
    if start < n:
        tail_end = n
        while tail_end > start and text[tail_end - 1].isspace():
            tail_end -= 1
        if tail_end > start:
            spans.append((start, tail_end))
    return spans


def sentences(text: str) -> list[str]:
    return [text[s:e] for s, e in split_sentences(text)]
