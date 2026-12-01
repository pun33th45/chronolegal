"""Verification of computationally derived claims (durations).

A claim such as "The interval between these two dates amounts to 3,767
days" cannot be entailed by any passage: no passage states that number. It
is *derived* — a calculation over facts that the passages do state. Such a
claim is verified by redoing the calculation from evidence:

1. Durations stated in the claim are parsed ("3,767 days", "14 years, 4
   months and 13 days", "more than 14 years", "about 8 months").
2. Endpoint dates are taken from the claim itself; else from the preceding
   sentence of the same paragraph ("…dated 26 August 1986 [2], and the
   judgment was delivered on 18 December 1996 [1]. The interval … is 3,767
   days."); else from the two events the temporal graph used for the gap.
3. Every endpoint date must itself be stated in a retrieved passage
   (day-precise for day counts). A date found nowhere in the evidence ends
   the check: the claim keeps its ordinary (NLI) verdict.
4. The duration is recomputed and compared with each stated value:
   exact day counts must equal the difference (or the inclusive count, +1);
   stated years/months/days must equal the calendar difference; qualified
   values ("more than", "over", "about", "nearly") are checked as such.

Outcome: all stated values match -> SUPPORTED (claim_type "derived", with
the calculation recorded); a value contradicts the calculation ->
UNSUPPORTED (a wrong calculation is not softened); otherwise no decision.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from dateutil.relativedelta import relativedelta

from app.services.temporal.temporal_expressions import find_temporal_expressions

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+)"
_QUAL = r"(?P<q>more\s+than|over|at\s+least|nearly|almost|about|approximately|around|roughly|less\s+than|under)?\s*"
_YMD = re.compile(
    _QUAL + rf"(?P<y>{_NUM})\s+years?(?:\s*,?\s*(?P<m>\d+)\s+months?)?(?:\s*,?\s*(?:and\s+)?(?P<d>\d+)\s+days?)?", re.I
)
_MD = re.compile(_QUAL + rf"(?P<m>{_NUM})\s+months?(?:\s*,?\s*(?:and\s+)?(?P<d>\d+)\s+days?)?", re.I)
_D = re.compile(_QUAL + rf"(?P<d>{_NUM})\s+days?", re.I)
_SPACES = re.compile("[    ]")


@dataclass
class Stated:
    text: str
    qualifier: str | None
    years: int | None = None
    months: int | None = None
    days: int | None = None


def _n(v: str | None) -> int | None:
    return int(v.replace(",", "")) if v else None


def stated_durations(text: str) -> list[Stated]:
    text = _SPACES.sub(" ", text)
    out: list[Stated] = []
    taken: list[tuple[int, int]] = []
    for pattern in (_YMD, _MD, _D):
        for m in pattern.finditer(text):
            if any(m.start("m" if pattern is _MD else "d" if pattern is _D else "y") < b and a < m.end() for a, b in taken):
                continue
            g = m.groupdict()
            q = (g.get("q") or "").lower() or None
            s = Stated(m.group(0).strip(), " ".join(q.split()) if q else None,
                       _n(g.get("y")), _n(g.get("m")), _n(g.get("d")))
            out.append(s)
            taken.append((m.start(), m.end()))
    return out


def _day_dates(text: str) -> list[date]:
    out: list[date] = []
    for t in find_temporal_expressions(_SPACES.sub(" ", text), include_relative=False):
        if t.kind == "date" and t.precision == "day":
            out.append(t.value_start)
        elif t.kind == "range" and t.qualifier is None and t.value_end:  # "from 3 June 1968 to 16 October 1982"
            out += [t.value_start, t.value_end]
    return out


def _check(s: Stated, a: date, b: date) -> bool | None:
    """True = matches, False = contradicts, None = not comparable."""
    lo, hi = min(a, b), max(a, b)
    days = (hi - lo).days
    rd = relativedelta(hi, lo)
    total_months = rd.years * 12 + rd.months
    q = s.qualifier
    if s.years is not None:
        if s.months is None and s.days is None:
            value, unit = rd.years + rd.months / 12 + rd.days / 365.25, s.years
        else:
            exact = rd.years == s.years and (s.months is None or rd.months == s.months) and (
                s.days is None or rd.days == s.days)
            return exact
    elif s.months is not None:
        if s.days is not None:
            return total_months == s.months and rd.days == s.days
        value, unit = total_months + rd.days / 30.44, s.months
    elif s.days is not None:
        if q is None:
            return s.days in (days, days + 1)  # inclusive counting is also correct
        value, unit = days, s.days
    else:
        return None
    if q in ("more than", "over", "at least"):
        return value >= unit
    if q in ("less than", "under"):
        return value < unit
    if q in ("nearly", "almost", "about", "approximately", "around", "roughly"):
        return abs(value - unit) <= max(1.0, 0.1 * unit)
    # Unqualified "14 years" / "8 months": the completed whole units.
    return int(value) == unit


def verify_derived(
    claim_text: str,
    context_text: str,
    evidence: list[tuple[int, str]],
    temporal: dict | None = None,
) -> dict[str, Any] | None:
    """Recompute the durations a claim states. Returns None when the claim
    states no duration or no endpoint pair can be grounded in the evidence."""
    stated = stated_durations(claim_text)
    if not stated:
        return None
    evidence_dates: dict[date, tuple[int, str]] = {}
    for doc, text in evidence:
        for d in _day_dates(text):
            evidence_dates.setdefault(d, (doc, text))

    candidates: list[tuple[str, list[date]]] = [("claim", _day_dates(claim_text)), ("context", _day_dates(context_text))]
    gap = (temporal or {}).get("gap") or {}
    if gap.get("exact") and gap.get("from") and gap.get("to"):
        candidates.append(("temporal_graph", [date.fromisoformat(gap["from"]), date.fromisoformat(gap["to"])]))

    for basis, dates in candidates:
        grounded = sorted({d for d in dates if d in evidence_dates})
        if len(grounded) < 2 or len(set(dates)) > len(grounded):
            continue  # needs two dates, every one of them stated in the evidence
        pairs = [(grounded[i], grounded[j]) for i in range(len(grounded)) for j in range(i + 1, len(grounded))]
        checks = []
        for s in stated:
            results = [(_check(s, a, b), a, b) for a, b in pairs]
            match = next(((a, b) for r, a, b in results if r), None)
            checks.append((s, match, any(r is False for r, _, _ in results)))
        if all(m for _, m, _ in checks):
            a, b = checks[0][1]
            rd = relativedelta(max(a, b), min(a, b))
            return {
                "status": "SUPPORTED",
                "basis": basis,
                "endpoints": [{"date": d.isoformat(), "doc_number": evidence_dates[d][0]} for d in (a, b)],
                "computed": {"days": abs((b - a).days),
                             "breakdown": {"years": rd.years, "months": rd.months, "days": rd.days}},
                "stated": [s.text for s in stated],
                "evidence": [evidence_dates[a][1], evidence_dates[b][1]],
            }
        if any(not m and contra for _, m, contra in checks):
            a, b = pairs[0]
            return {
                "status": "UNSUPPORTED",
                "basis": basis,
                "endpoints": [{"date": d.isoformat(), "doc_number": evidence_dates[d][0]} for d in (a, b)],
                "computed": {"days": abs((b - a).days)},
                "stated": [s.text for s in stated],
                "reason": "the stated duration does not match the duration computed from the evidence dates",
            }
    return None
