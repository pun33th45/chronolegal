"""Metrics and gold/prediction alignment for the research evaluation."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date

from app.services.temporal.temporal_expressions import interval


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "tp": tp, "fp": fp, "fn": fn}


def per_class(gold: Sequence[str], pred: Sequence[str], labels: Iterable[str] | None = None) -> dict:
    """Accuracy, per-label P/R/F1 and macro-F1 (over labels present in gold)."""
    labels = list(labels) if labels is not None else sorted(set(gold))
    out: dict = {"n": len(gold), "accuracy": round(sum(g == p for g, p in zip(gold, pred)) / len(gold), 4) if gold else None}
    per = {}
    for lab in labels:
        tp = sum(1 for g, p in zip(gold, pred) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(gold, pred) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(gold, pred) if g == lab and p != lab)
        per[lab] = prf(tp, fp, fn)
    out["per_label"] = per
    present = [lab for lab in labels if any(g == lab for g in gold)]
    out["macro_f1"] = round(sum(per[lab]["f1"] for lab in present) / len(present), 4) if present else None
    return out


def date_interval(precision: str | None, value: str | None) -> tuple[date, date] | None:
    return interval(precision if precision != "unknown" else None, value)


def dates_strict_equal(g: dict, p: dict) -> bool:
    return (g.get("date") or None) == (p.get("event_date") or None) and (
        g.get("date") is None or g.get("precision") == p.get("date_precision")
    )


def dates_compatible(g: dict, p: dict) -> bool:
    """Lenient: both undated, or the predicted span lies within the gold span
    or vice versa (e.g. gold 'July 1986', predicted '22 July 1986')."""
    gi = date_interval(g.get("precision"), g.get("date"))
    pi = date_interval(p.get("date_precision"), p.get("event_date"))
    if gi is None or pi is None:
        return gi is None and pi is None
    return (gi[0] <= pi[0] and pi[1] <= gi[1]) or (pi[0] <= gi[0] and gi[1] <= pi[1])


def align_events(gold: list[dict], pred: list[dict], strict: bool, chunk_window: int = 1) -> dict[str, dict]:
    """Greedy one-to-one alignment of gold events to predicted events.
    A pair matches if the event types are equal, the dates match (strictly
    or leniently) and the passages are at most ``chunk_window`` apart.
    Returns {gold id: predicted event}."""
    pairs = []
    for g in gold:
        for p in pred:
            if p["event_type"] != g["type"]:
                continue
            ok = dates_strict_equal(g, p) if strict else dates_compatible(g, p)
            if not ok:
                continue
            pc = p["source_passage"].get("chunk_index")
            dist = abs((pc if pc is not None else -99) - g["chunk"])
            if g.get("date") is None and dist > chunk_window:
                continue  # undated events can only be matched by place
            if g.get("date") is not None and dist > max(chunk_window, 3):
                continue
            pairs.append((dist, g["id"], p["event_id"], g, p))
    pairs.sort(key=lambda x: (x[0], x[1]))
    used_g: set[str] = set()
    used_p: set[str] = set()
    out: dict[str, dict] = {}
    for _, gid, pid, g, p in pairs:
        if gid in used_g or pid in used_p:
            continue
        used_g.add(gid)
        used_p.add(pid)
        out[gid] = p
    return out


def in_ranges(chunk: int | None, ranges: list[list[int]]) -> bool:
    return chunk is not None and any(lo <= chunk <= hi for lo, hi in ranges)


def set_prf(gold: set[str], pred: set[str]) -> dict[str, float]:
    tp = len(gold & pred)
    return prf(tp, len(pred - gold), len(gold - pred))


def pairwise_order_accuracy(gold_order: list[str], pred_position: dict[str, int]) -> float:
    """Share of gold pairs (i before j) the prediction orders the same way;
    a gold event missing from the prediction makes its pairs wrong."""
    total = correct = 0
    for i in range(len(gold_order)):
        for j in range(i + 1, len(gold_order)):
            total += 1
            a, b = gold_order[i], gold_order[j]
            if a in pred_position and b in pred_position and pred_position[a] < pred_position[b]:
                correct += 1
    return correct / total if total else 0.0
