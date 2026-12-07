"""Ranking metrics over passage IDs.

All functions take the system's ranked list of passage IDs (best first) and
the set of passages a human verified as relevant. Duplicate IDs in a ranked
list count once (at their first, best position).
"""

from collections.abc import Iterable, Sequence


def _dedupe(ranked: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for pid in ranked:
        if pid not in seen:
            seen.add(pid)
            out.append(pid)
    return out


def _relevant(relevant: Iterable[str]) -> set[str]:
    rel = set(relevant)
    if not rel:
        raise ValueError("a question needs at least one relevant passage ID")
    return rel


def recall_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """Fraction of the relevant passages found in the top k."""
    if k <= 0:
        raise ValueError("k must be positive")
    rel = _relevant(relevant)
    return len(set(_dedupe(ranked)[:k]) & rel) / len(rel)


def first_relevant_rank(ranked: Sequence[str], relevant: Iterable[str], k: int | None = None) -> int | None:
    """1-based rank of the first relevant passage (within the top k, if given)."""
    rel = _relevant(relevant)
    for rank, pid in enumerate(_dedupe(ranked)[:k] if k else _dedupe(ranked), start=1):
        if pid in rel:
            return rank
    return None


def reciprocal_rank_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """1 / rank of the first relevant passage in the top k, else 0."""
    if k <= 0:
        raise ValueError("k must be positive")
    rank = first_relevant_rank(ranked, relevant, k)
    return 1.0 / rank if rank else 0.0


def ndcg_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """Binary-relevance nDCG@k: DCG of the top k over the DCG of an ideal
    ranking that puts min(|relevant|, k) relevant passages first."""
    import math

    if k <= 0:
        raise ValueError("k must be positive")
    rel = _relevant(relevant)
    dcg = sum(1.0 / math.log2(i + 2) for i, pid in enumerate(_dedupe(ranked)[:k]) if pid in rel)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(min(len(rel), k)))
    return dcg / idcg


def mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("no values to average")
    return sum(values) / len(values)
