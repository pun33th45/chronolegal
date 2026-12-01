"""Temporal expression recognition and normalisation.

Finds the temporal expressions in a sentence and normalises each to an
interval with an explicit precision:

    "June 3, 1968"            -> 1968-06-03            precision=day
    "9.2.1987" / "16.10.82"   -> 1987-02-09 / 1982-10-16 (day-first, Indian usage)
    "first week of August 1983" -> 1983-08 (month, qualifier=approximate)
    "July, 1986"              -> 1986-07               precision=month
    "in 1979"                 -> 1979                  precision=year
    "from 1985 to 1990"       -> range 1985..1990      precision=range
    "on that date", "thereafter" -> no value; kind=anaphoric / relative

A precision-``month`` date is the whole month [1st, last day]; ``year`` is
the whole year. Nothing is ever rounded to a day it does not state, so
callers can refuse exact arithmetic on imprecise dates.

Years inside law-report citations ("[1994 (4) SCC, 260]", "1983 AIR 1086")
and statute names ("Criminal Procedure Code, 1973") are NOT temporal
expressions of an event and are skipped.

Pure functions, no I/O.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import asdict, dataclass
from datetime import date

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_YEAR4 = r"(?:1[6-9]\d\d|20\d\d)"
_ORD = r"(?:\s?(?:st|nd|rd|th))?"

_DMY = re.compile(
    rf"\b(?P<d>\d{{1,2}}){_ORD}\s*(?:day\s+of\s+|of\s+)?(?P<m>{_MONTH})\.?,?\s*(?P<y>{_YEAR4})\b", re.I
)
_MDY = re.compile(rf"\b(?P<m>{_MONTH})\.?\s+(?P<d>\d{{1,2}}){_ORD},?\s*(?P<y>{_YEAR4})\b", re.I)
_NUMERIC = re.compile(r"(?<![\d./-])(?P<d>\d{1,2})[./-](?P<m>\d{1,2})[./-](?P<y>\d{4}|\d{2})(?![\d/-]|\.\d)")
_QUALIFIER = (
    r"(?:(?:the\s+)?(?:first|second|third|fourth|last)\s+week\s+of|(?:early|mid|late|end\s+of|"
    r"beginning\s+of|middle\s+of)\s*-?)"
)
_MONTH_YEAR = re.compile(
    rf"(?:(?P<q>{_QUALIFIER})\s+)?\b(?P<m>{_MONTH})\.?,?\s+(?P<y>{_YEAR4})\b", re.I
)
_YEAR_ONLY = re.compile(
    rf"\b(?P<prep>in|during|since|by|of|year)\s+(?:the\s+year\s+)?(?P<y>{_YEAR4})\b(?!\s*[-/]\d)", re.I
)
_RELATIVE = re.compile(
    r"\b(?P<rel>thereafter|thereupon|subsequently|afterwards|later\s+on|later|"
    r"after\s+that|after\s+which|prior\s+to\s+that|before\s+that|earlier|"
    r"on\s+that\s+(?:date|day)|on\s+the\s+same\s+(?:date|day)|the\s+same\s+day|"
    r"simultaneously|meanwhile|in\s+the\s+meantime|the\s+next\s+day|the\s+following\s+day|"
    r"(?:in\s+response\s+to|in\s+pursuance\s+of|pursuant\s+to|in\s+compliance\s+(?:with|of))\s+(?:the|that|this|said)\s+\w+)\b",
    re.I,
)

# Contexts in which a year is not the date of an event.
_CITATION_AROUND = re.compile(
    r"\b(?:SCC|SCR|AIR|SCALE|Cri\.?\s*L\.?\s*J|All\s*ER|NZLR|US|L\s*ed|S\s*Ct|IR|Supp|"
    r"WLR|KB|QB|AC|Bom|Cal|Mad|Del|Ker|Guj|Raj|Pat|SC)\b",
    re.I,
)
_STATUTE_BEFORE = re.compile(
    r"(?:Act|Code|Rules?|Regulations?|Ordinance|Convention|Covenant|Declaration|Constitution|"
    r"Amendment|Order)\s*,?\s*$",
    re.I,
)


@dataclass(frozen=True)
class TemporalExpression:
    text: str
    start: int  # character offsets within the analysed text
    end: int
    kind: str  # "date" | "range" | "relative" | "anaphoric"
    precision: str | None  # "day" | "month" | "year" | "range" | None
    value_start: date | None
    value_end: date | None
    qualifier: str | None = None  # e.g. "approximate", "two_digit_year"

    @property
    def iso(self) -> str | None:
        """Normalised value at its own precision (never more precise)."""
        if self.value_start is None:
            return None
        if self.precision == "day":
            return self.value_start.isoformat()
        if self.precision == "month":
            return self.value_start.strftime("%Y-%m")
        if self.precision == "year":
            return str(self.value_start.year)
        if self.precision == "range" and self.value_end is not None:
            return f"{self.value_start.isoformat()}/{self.value_end.isoformat()}"
        return self.value_start.isoformat()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["value_start"] = self.value_start.isoformat() if self.value_start else None
        d["value_end"] = self.value_end.isoformat() if self.value_end else None
        d["iso"] = self.iso
        return d


def _month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        value = date(y, m, d)
    except ValueError:
        return None
    if value.year < 1600 or value > date.today():
        return None
    return value


def _two_digit_year(yy: int) -> int:
    """'82' -> 1982, '05' -> 2005 (pivot on the current year)."""
    pivot = date.today().year % 100
    return 2000 + yy if yy <= pivot else 1900 + yy


def _in_citation(text: str, start: int, end: int) -> bool:
    """A year that belongs to a law-report citation or a statute's name."""
    before = text[max(0, start - 25):start]
    after = text[end:end + 25]
    # Inside square brackets that open shortly before: "[1994 (4) SCC, 260]"
    open_sq = text.rfind("[", max(0, start - 40), start)
    if open_sq != -1 and text.find("]", open_sq, start) == -1:
        close = text.find("]", end, end + 60)
        if close != -1 and _CITATION_AROUND.search(text[open_sq:close]):
            return True
    if re.match(r"\s*(?:\(\s*\d+\s*\)\s*)?(?:Supp\s*)?(?:\(\s*\d+\s*\)\s*)?" + _CITATION_AROUND.pattern, after, re.I):
        return True
    if _CITATION_AROUND.search(before[-12:]) and re.match(r"\s*[,(]?\s*\d", after):
        return True
    if _STATUTE_BEFORE.search(before):
        return True
    return False


