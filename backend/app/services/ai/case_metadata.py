"""Judgment metadata read from the FULL text, deterministically.

The NER step sees only the first 8,000 characters and is asked for every act
"mentioned", so it missed benches named in the closing signature block, kept
passing mentions (a petitioner "registered under the Societies Registration
Act", a Law Commission suggestion to insert Section 114-B in the Evidence
Act), labelled "Law Commission Report" a statute, and never looked for
constitutional articles or the court's directions. This module extracts:

* bench        — JUDIS "BENCH:" / "CORAM:" header and the signature block;
                 NER names only as a fallback; merged by normalize_judges().
* statutes     — Indian statutes the judgment applies or interprets: at least
                 one section attributed to it, or two or more mentions,
                 outside passing contexts (registration, proposals/
                 recommendations, foreign law); reports/commissions excluded.
* provisions   — "Section 41 CrPC (incl. 41(1)(b))": one item per section,
                 sub-clauses folded into their parent, "498-A" -> "498A".
* constitution — Articles of the Constitution of India (international
                 instruments such as the ICCPR excluded).
* directions   — the numbered directions/requirements/guidelines the court
                 laid down, and the topic of that list.
* disposition  — "Appeal allowed", "Writ petition dismissed", … if stated.

summarize_case() adds the one-line core issue and outcome with the LLM,
grounded in the judgment's opening and operative parts and checked against
the disposition found here; deterministic text is the fallback.
"""

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from app.services.ai.judge_names import looks_kanoon_bench, clean_judge_name, normalize_judges, parse_kanoon_bench

# ─── Text helpers ───────────────────────────────────────────────────────────

_PAGE_NOISE = re.compile(
    r"http://JUDIS\.NIC\.IN\s+SUPREME COURT OF INDIA\s+Page\s+\d+\s+of\s+\d+"
    r"|\bPage\s+\d+\s+of\s+\d+\b"
    r"|(?<=\s)\d{1,3}\s+Page\s*\d{1,3}(?=\s)"
    r"|^\s*Page\s*\d{1,3}\s*$",
    re.MULTILINE,
)


def flatten(text: str) -> str:
    """One line, page headers/footers removed, single spaces."""
    t = _PAGE_NOISE.sub(" ", text.replace("\xa0", " "))
    return re.sub(r"\s+", " ", t).strip()


def normalize_case_name(name: str | None) -> str | None:
    """'Arnesh Kumar vs  State of Bihar' -> 'Arnesh Kumar v. State of Bihar'."""
    if not name:
        return name
    n = re.sub(r"\s+", " ", name).strip()
    return re.sub(r"\s+(?:vs\.?|versus|v/s\.?|v\.?)\s+", " v. ", n, flags=re.IGNORECASE)


# ─── Statutes ───────────────────────────────────────────────────────────────

