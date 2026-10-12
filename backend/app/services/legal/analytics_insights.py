"""Pure helpers behind GET /analytics/insights — no database, so they are
unit-tested directly.

* classify_outcome   — every judgment lands in exactly one outcome category,
                       from the extracted disposition, the outcome summary and
                       whether the court issued directions/guidelines.
* provision_label    — "Section 41 CrPC (incl. 41(1)(b))" -> "Section 41 CrPC",
                       so one provision is counted once however it was cited.
* outcome_shares, top_provisions, provision_graph
                     — one Analytics section each, so the service can compute
                       (and fail) them independently.
* corpus_insights    — all three together.
"""

import re
from collections import Counter

ALLOWED = "Allowed"
PARTLY_ALLOWED = "Partly allowed"
DISMISSED = "Dismissed"
DIRECTIONS = "Disposed with directions"
OTHER = "Other"
# Fixed display order; the frontend colours each category by name.
OUTCOME_CATEGORIES = (ALLOWED, PARTLY_ALLOWED, DISMISSED, DIRECTIONS, OTHER)

_PARTLY = re.compile(r"\b(?:partly|partially|in\s+part)\s+allowed\b|\ballowed\s+(?:in\s+part|partly|partially)\b", re.I)
_DISMISSED = re.compile(r"\bdismiss(?:ed|al)\b|\brejected\b", re.I)
_ALLOWED = re.compile(r"\ballowed\b|\bset\s+aside\b|\bquashed\b", re.I)
_DIRECTED = re.compile(
    r"\bdisposed\s+of\b|\bdirections?\b|\bguidelines?\b|\brequirements\b|\bsafeguards\b|\bdirected\b|\bissued\b",
    re.I,
)


def classify_outcome(decision_type: str | None, outcome: str | None, has_directions: bool = False) -> str:
    """One of OUTCOME_CATEGORIES. The disposition (decision_type) is the
    court's own words and wins; the outcome summary is read next; a judgment
    that only lays down directions/guidelines (e.g. D.K. Basu, a writ
    petition disposed of with arrest guidelines) is "Disposed with directions"."""
    for is_disposition, text in ((True, decision_type or ""), (False, outcome or "")):
        if _PARTLY.search(text):
            return PARTLY_ALLOWED
        # "Appeal dismissed" and "dismissed the appeal" before "allowed", so
        # "not allowed" style summaries can't read as allowed.
        if _DISMISSED.search(text) and not _ALLOWED.search(text):
            return DISMISSED
        if _ALLOWED.search(text) and not re.search(r"\bnot\s+allowed\b", text, re.I):
            return ALLOWED
        if _DISMISSED.search(text):
            return DISMISSED
        if is_disposition and re.search(r"\bdisposed\s+of\b", text, re.I):
            return DIRECTIONS  # the court's own disposition; don't let the summary override it
    if has_directions or _DIRECTED.search(f"{decision_type or ''} {outcome or ''}"):
        return DIRECTIONS
    return OTHER


_INCL = re.compile(r"\s*\(incl\..*\)\s*$")


def provision_label(raw: str) -> str:
    """Drop the "(incl. …)" sub-clause note and tidy spacing."""
    return re.sub(r"\s+", " ", _INCL.sub("", raw or "")).strip()


def _labels(values) -> list[str]:
    """Distinct cleaned labels in first-seen order (a judgment counts once)."""
    out: list[str] = []
    for v in values or []:
        if isinstance(v, str):
            label = provision_label(v)
            if label and label not in out:
                out.append(label)
    return out


def _article_sort_key(label: str) -> tuple[int, str]:
    m = re.search(r"\d+", label)
    return (int(m.group(0)) if m else 10**6, label)


def outcome_shares(cases: list[dict]) -> list[dict]:
    """Share of judgments in each outcome category; the shares sum to 100."""
    total = len(cases)
    counts = Counter(
        classify_outcome(c.get("decision_type"), c.get("outcome"), bool(c.get("has_directions"))) for c in cases
    )
    return [
        {"category": cat, "count": counts[cat], "percentage": round(counts[cat] / total * 100, 1)}
        for cat in OUTCOME_CATEGORIES
        if counts[cat]
    ]


def _provision_counts(cases: list[dict]):
    """Per-judgment cleaned labels plus judgment counts per article / section."""
    per_case: list[tuple[dict, list[str], list[str]]] = []
    article_counts: Counter = Counter()
    section_counts: Counter = Counter()
    for c in cases:
        arts, secs = _labels(c.get("articles")), _labels(c.get("sections"))
        article_counts.update(arts)
        section_counts.update(secs)
        per_case.append((c, arts, secs))
    return per_case, article_counts, section_counts


def _ranked(counter: Counter, top_n: int) -> list[dict]:
    items = sorted(counter.items(), key=lambda kv: (-kv[1], _article_sort_key(kv[0])))
    return [{"name": n, "count": k} for n, k in items[:top_n]]


def top_provisions(cases: list[dict], *, top_n: int = 10) -> dict:
    """Most-cited articles, statutory provisions, and both combined (concepts)."""
    _, article_counts, section_counts = _provision_counts(cases)
    return {
        "top_articles": _ranked(article_counts, top_n),
        "top_provisions": _ranked(section_counts, top_n),
        "top_concepts": _ranked(article_counts + section_counts, top_n),
    }


def provision_graph(cases: list[dict], *, max_graph_cases: int = 24) -> dict:
    """Judgment <-> provision overlap graph. Judgments that cite at least one
    provision, the most connected first. Provisions shared by 2+ judgments are
    always kept; for each judgment its top few own provisions are kept so it
    isn't bare."""
    per_case, article_counts, section_counts = _provision_counts(cases)
    kind_of = {**{s: "section" for s in section_counts}, **{a: "article" for a in article_counts}}
    usage = article_counts + section_counts
    linked = [(c, arts + secs) for c, arts, secs in per_case if arts or secs]
    linked.sort(key=lambda x: (-sum(usage[p] > 1 for p in x[1]), -len(x[1])))
    linked = linked[:max_graph_cases]
    per_judgment_own = 4 if len(linked) <= 6 else 2

    keep: set[str] = set()
    for _, provs in linked:
        shared = [p for p in provs if usage[p] > 1]
        own = [p for p in provs if usage[p] == 1][:per_judgment_own]
        keep.update(shared + own)

    ordered = sorted(keep, key=lambda p: (-usage[p], _article_sort_key(p)))
    nodes = [
        {"id": f"case:{c['id']}", "type": "case", "label": c.get("name") or "Untitled judgment", "case_id": str(c["id"])}
        for c, _ in linked
    ]
    nodes += [
        {"id": f"prov:{p}", "type": kind_of.get(p, "section"), "label": p, "count": usage[p], "shared": usage[p] > 1}
        for p in ordered
    ]
    links = [
        {"source": f"case:{c['id']}", "target": f"prov:{p}"} for c, provs in linked for p in provs if p in keep
    ]
    shared = [{"name": p, "count": usage[p]} for p in ordered if usage[p] > 1]
    return {"nodes": nodes, "links": links, "shared": shared}


def corpus_insights(cases: list[dict], *, top_n: int = 10, max_graph_cases: int = 24) -> dict:
    """`cases`: [{id, name, decision_type, outcome, has_directions,
    sections: [..], articles: [..]}]. Counts are numbers of judgments."""
    return {
        "outcomes": outcome_shares(cases),
        **top_provisions(cases, top_n=top_n),
        "provision_graph": provision_graph(cases, max_graph_cases=max_graph_cases),
    }