def _overlaps(spans: list[tuple[int, int]], s: int, e: int) -> bool:
    return any(s < b and a < e for a, b in spans)


_RANGE_OPEN = re.compile(r"\b(?:from|between)\s*$", re.I)
_YEAR_RANGE = re.compile(
    rf"\b(?:from|between)\s+(?:the\s+years?\s+)?(?P<a>{_YEAR4})\s*(?:to|till|until|and|-|–)\s*(?P<b>{_YEAR4})\b", re.I
)
_RANGE_JOIN = re.compile(r"^\s*(?:to|till|until|and|upto|up\s+to|-|–)\s*$", re.I)


def _join_ranges(text: str, exprs: list[TemporalExpression]) -> list[TemporalExpression]:
    """"from A to B" / "between A and B" with two recognised dates -> one range."""
    out: list[TemporalExpression] = []
    i = 0
    while i < len(exprs):
        a = exprs[i]
        b = exprs[i + 1] if i + 1 < len(exprs) else None
        if (
            b is not None and a.kind == b.kind == "date"
            and _RANGE_OPEN.search(text[max(0, a.start - 12):a.start])
            and _RANGE_JOIN.match(text[a.end:b.start])
            and a.value_start and b.value_end and a.value_start <= b.value_end
        ):
            opener = _RANGE_OPEN.search(text[max(0, a.start - 12):a.start])
            start = max(0, a.start - 12) + opener.start()
            out.append(TemporalExpression(
                text=text[start:b.end], start=start, end=b.end, kind="range", precision="range",
                value_start=a.value_start, value_end=b.value_end,
                qualifier=None if a.precision == b.precision == "day" else "approximate",
            ))
            i += 2
            continue
        out.append(a)
        i += 1
    return out