# canonical name, short form used in provisions, alias regex
_KNOWN_STATUTES: list[tuple[str, str, str]] = [
    ("Indian Penal Code, 1860", "IPC", r"Indian\s+Penal\s+Code|(?<![A-Za-z])Penal\s+Code|I\.\s?P\.\s?C\.?|\bIPC\b"),
    ("Code of Criminal Procedure, 1973", "CrPC",
     # not "Code of Criminal Procedure (Amendment) Act, 2008" — a different statute
     r"(?:Code\s+of\s+Criminal\s+Procedure|Criminal\s+Procedure\s+Code)(?!\s*\(Amendment\))|Cr\.\s?P\.\s?C\.?|\bCr\.?PC\b|\bCrPC\b"),
    ("Indian Evidence Act, 1872", "Evidence Act", r"(?:Indian?\s+)?(?<!Criminal\s)Evidence\s+Act"),
    ("Dowry Prohibition Act, 1961", "Dowry Prohibition Act", r"Dowry\s+Prohibition\s+Act"),
    ("Narcotic Drugs and Psychotropic Substances Act, 1985", "NDPS Act",
     r"Narcotic\s+Drugs\s+and\s+Psychotropic\s+Substances\s+Act|\bNDPS\s+Act\b"),
    ("Protection of Women from Domestic Violence Act, 2005", "DV Act", r"Domestic\s+Violence\s+Act"),
    ("Code of Civil Procedure, 1908", "CPC", r"Code\s+of\s+Civil\s+Procedure|Civil\s+Procedure\s+Code|\bC\.\s?P\.\s?C\.(?!\w)"),
]
_GENERIC_ACT = re.compile(r"\b((?:[A-Z][a-z]+\s+){1,6}?Act)\b(?:,?\s+(1[89]\d{2}|20\d{2}))?")
_NOT_A_STATUTE = re.compile(r"Report|Commission|Committee|Convention|Covenant|Declaration|Bill of Rights", re.I)
_FOREIGN = re.compile(
    r"\b(?:England|English|British|United Kingdom|U\.K\.|New Zealand|America|American|United States|U\.S\.A?\b|"
    r"Ireland|Irish|Canada|Canadian|Australia|Australian|Sri Lanka|Pakistan|Bangladesh|Trinidad|Tobago|Guyana|Privy Council)"
)
_REGISTERED = re.compile(r"registered\s+under\s+(?:the\s+)?$", re.I)
# "…acquitted / convicted / charged for offences under Section 302 IPC" —
# usually the facts of a cited case, not provisions this judgment applies.
_CHARGES = re.compile(r"acquitt|convict|charge[sd]?\b|sentenc|framed", re.I)
_PROPOSAL = re.compile(r"recommend|suggest|propos|incorporation\s+of|insertion\s+of|be\s+inserted|be\s+amended|amendment\s+of", re.I)


def _statute_mentions(flat: str) -> list[tuple[int, int, str, str]]:
    """(start, end, canonical, short) for every statute mention, longest first."""
    found: list[tuple[int, int, str, str]] = []
    taken: list[tuple[int, int]] = []

    def free(s, e):
        return all(e <= a or s >= b for a, b in taken)

    for canon, short, alias in _KNOWN_STATUTES:
        for m in re.finditer(alias, flat):
            if free(m.start(), m.end()):
                found.append((m.start(), m.end(), canon, short)); taken.append((m.start(), m.end()))
    for m in _GENERIC_ACT.finditer(flat):
        name = re.sub(r"^(?:The|And|Under|Of|In|By|An?)\s+", "", m.group(1)).strip()
        if not free(m.start(), m.end()) or _NOT_A_STATUTE.search(name) or len(name.split()) < 2:
            continue
        if re.search(r"\b(?:of|and|for|on)\s+$", flat[max(0, m.start() - 6):m.start()]):
            continue  # tail of a longer title, e.g. "(Bill of) Rights Act"
        canon = f"{name}, {m.group(2)}" if m.group(2) else name
        found.append((m.start(), m.end(), canon, name)); taken.append((m.start(), m.end()))
    return sorted(found)


def _passing_context(flat: str, start: int, end: int) -> bool:
    before = flat[max(0, start - 160):start]
    around = flat[max(0, start - 140):end + 60]
    return bool(_REGISTERED.search(before) or _PROPOSAL.search(before) or _FOREIGN.search(around))


# ─── Sections & articles ────────────────────────────────────────────────────

_NUM = r"\d+[A-Z]?(?:-[A-Z])?(?:\s?\([0-9a-z]+\))*"
_SECTION = re.compile(rf"\b(?:Sections?|Secs?\.|S\.)\s*({_NUM}(?:\s*(?:,|/|and|&)\s*{_NUM})*)")
_ARTICLE = re.compile(rf"\bArticles?\s+({_NUM}(?:\s*(?:,|and|&)\s*{_NUM})*)")
_INTL = re.compile(r"Covenant|Convention|Declaration|International|Universal|European|Charter|Bill of Rights", re.I)


def _split_numbers(group: str) -> list[str]:
    return [re.sub(r"\s+", "", n).replace("-", "") for n in re.findall(_NUM, group)]


