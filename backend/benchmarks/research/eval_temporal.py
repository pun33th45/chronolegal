"""Event extraction, temporal relation classification and temporal QA.

Real judgments: gold from data/event_gold.json and data/temporal_qa_gold.json
(DRAFT, AI-prepared — reported as such). Synthetic judgments: gold by
construction (synthetic.py). Predictions come from the production code
(app.services.temporal) run on the same passages the app indexes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.services.temporal.reasoning import _Order, answer_temporal_question
from app.services.temporal.store import build_from_chunks
from benchmarks.research import synthetic
from benchmarks.research.metrics import align_events, in_ranges, pairwise_order_accuracy, per_class, prf, set_prf

DATA = Path(__file__).parent / "data"
RELATION_LABELS = ["BEFORE", "AFTER", "SIMULTANEOUS", "INCLUDES", "DURING", "OVERLAP", "UNDETERMINED"]
_ANSWERED = {"answered", "answered_with_conflicts", "answered_empty"}


def _pred_in_scope(graph: dict, ranges: list[list[int]] | None) -> list[dict]:
    return [e for e in graph["events"] if e["narrative_scope"] == "this_case"
            and (ranges is None or in_ranges(e["source_passage"].get("chunk_index"), ranges))]


def extraction_scores(gold: list[dict], pred: list[dict]) -> dict[str, Any]:
    out = {}
    for mode, strict in (("strict", True), ("lenient", False)):
        al = align_events(gold, pred, strict=strict)
        out[mode] = prf(len(al), len(pred) - len(al), len(gold) - len(al))
    al = align_events(gold, pred, strict=False)
    out["missed"] = [g["id"] for g in gold if g["id"] not in al]
    matched = {p["event_id"] for p in al.values()}
    out["spurious"] = [f'{p["event_id"]}:{p["event_type"]}:{p["event_date"]}' for p in pred if p["event_id"] not in matched]
    return out


def relation_predictions(pairs: list[tuple[str, str, str]], graph: dict, alignment: dict[str, dict]) -> tuple[list[str], list[str]]:
    events = [e for e in graph["events"] if e["narrative_scope"] == "this_case"]
    ids = {e["event_id"] for e in events}
    order = _Order(events, [r for r in graph["relations"] if r["source"] in ids and r["target"] in ids])
    gold, pred = [], []
    for a, b, label in pairs:
        gold.append(label)
        pa, pb = alignment.get(a), alignment.get(b)
        if pa is None or pb is None:
            pred.append("MISSING")
            continue
        rel, _ = order.relation(pa["event_id"], pb["event_id"])
        pred.append(rel or "UNDETERMINED")
    return gold, pred


def qa_outcome(q: dict, graph: dict, alignment: dict[str, dict]) -> dict[str, Any]:
    r = answer_temporal_question(q["question"], graph)
    g = q["gold"]
    back = {p["event_id"]: gid for gid, p in alignment.items()}
    pred_ids = {back.get(e["event_id"], "pred:" + e["event_id"]) for e in r["events"]}
    res: dict[str, Any] = {"id": q["id"], "kind": q.get("kind"), "question": q["question"], "status": r["status"],
                           "gold": g, "anchors": [(a["phrase"], a["event_id"]) for a in r["anchors"]]}
    t = g["type"]
    if t == "set":
        gs = set(g["events"])
        res["set"] = set_prf(gs, pred_ids)
        res["correct"] = r["status"] in _ANSWERED and pred_ids == gs
        res["predicted"] = sorted(pred_ids)
    elif t == "relation":
        rel = (r.get("relation") or {}).get("relation") if r["status"] not in ("anchor_not_found", "no_events") else "NOT_FOUND"
        rel = rel or "UNDETERMINED"
        res["predicted"] = rel
        res["correct"] = rel == g["value"] and ("answer" not in g or (r.get("relation") or {}).get("answer") == g["answer"])
    elif t == "gap_days":
        gap = r.get("gap") or {}
        res["predicted"] = gap.get("days") if gap.get("exact") else gap
        res["correct"] = bool(gap.get("exact")) and abs(gap.get("days", -1)) == g["value"]
    elif t == "gap_inexact":
        gap = r.get("gap") or {}
        res["predicted"] = gap
        res["correct"] = bool(gap.get("computable")) and gap.get("exact") is False
    elif t == "date":
        ev = r["events"][0] if r["events"] else {}
        res["predicted"] = ev.get("event_date")
        res["correct"] = r["status"] in _ANSWERED and ev.get("event_date") == g["value"]
    elif t == "date_within":
        from benchmarks.research.metrics import date_interval

        ev = r["events"][0] if r["events"] else {}
        res["predicted"] = ev.get("event_date")
        gi = date_interval(g["precision"], g["value"])
        pi = date_interval(ev.get("date_precision"), ev.get("event_date")) if ev else None
        res["correct"] = bool(r["status"] in _ANSWERED and gi and pi and gi[0] <= pi[0] and pi[1] <= gi[1])
    elif t == "date_inferred":
        ev = r["events"][0] if r["events"] else {}
        res["predicted"] = ev.get("inferred_date")
        res["correct"] = ev.get("event_date") is None and ev.get("inferred_date") == g["value"]
    elif t == "no_date":
        res["predicted"] = r["status"]
        res["correct"] = r["status"] == "insufficient_dates"
    elif t == "unanswerable":
        res["predicted"] = r["status"]
        res["correct"] = r["status"] == "anchor_not_found"
    elif t == "sequence":
        pos = {back[e["event_id"]]: i for i, e in enumerate(r["events"]) if e["event_id"] in back}
        acc = pairwise_order_accuracy(g["events"], pos)
        res["pairwise_order_accuracy"] = round(acc, 4)
        res["coverage"] = round(sum(1 for x in g["events"] if x in pos) / len(g["events"]), 4)
        res["correct"] = acc == 1.0
    return res


def summarise_qa(outcomes: list[dict]) -> dict[str, Any]:
    by_kind: dict[str, list[bool]] = {}
    for o in outcomes:
        by_kind.setdefault(o["kind"] or "?", []).append(bool(o["correct"]))
    sets = [o["set"] for o in outcomes if "set" in o]
    tp = sum(s["tp"] for s in sets)
    fp = sum(s["fp"] for s in sets)
    fn = sum(s["fn"] for s in sets)
    rel = [o for o in outcomes if o["gold"]["type"] == "relation"]
    return {
        "n": len(outcomes),
        "accuracy": round(sum(o["correct"] for o in outcomes) / len(outcomes), 4) if outcomes else None,
        "accuracy_by_kind": {k: {"n": len(v), "accuracy": round(sum(v) / len(v), 4)} for k, v in sorted(by_kind.items())},
        "set_answers_micro": prf(tp, fp, fn),
        "order_questions": per_class([o["gold"]["value"] for o in rel], [o["predicted"] for o in rel],
                                     RELATION_LABELS + ["NOT_FOUND"]) if rel else None,
    }


def evaluate_heldout(collection) -> dict[str, Any]:
    """Hussainara Khatoon: annotated before its extractor output was seen."""
    spec = json.loads((DATA / "heldout_gold.json").read_text(encoding="utf-8"))
    res = evaluate_real(collection, gold=spec, qa={"questions": spec["questions"]})
    res["held_out"] = spec["held_out"]
    return res


def evaluate_real(collection, gold: dict | None = None, qa: dict | None = None) -> dict[str, Any]:
    gold = gold or json.loads((DATA / "event_gold.json").read_text(encoding="utf-8"))
    qa = qa or json.loads((DATA / "temporal_qa_gold.json").read_text(encoding="utf-8"))
    out: dict[str, Any] = {"annotation_status": gold["annotation_status"], "documents": {}}
    all_g, all_p, rel_g, rel_p, qa_out = [], [], [], [], []
    graphs, aligns = {}, {}
    for doc in gold["documents"]:
        got = collection.get(where={"case_id": doc["case_id"]}, include=["documents", "metadatas"])
        graph = build_from_chunks(doc["case_id"], list(zip(got["documents"], got["metadatas"])))
        pred = _pred_in_scope(graph, doc["annotated_chunks"])
        ext = extraction_scores(doc["events"], pred)
        al = align_events(doc["events"], [e for e in graph["events"] if e["narrative_scope"] == "this_case"], strict=False)
        g, p = relation_predictions([(r["a"], r["b"], r["relation"]) for r in doc["relations"]], graph, al)
        rel_g += g
        rel_p += p
        graphs[doc["key"]], aligns[doc["key"]] = graph, al
        all_g += [dict(x, _doc=doc["key"]) for x in doc["events"]]
        all_p += pred
        out["documents"][doc["key"]] = {"extraction": ext, "relations": per_class(g, p, RELATION_LABELS + ["MISSING"]),
                                        "gold_events": len(doc["events"]), "predicted_events_in_scope": len(pred),
                                        "graph_stats": graph["stats"]}
    tp = sum(d["extraction"]["lenient"]["tp"] for d in out["documents"].values())
    fp = sum(d["extraction"]["lenient"]["fp"] for d in out["documents"].values())
    fn = sum(d["extraction"]["lenient"]["fn"] for d in out["documents"].values())
    tps = sum(d["extraction"]["strict"]["tp"] for d in out["documents"].values())
    fps = sum(d["extraction"]["strict"]["fp"] for d in out["documents"].values())
    fns = sum(d["extraction"]["strict"]["fn"] for d in out["documents"].values())
    out["extraction_micro"] = {"strict": prf(tps, fps, fns), "lenient": prf(tp, fp, fn)}
    out["relations"] = per_class(rel_g, rel_p, RELATION_LABELS + ["MISSING"])
    for q in qa["questions"]:
        qa_out.append(qa_outcome(q, graphs[q["doc"]], aligns[q["doc"]]))
    out["qa"] = summarise_qa(qa_out)
    out["qa_outcomes"] = qa_out
    return out


def evaluate_synthetic(n_docs: int = 40, seed: int = 7) -> dict[str, Any]:
    docs = synthetic.generate(n_docs, seed)
    tps = fps = fns = tpl = fpl = fnl = 0
    rel_g, rel_p, qa_out = [], [], []
    cited_leaks = 0
    for d in docs:
        graph = build_from_chunks(d.case_id, d.chunks)
        gold = synthetic.gold_events_as_dicts(d)
        pred = [e for e in graph["events"] if e["narrative_scope"] == "this_case"]
        cited_leaks += sum(1 for e in pred if e["event_date"] and e["event_date"][:4] < "1990")
        s = extraction_scores(gold, pred)
        tps, fps, fns = tps + s["strict"]["tp"], fps + s["strict"]["fp"], fns + s["strict"]["fn"]
        tpl, fpl, fnl = tpl + s["lenient"]["tp"], fpl + s["lenient"]["fp"], fnl + s["lenient"]["fn"]
        al = align_events(gold, pred, strict=False)
        g, p = relation_predictions([(a, b, lab) for (a, b), lab in d.relations.items()], graph, al)
        rel_g += g
        rel_p += p
        qa_out += [qa_outcome(q, graph, al) for q in d.questions]
    return {
        "documents": len(docs), "seed": seed,
        "gold_events": sum(len(d.events) for d in docs),
        "extraction_micro": {"strict": prf(tps, fps, fns), "lenient": prf(tpl, fpl, fnl)},
        "cited_precedent_events_leaked": cited_leaks,
        "relations": per_class(rel_g, rel_p, RELATION_LABELS + ["MISSING"]),
        "qa": summarise_qa(qa_out),
        "qa_failures": [o for o in qa_out if not o["correct"]][:40],
    }
