"""Judgment (decision) date from a judgment's own text.

The AI entity extractor returns every date it notices, and the upload
pipeline used to store the first one — for D.K. Basu that was 26 August 1986,
the date of the letter that started the case, not 18 December 1996 when the
judgment was delivered. Court documents state the decision date in a few
fixed places, so those are read first, in order of reliability:

1. ``header``    — "DATE OF JUDGMENT: 18/12/1996" (JUDIS / SCI copies)
2. ``decided_on`` — "Decided on", "Date of decision", "Pronounced on", …
3. ``signature`` — "New Delhi; July 2, 2014" under the judges' signatures
4. ``ner_first_date`` — fallback: the first date the entity extractor found

Pure functions, no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from dateutil import parser as date_parser

_MONTHS = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
_NUMERIC = r"\d{1,2}[/.\-]\d{1,2}[/.\-](?:\d{4}|\d{2})"
_DAY_MONTH_YEAR = rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTHS},?\s+\d{{4}}"
_MONTH_DAY_YEAR = rf"{_MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}"
_ANY_DATE = rf"(?:{_NUMERIC}|{_DAY_MONTH_YEAR}|{_MONTH_DAY_YEAR})"

_HEADER = re.compile(
    rf"DATE\s+OF\s+(?:THE\s+)?(?:JUDGE?MENT|DECISION|ORDER)\s*[:\-]?\s*({_ANY_DATE})",
    re.I,
)
_DECIDED_ON = re.compile(
    rf"(?:Decided\s+on|Date\s+of\s+decision|Pronounced\s+on|"
    rf"Judge?ment\s+(?:delivered|pronounced)\s+on)\s*[:\-]?\s*({_ANY_DATE})",
    re.I,
)
_SIGNATURE = re.compile(rf"New\s+Delhi\s*[;,.:\-]?\s*(?:dated\s*)?({_ANY_DATE})", re.I)
_SIGNATURE_WINDOW = 4000  # the signature block sits at the end of the judgment

_EARLIEST = date(1947, 1, 1)


@dataclass(frozen=True)
class JudgmentDate:
    value: date
    raw: str
    source: str


def _parse(raw: str) -> date | None:
    raw = " ".join(raw.split())
    try:
        parsed = date_parser.parse(
            raw, dayfirst=bool(re.fullmatch(_NUMERIC, raw)), fuzzy=True
        ).date()
    except (ValueError, OverflowError):
        return None
    if parsed.year < 100:  # "18/12/96"
        return None
    return parsed if _EARLIEST <= parsed <= date.today() else None


def _first(pattern: re.Pattern[str], text: str, source: str) -> JudgmentDate | None:
    for match in pattern.finditer(text):
        parsed = _parse(match.group(1))
        if parsed:
            return JudgmentDate(parsed, " ".join(match.group(1).split()), source)
    return None


def extract_judgment_date(
    text: str, ner_dates: list[str] | None = None
) -> JudgmentDate | None:
    """Best available decision date, or None if nothing parseable was found."""
    text = text or ""
    found = _first(_HEADER, text, "header") or _first(_DECIDED_ON, text, "decided_on")
    if found:
        return found
    tail = text[-_SIGNATURE_WINDOW:]
    signatures = [m for m in _SIGNATURE.finditer(tail) if _parse(m.group(1))]
    if signatures:
        last = signatures[-1]  # the final signature block, not a quoted earlier date
        return JudgmentDate(
            _parse(last.group(1)), " ".join(last.group(1).split()), "signature"
        )
    for raw in ner_dates or []:
        parsed = _parse(raw)
        if parsed:
            return JudgmentDate(parsed, raw.strip(), "ner_first_date")
    return None
