"""Metrics and uncertainty used by the suites.

nDCG@k uses binary relevance (a passage is relevant or not, as labelled).
Differences between two systems are paired by question: the 95% interval is
a percentile bootstrap over questions with a fixed seed, so it is
reproducible. A difference is called a clear win only when the whole
interval is on one side of zero, and only with at least MIN_PAIRS paired
questions (a bootstrap over a handful of questions is not evidence) — with
small samples that is deliberately conservative.
"""

import math
import random
import statistics
from collections.abc import Iterable, Sequence

from benchmarks.retrieval.metrics import _dedupe, _relevant

BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 20261026
MIN_PAIRS = 10
# A bound within this of zero is zero: bootstrap means of tied differences can
# land a hair above 0 by floating-point rounding (seen: 1.7e-17), which must not
# count as a clear win.
ZERO_TOLERANCE = 1e-9


def ndcg_at_k(ranked: Sequence[str], relevant: Iterable[str], k: int) -> float:
    """Binary-relevance nDCG@k: DCG of the ranking over the DCG of an ideal
    ranking that puts min(|relevant|, k) relevant passages first."""
    if k <= 0:
        raise ValueError("k must be positive")
    rel = _relevant(relevant)
    dcg = sum(1.0 / math.log2(i + 2) for i, pid in enumerate(_dedupe(ranked)[:k]) if pid in rel)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(len(rel), k)))
    return dcg / ideal


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile (the runner's definition: rank ceil(p * n))."""
    if not values:
        raise ValueError("no values")
    v = sorted(values)
    return v[min(len(v), max(1, math.ceil(p * len(v)))) - 1]


def paired_bootstrap(a: Sequence[float], b: Sequence[float], *, resamples: int = BOOTSTRAP_RESAMPLES,
                     seed: int = BOOTSTRAP_SEED, level: float = 0.95) -> dict:
    """Mean of (b - a) over paired observations with a percentile bootstrap
    interval. Returns n, mean difference, interval and how many pairs b won,
    lost and tied."""
    if len(a) != len(b):
        raise ValueError("paired samples must have the same length")
    if not a:
        raise ValueError("no paired observations")
    diffs = [y - x for x, y in zip(a, b)]
    n = len(diffs)
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(diffs, k=n)) for _ in range(resamples))
    lo = means[int(math.floor((1 - level) / 2 * resamples))]
    hi = means[min(resamples - 1, int(math.ceil((1 + level) / 2 * resamples)) - 1)]
    return {
        "n": n,
        "mean_difference": statistics.fmean(diffs),
        "ci_low": lo,
        "ci_high": hi,
        "level": level,
        "wins": sum(1 for d in diffs if d > 0),
        "losses": sum(1 for d in diffs if d < 0),
        "ties": sum(1 for d in diffs if d == 0),
    }


def verdict(ci: dict, higher_is_better: bool = True) -> str:
    """'better' / 'worse' when the interval excludes zero (for the second
    system), 'insufficient_data' below MIN_PAIRS pairs, else 'inconclusive'."""
    if ci["n"] < MIN_PAIRS:
        return "insufficient_data"
    lo, hi = ci["ci_low"], ci["ci_high"]
    if not higher_is_better:
        lo, hi = -hi, -lo
    if lo > ZERO_TOLERANCE:
        return "better"
    if hi < -ZERO_TOLERANCE:
        return "worse"
    return "inconclusive"


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float | None:
    """Agreement between two raters on the same items, corrected for chance.
    None when it is undefined (no items, or both raters used one label)."""
    if len(a) != len(b) or not a:
        return None
    labels = set(a) | set(b)
    n = len(a)
    observed = sum(1 for x, y in zip(a, b) if x == y) / n
    expected = sum((a.count(lab) / n) * (b.count(lab) / n) for lab in labels)
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)
