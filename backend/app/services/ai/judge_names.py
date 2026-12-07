"""Clean up the bench as the NER step reports it.

The extractor sees every way a judgment refers to a judge ("Kuldip Singh",
"A.S. Anand", and later "Dr. Anand, J." in the signature block), so one
judge can appear several times. normalize_judges() strips honorifics and
designations, then merges entries that are plausibly the same person:

* same surname, and
* initials that agree — equal, or one is a prefix of the other
  ("K. Singh" ~ "Kuldip Singh"; "A.S. Anand" !~ "R. Anand").

A surname-only entry ("Anand") is merged only when exactly one other judge
has that surname; if it is ambiguous it is kept as it is rather than
guessed. The fullest form of a name is kept, in first-seen order.
"""

import re

# Leading titles, applied repeatedly: "Hon'ble Mr. Justice", "Dr.", "CJI" ...
_LEADING_RE = re.compile(
    r"^(?:hon'?ble|honourable|hon\.|mr\.?|mrs\.?|ms\.?|dr\.?|shri|sri|smt\.?|"
    r"the|chief|justice|cji|c\.j\.?)\s+",  # not "J." — that is an initial
    re.IGNORECASE,
)
# Trailing designations: ", J." / " JJ." / ", CJI" / "(C.J.)" / ", Chief Justice"
_TRAILING_RE = re.compile(
    r"[\s,(]+(?:j|jj|cji|c\.?\s*j|chief\s+justice|actg\.?\s*c\.?j)\.?\)?$",
    re.IGNORECASE,
)
_DESIGNATIONS = {"j", "jj", "cj", "cji", "justice", "chief justice"}
_INITIALS_RE = re.compile(r"^(?:[A-Za-z]\.)+[A-Za-z]?\.?$|^[A-Za-z]$")


def clean_judge_name(raw: str | None) -> str | None:
    """'Hon'ble Mr. Justice A. S. Anand, J.' -> 'A.S. Anand'; None if nothing is left."""
    if not raw:
        return None
    name = re.sub(r"\s+", " ", raw).strip(" ,.;:-")
    for _ in range(4):
        before = name
        name = _TRAILING_RE.sub("", name).strip(" ,;:-")
        name = _LEADING_RE.sub("", name).strip(" ,;:-")
        if name == before:
            break
    # "A. S. Anand" -> "A.S. Anand"
    name = re.sub(r"\b([A-Za-z])\.\s+(?=[A-Za-z]\.)", r"\1.", name)
    if not name or not re.search(r"[A-Za-z]{2,}", name) or name.replace(".", "").lower() in _DESIGNATIONS:
        return None
    if name.isupper():  # "KULDIP SINGH" -> "Kuldip Singh"; initials stay upper
        name = " ".join(w if _INITIALS_RE.match(w) else w.capitalize() for w in name.split())
    return name


def _parts(name: str) -> tuple[str, list[str], int]:
    """(surname, initials, number of given names written in full)."""
    words = name.replace(".", ". ").split()
    surname = words[-1].strip(".").lower()
    initials, full = [], 0
    for w in words[:-1]:
        letters = w.strip(".")
        if not letters:
            continue
        initials.append(letters[0].upper())
        if len(letters) > 1:
            full += 1
    return surname, initials, full


def _consistent(a: list[str], b: list[str]) -> bool:
    short, long_ = sorted((a, b), key=len)
    return long_[: len(short)] == short


def _fuller(a: str, b: str) -> str:
    pa, pb = _parts(a), _parts(b)
    return b if (pb[2], len(pb[1]), len(b)) > (pa[2], len(pa[1]), len(a)) else a


# Indian Kanoon's surname-first bench line:
#   "BENCH: CHANDRACHUD, Y.V. ((CJ)) BENCH: CHANDRACHUD, Y.V. ((CJ)) SEN, AMARENDRA NATH (J) MISRA RANGNATH"
# i.e. "SURNAME, GIVEN (DESIGNATION)" per judge, the presiding judge repeated
# after a second "BENCH:", and the last judge without a comma or designation.
_KANOON_DESIG = re.compile(r"\(+\s*(c\.?\s*j\.?i?|j)\.?\s*\)+", re.IGNORECASE)
_KANOON_MARK = re.compile(r"\(+\s*(?:c\.?\s*j\.?i?|j)\.?\s*\)+\s*\S", re.IGNORECASE)


def looks_kanoon_bench(text: str) -> bool:
    return bool(_KANOON_MARK.search(text))


def parse_kanoon_bench(text: str) -> list[str]:
    """'CHANDRACHUD, Y.V. ((CJ)) SEN, AMARENDRA NATH (J) MISRA RANGNATH'
    -> ['Y.V. Chandrachud', 'Amarendra Nath Sen', 'Rangnath Misra'].
    Also repairs lists that were already split at the commas (rejoin with ", ")."""
    flat = re.sub(r"\s+", " ", text).strip()
    parts = re.split(r"\bbench\s*:", flat, flags=re.IGNORECASE)
    flat = parts[-1].strip(" ,;")  # the last BENCH: lists the whole bench
    segments = _KANOON_DESIG.split(flat)  # [name, desig, name, desig, ..., tail]
    names: list[str] = []
    for i in range(0, len(segments), 2):
        seg = segments[i].strip(" ,;")
        if not seg:
            continue
        if "," in seg:
            surname, given = (s.strip() for s in seg.split(",", 1))
        else:  # last judge, still surname-first: "MISRA RANGNATH"
            words = seg.split()
            surname, given = words[0], " ".join(words[1:])
        name = clean_judge_name(f"{given} {surname}".strip())
        if name:
            names.append(" ".join(w if _INITIALS_RE.match(w) else w.capitalize() for w in name.split()))
    return names


def normalize_judges(judges: list[str] | None) -> list[str]:
    joined = ", ".join(j for j in judges or [] if j)
    if looks_kanoon_bench(joined):
        judges = parse_kanoon_bench(joined)
    cleaned: list[str] = []
    for raw in judges or []:
        name = clean_judge_name(raw)
        if name and name.lower() not in {c.lower() for c in cleaned}:
            cleaned.append(name)

    # [name, index of its earliest variant in `cleaned`]
    kept: list[list] = []
    surname_only: list[tuple[int, str]] = []
    for pos, name in enumerate(cleaned):
        surname, initials, _ = _parts(name)
        if not initials:
            surname_only.append((pos, name))
            continue
        matches = [k for k in kept if _parts(k[0])[0] == surname and _consistent(_parts(k[0])[1], initials)]
        if len(matches) == 1:
            matches[0][0] = _fuller(matches[0][0], name)
        else:
            kept.append([name, pos])

    for pos, name in surname_only:
        same = [k for k in kept if _parts(k[0])[0] == _parts(name)[0] and _parts(k[0])[1]]
        if len(same) == 1:
            same[0][1] = min(same[0][1], pos)
        else:  # none: a judge in their own right; several: ambiguous, not guessed
            kept.append([name, pos])

    return [name for name, _ in sorted(kept, key=lambda k: k[1])]