def _fold(refs: Counter) -> list[tuple[str, list[str], int]]:
    """Group '41', '41(1)(b)', '41(1)' under their section number:
    [(base, [sub-refs], total mentions)], most-mentioned first."""
    groups: dict[str, Counter] = defaultdict(Counter)
    for ref, n in refs.items():
        base = re.match(r"\d+[A-Z]?", ref).group(0)
        groups[base][ref] += n
    out = []
    for base, c in groups.items():
        subs = sorted((r for r in c if r != base), key=lambda r: (len(r), r))
        out.append((base, subs, sum(c.values())))
    return sorted(out, key=lambda g: (-g[2], int(re.match(r"\d+", g[0]).group(0)), g[0]))


def _with_subs(label: str, subs: list[str], max_subs: int = 2) -> str:
    if not subs:
        return label
    shown = ", ".join(subs[:max_subs]) + (", …" if len(subs) > max_subs else "")
    return f"{label} (incl. {shown})"


# ─── Bench ──────────────────────────────────────────────────────────────────

_BENCH_HEADER = re.compile(r"\b(?:BENCH|CORAM)\s*:\s*(.+?)(?=\s+(?:ACT|HEADNOTE|CITATION|JUDGMENT|J U D G M E N T)\s*:?|$)")
_SIGNATURE = re.compile(r"(?:[.…_]{3,}\s*,?\s*(?:J|CJI|C\.J\.I?)\.?|\bJ\.)\s*\(\s*([A-Za-z][A-Za-z .'-]{3,60}?)\s*\)")


def extract_bench(text: str, ner_judges: list[str] | None = None) -> list[str]:
    flat = flatten(text)
    names: list[str] = []
    m = _BENCH_HEADER.search(flat[:3000])
    if m and looks_kanoon_bench(m.group(1)):
        names += parse_kanoon_bench(m.group(1))  # "SURNAME, GIVEN (J) …": commas are not separators
    elif m:
        names += [p for p in re.split(r",|&|\band\b", m.group(1)) if p.strip()]
    names += _SIGNATURE.findall(flat[-5000:])
    cleaned = [n for n in (clean_judge_name(x) for x in names) if n]
    # The header/signatures name the bench itself; NER also picks up judges of
    # cited cases, so it is only used when neither is present.
    return normalize_judges(cleaned) if cleaned else normalize_judges(ner_judges or [])


# ─── Directions & disposition ───────────────────────────────────────────────

_DIRECTIONS_INTRO = re.compile(
    r"(?:the\s+)?following\s+(directions?|requirements|guidelines|safeguards)\b([^:(]{0,160}?)\s*:?\s*(?=\(1\))", re.I
)
_DISPOSITION = [
    re.compile(r"\bwe\s+(allow|dismiss|dispose\s+of|partly\s+allow)\s+(?:this|the|these|both\s+the)\s+(appeals?|petitions?|writ\s+petitions?|special\s+leave\s+petitions?)", re.I),
    re.compile(r"\b(appeals?|petitions?|writ\s+petitions?)\s+(?:is|are|stands?|shall\s+stand)\s+(allowed|dismissed|disposed\s+of|partly\s+allowed)", re.I),
]
_PAST = {"allow": "allowed", "dismiss": "dismissed", "dispose of": "disposed of", "partly allow": "partly allowed"}


@dataclass
class Directions:
    kind: str                 # "directions" | "requirements" | "guidelines" | "safeguards"
    topic: str | None         # e.g. "to be followed in all cases of arrest or detention"
    items: list[str] = field(default_factory=list)


def extract_directions(text: str) -> Directions | None:
    flat = flatten(text)
    intros = list(_DIRECTIONS_INTRO.finditer(flat))
    if not intros:
        return None
    m = intros[-1]
    body = flat[m.end():]
    items, n, pos = [], 1, 0
    while True:
        start = body.find(f"({n})", pos)
        if start < 0 or (n > 1 and start - pos > 1500):
            break
        nxt = body.find(f"({n + 1})", start + 3)
        end = nxt if 0 <= nxt - start <= 1500 else min(len(body), start + 600)
        chunk = body[start + len(f"({n})"):end].strip()
        first = re.split(r"(?<=[.;])\s", chunk, maxsplit=1)[0].strip(" ;,")
        items.append(first[:200].rstrip() + ("…" if len(first) > 200 else ""))
        pos, n = start + 3, n + 1
    if len(items) < 2:
        return None
    kind = m.group(1).lower()
    kind = kind if kind.endswith("s") else kind + "s"
    topic = re.sub(r"\s+", " ", m.group(2)).strip(" ,.") or None
    if topic:
        topic = re.split(r"\s+till\s+|\s+until\s+", topic)[0].strip(" ,.")
    return Directions(kind=kind, topic=topic, items=items)


