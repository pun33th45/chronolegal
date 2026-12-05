"""Case attribution: which judgment a claim names, and when it was decided,
checked against the trusted metadata of the retrieved passages.

A passage's text rarely repeats its own case name or decision date: those
are in the judgment's metadata (set when the judgment was indexed, not by
the language model). Before this check, "The safeguards were laid down in
D.K. Basu v. State of West Bengal, delivered on 18 December 1996 [1]" was
removed as unsupported whenever passage [1] (a D.K. Basu passage listing the
safeguards) did not itself print "D.K. Basu" or the date. Seen in 9 of 10
stored answers to "Which judgment laid down these requirements, and in which
year?" (docs/research/PHASE_2_ACCURACY.md).

Rules:
  * A claim names a judgment when it contains that judgment's short name
    (the first party, e.g. "D.K. Basu", "Rudul Sah"), for a judgment among
    the evidence passages. Only then is metadata used, and only for that
    judgment's own passages: a judgment merely cited inside another
    judgment's passage gets no metadata support (it was discussed there, not
    decided there).
  * Party names in the claim that are part of that judgment's case name are
    established by the metadata.
  * A date in the claim that contains the judgment's decision date ("1996",
    "18 December 1996") is established by the metadata.
  * A date stated as the decision date ("delivered/decided/dated/pronounced
    on …", or a year in brackets after the case name) that does NOT contain
    the metadata date contradicts it.
  * Everything else in the claim (what the judgment held or laid down) still
    has to be supported by the passages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from rapidfuzz import fuzz

_VERSUS = re.compile(r"\s+(?:v\.?|vs\.?|versus)\s+", re.I)
_PARTY_NOISE = re.compile(r"\b(?:and\s+(?:another|anr|others|ors)\.?|etc\.?|anr\.?|ors\.?)", re.I)
_GENERIC_PARTY = re.compile(r"^(?:the\s+)?(?:state\s+of|union\s+of\s+india|government\s+of|commissioner|collector)\b", re.I)
# The date is given as the decision date.
_DECISION_CUE = re.compile(
    r"(?:delivered|decided|pronounced|rendered|handed\s+down|judgment\s+(?:was\s+)?dated|judgment\s+of|decision\s+of)"
    r"\W*(?:on|in)?\W*$",
    re.I,
)
# Directly after the case name: "X v. Y (1996)", "X v. Y dated / decided on …".
# Case-sensitive on purpose: between "v." and the date only party-name words
# (capitalised, or of/and/the/&) may appear, so "X v. Y, the Court noted the
# order dated …" is not read as the judgment's own date.
_AFTER_CASE_NAME = re.compile(
    r"\b(?:v\.?|vs\.?|versus)\s+(?:(?:[A-Z][\w.'&-]*|of|and|the|&),?\s+){1,12}?"
    r"(?:\(\s*|(?:dated|delivered\s+on|decided\s+on)\s+)$"
)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def short_name(case_name: str) -> str:
    """The first party of a case name, without "and Another", "Etc." etc."""
    first = _VERSUS.split(case_name or "", maxsplit=1)[0]
    return " ".join(_PARTY_NOISE.sub(" ", first).split()).strip(" ,.")


def names_case(claim: str, case_name: str) -> bool:
    """True if the claim names this judgment (its first party, or the whole
    case name when the first party is generic such as "State of …")."""
    short = short_name(case_name)
    if not short:
        return False
    norm_claim = f" {_norm(claim)} "
    if not _GENERIC_PARTY.match(short) and len(_norm(short)) >= 4:
        return f" {_norm(short)} " in norm_claim
    full = _norm(case_name)
    return len(full) >= 8 and fuzz.partial_ratio(full, norm_claim) >= 92


def _parse_iso(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def human_date(value: str | None) -> str:
    d = _parse_iso(value)
    return f"{d.day} {d.strftime('%B')} {d.year}" if d else ""


@dataclass
class Attribution:
    case_names: list[str]
    judgment_dates: dict[str, str]  # case name -> ISO decision date ("" if unknown)
    explained_names: set[str] = field(default_factory=set)
    explained_dates: set[str] = field(default_factory=set)
    conflicting_dates: list[str] = field(default_factory=list)

    def header(self, case_name: str) -> str:
        """Metadata prefix for a passage of a named judgment, so the entailment
        model sees which judgment the passage is from and when it was decided."""
        when = human_date(self.judgment_dates.get(case_name))
        return f"Judgment: {case_name}" + (f", decided on {when}" if when else "") + ". "

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": "judgment metadata",
            "cases": [{"case_name": c, "judgment_date": self.judgment_dates.get(c) or None} for c in self.case_names],
            "date_check": "conflict" if self.conflicting_dates else ("match" if self.explained_dates else None),
        }


def check_attribution(claim: str, facts: dict[str, Any], passages: list[Any]) -> Attribution | None:
    """The judgments among `passages` (EvidencePassage-like: case_name,
    judgment_date) that the claim names, and which of the claim's key facts
    their metadata establishes or contradicts. None if no judgment is named."""
    dates_by_case: dict[str, str] = {}
    for p in passages:
        name = getattr(p, "case_name", "") or ""
        if name and name not in dates_by_case:
            dates_by_case[name] = getattr(p, "judgment_date", "") or ""
    named = [c for c in dates_by_case if names_case(claim, c)]
    if not named:
        return None
    att = Attribution(case_names=named, judgment_dates={c: dates_by_case[c] for c in named})

    joined = " ".join(_norm(c) for c in named)
    for name in facts.get("names", []):
        if _norm(name) and f" {_norm(name)} " in f" {joined} ":
            att.explained_names.add(name)

    decided = [d for d in (_parse_iso(dates_by_case[c]) for c in named) if d]
    for raw, start, end in facts.get("dates", []):
        if any(start <= d <= end for d in decided):
            att.explained_dates.add(raw)
            continue
        pos = claim.find(raw)
        before = claim[:pos] if pos >= 0 else ""
        stated_as_decision = bool(_DECISION_CUE.search(before[-45:]) or _AFTER_CASE_NAME.search(before[-160:]))
        if stated_as_decision and decided and len(named) == 1:
            att.conflicting_dates.append(raw)
    return att