def find_temporal_expressions(
    text: str, include_ranges: bool = True, include_relative: bool = True
) -> list[TemporalExpression]:
    """All temporal expressions in ``text``, in order of appearance."""
    out: list[TemporalExpression] = []
    taken: list[tuple[int, int]] = []

    def add(expr: TemporalExpression) -> None:
        out.append(expr)
        taken.append((expr.start, expr.end))

    for m in _YEAR_RANGE.finditer(text):
        a, b = int(m.group("a")), int(m.group("b"))
        if a <= b and _safe_date(a, 1, 1) and _safe_date(b, 1, 1):
            add(TemporalExpression(
                m.group(0), m.start(), m.end(), "range", "range",
                date(a, 1, 1), min(date(b, 12, 31), date.today()), qualifier="approximate",
            ))

    for pattern in (_DMY, _MDY):
        for m in pattern.finditer(text):
            if _overlaps(taken, m.start(), m.end()):
                continue
            month = MONTHS.get(m.group("m").lower().rstrip("."))
            value = _safe_date(int(m.group("y")), month, int(m.group("d"))) if month else None
            if value:
                add(TemporalExpression(m.group(0), m.start(), m.end(), "date", "day", value, value))

    for m in _NUMERIC.finditer(text):
        if _overlaps(taken, m.start(), m.end()):
            continue
        y_raw = m.group("y")
        year = int(y_raw) if len(y_raw) == 4 else _two_digit_year(int(y_raw))
        value = _safe_date(year, int(m.group("m")), int(m.group("d")))
        if value:
            add(TemporalExpression(
                m.group(0), m.start(), m.end(), "date", "day", value, value,
                qualifier="two_digit_year" if len(y_raw) == 2 else None,
            ))

    for m in _MONTH_YEAR.finditer(text):
        if _overlaps(taken, m.start("m"), m.end()):
            continue
        month = MONTHS.get(m.group("m").lower().rstrip("."))
        year = int(m.group("y"))
        if not month or _safe_date(year, month, 1) is None:
            continue
        start = m.start("q") if m.group("q") else m.start("m")
        add(TemporalExpression(
            text[start:m.end()], start, m.end(), "date", "month",
            date(year, month, 1), min(_month_end(year, month), date.today()),
            qualifier="approximate" if m.group("q") else None,
        ))

    for m in _YEAR_ONLY.finditer(text):
        ys, ye = m.start("y"), m.end("y")
        if _overlaps(taken, ys, ye) or _in_citation(text, ys, ye):
            continue
        year = int(m.group("y"))
        if _safe_date(year, 1, 1) is None:
            continue
        add(TemporalExpression(
            text[m.start():ye], m.start(), ye, "date", "year",
            date(year, 1, 1), min(date(year, 12, 31), date.today()),
        ))

    if include_ranges:
        out.sort(key=lambda t: t.start)
        out = _join_ranges(text, out)
        taken = [(t.start, t.end) for t in out]

    if include_relative:
        for m in _RELATIVE.finditer(text):
            if _overlaps(taken, m.start(), m.end()):
                continue
            rel = m.group("rel").lower()
            kind = "anaphoric" if re.search(r"that\s+(?:date|day)|same\s+(?:date|day)", rel) else "relative"
            add(TemporalExpression(m.group(0), m.start(), m.end(), kind, None, None, None))

    out.sort(key=lambda t: t.start)
    return out


def relative_cue_relation(expression: str) -> str | None:
    """Relation of the event carrying this cue to the event it refers back
    to: AFTER, BEFORE or SIMULTANEOUS (None if the cue is not ordering)."""
    e = " ".join(expression.lower().split())
    if re.search(r"that\s+(?:date|day)|same\s+(?:date|day)|simultaneously", e):
        return "SIMULTANEOUS"
    if re.search(r"prior\s+to\s+that|before\s+that|earlier", e):
        return "BEFORE"
    if re.search(r"meanwhile|in\s+the\s+meantime", e):
        return "OVERLAP"
    if re.search(
        r"thereafter|thereupon|subsequently|afterwards|later|after\s+th|next\s+day|following\s+day|"
        r"response|pursuance|pursuant|compliance", e
    ):
        return "AFTER"
    return None


def interval(precision: str | None, iso_start: str | None, iso_end: str | None = None) -> tuple[date, date] | None:
    """[earliest, latest] possible day for a stored (precision, iso) pair."""
    if not iso_start:
        return None
    try:
        if precision == "day":
            d = date.fromisoformat(iso_start)
            return d, d
        if precision == "month":
            y, m = (int(p) for p in iso_start.split("-")[:2])
            return date(y, m, 1), _month_end(y, m)
        if precision == "year":
            y = int(iso_start[:4])
            return date(y, 1, 1), date(y, 12, 31)
        if precision == "range":
            a, _, b = iso_start.partition("/")
            end = iso_end or b
            return date.fromisoformat(a), date.fromisoformat(end)
    except (ValueError, TypeError):
        return None
    return None