def extract_disposition(text: str) -> str | None:
    flat = flatten(text)
    tail = flat[int(len(flat) * 0.6):]
    for pat in _DISPOSITION:
        found = list(pat.finditer(tail))
        if not found:
            continue
        a, b = found[-1].group(1).lower(), found[-1].group(2).lower()
        if a in _PAST or a.replace("  ", " ") in _PAST:  # "we allow this appeal"
            verb, noun = _PAST[re.sub(r"\s+", " ", a)], b
        else:  # "appeal is allowed"
            noun, verb = a, re.sub(r"\s+", " ", b)
        noun = re.sub(r"\s+", " ", noun)
        noun = noun[:-1] if noun.endswith("s") and verb else noun
        return f"{noun[0].upper()}{noun[1:]} {verb}"
    return None


# ─── All together ───────────────────────────────────────────────────────────


@dataclass
class CaseMetadata:
    bench: list[str]
    statutes: list[str]
    provisions: list[str]
    constitutional_provisions: list[str]
    directions: Directions | None
    disposition: str | None

    @property
    def outcome(self) -> str | None:
        """Deterministic one-liner, e.g. 'Appeal allowed; 8 directions issued'."""
        parts = []
        if self.disposition:
            parts.append(self.disposition)
        if self.directions:
            d = f"{len(self.directions.items)} {self.directions.kind} issued"
            if self.directions.topic and not self.disposition:
                d += f", {self.directions.topic}"
            parts.append(d)
        if not parts:
            return None
        text = "; ".join(parts)
        return text[0].upper() + text[1:]


# How far back a bare "Section 46 …" looks for the statute being discussed.
CARRY_OVER = 1500


def extract_case_metadata(text: str, ner_judges: list[str] | None = None) -> CaseMetadata:
    flat = flatten(text)
    mentions = _statute_mentions(flat)

    # Statute usage: sections attributed to it and plain mentions, both only
    # outside passing contexts.
    section_refs: dict[str, Counter] = defaultdict(Counter)
    short_of: dict[str, str] = {}
    plain = Counter()
    for s, e, canon, short in mentions:
        short_of[canon] = short
        if not _passing_context(flat, s, e):
            plain[canon] += 1

    for m in _SECTION.finditer(flat):
        after = flat[m.end():m.end() + 70]
        before = flat[max(0, m.start() - CARRY_OVER):m.start()]
        statute = None
        nxt = [x for x in mentions if m.end() <= x[0] <= m.end() + 70]
        if nxt and re.match(r"^\s*,?\s*(?:of\s+(?:the\s+)?)?(?:said\s+)?$", flat[m.end():nxt[0][0]]):
            statute = nxt[0]
        elif re.match(r"^\s*of\s+(?:the\s+)?[A-Z]", after):
            statute = None  # "Section 6 of the Constitution of Trinidad": an unknown instrument
        else:  # bare "Section 46 provides …": the statute under discussion just before
            prev = [x for x in mentions if m.start() - CARRY_OVER <= x[1] <= m.start()]
            statute = prev[-1] if prev else None
        if not statute or _passing_context(flat, m.start(), m.end()) or _FOREIGN.search(before[-140:] + after):
            continue
        if _CHARGES.search(before[-120:]):
            continue
        for ref in _split_numbers(m.group(1)):
            section_refs[statute[2]][ref] += 1

    statutes = [c for c in short_of if section_refs.get(c) or plain[c] >= 2]
    statutes.sort(key=lambda c: (-(sum(section_refs[c].values()) * 2 + plain[c]), c))

    provisions = []
    for canon in statutes:
        for base, subs, n in _fold(section_refs.get(canon, Counter())):
            provisions.append((n, _with_subs(f"Section {base} {short_of[canon]}", subs)))
    provisions = [p for _, p in sorted(provisions, key=lambda x: -x[0])][:10]

    articles = Counter()
    for m in _ARTICLE.finditer(flat):
        ctx = flat[max(0, m.start() - 220):m.end() + 70]
        if _INTL.search(ctx) or _FOREIGN.search(ctx):
            continue
        for ref in _split_numbers(m.group(1)):
            articles[ref] += 1
    constitutional = [_with_subs(f"Article {base}", subs) for base, subs, _ in
                      sorted(_fold(articles), key=lambda g: int(re.match(r"\d+", g[0]).group(0)))]

    return CaseMetadata(
        bench=extract_bench(text, ner_judges),
        statutes=statutes,
        provisions=provisions,
        constitutional_provisions=constitutional,
        directions=extract_directions(text),
        disposition=extract_disposition(text),
    )


# ─── LLM one-liners (core issue, outcome) ───────────────────────────────────

SUMMARY_PROMPT = """You are given two excerpts from an Indian court judgment: its opening part and its operative (final) part.
Using ONLY these excerpts, return a JSON object with:
- "core_issue": one sentence (max 30 words) stating the main legal question the court decided.
- "outcome": a short phrase (max 20 words) stating how the court disposed of the matter and any directions it issued, e.g. "Appeal allowed; guidelines issued on arrests under Section 41 CrPC".
If an excerpt does not support a field, use null. Never add facts that are not in the excerpts.

OPENING PART:
{opening}

OPERATIVE PART:
{operative}

Return only the JSON object."""


def _operative_excerpt(flat: str) -> str:
    intro = list(_DIRECTIONS_INTRO.finditer(flat))
    start = intro[-1].start() if intro else len(flat)
    return (flat[max(0, start - 300):start + 2500] + " … " + flat[-2000:]) if intro else flat[-3000:]


async def summarize_case(text: str, meta: CaseMetadata, generate) -> tuple[str | None, str | None]:
    """(core_issue, outcome). `generate` is an async prompt -> text function.
    An LLM outcome that contradicts the disposition found in the text is
    replaced by the deterministic outcome; any failure falls back too."""
    flat = flatten(text)
    fallback = meta.outcome
    try:
        raw = await generate(SUMMARY_PROMPT.format(opening=flat[:3500], operative=_operative_excerpt(flat)))
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0)) if m else {}
    except Exception:
        return None, fallback

    def clean(v, limit):
        if not isinstance(v, str):
            return None
        v = re.sub(r"\s+", " ", v).strip().strip('"')
        return v[:limit] if v and v.lower() not in ("null", "none", "n/a") else None

    core = clean(data.get("core_issue"), 300)
    outcome = clean(data.get("outcome"), 200)
    if outcome and meta.disposition:
        verb = meta.disposition.split()[-1].lower()  # allowed / dismissed / of
        if verb not in outcome.lower():
            outcome = None
    return core, outcome or fallback


# ─── Writing it to a case record (uploads and the backfill share this) ──────

METADATA_VERSION = 2


def apply_case_metadata(case, meta: CaseMetadata, core_issue: str | None, outcome: str | None) -> None:
    """Set the extracted fields on a LegalCase. Empty results are stored as
    None so the UI shows "Not recorded" rather than an empty list."""
    case.case_name = normalize_case_name(case.case_name)
    case.judges = meta.bench or None
    case.acts = meta.statutes or None
    case.sections = meta.provisions or None
    case.decision_type = meta.disposition
    summary = outcome or meta.outcome
    case.outcome = summary[:500] if summary else None
    extra = dict(case.extra_metadata or {})
    extra.update(
        constitutional_provisions=meta.constitutional_provisions or None,
        core_issue=core_issue,
        directions=(
            {"kind": meta.directions.kind, "topic": meta.directions.topic, "items": meta.directions.items}
            if meta.directions else None
        ),
        metadata_version=METADATA_VERSION,
    )
    case.extra_metadata = extra
