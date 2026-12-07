"""Automated audit of the DRAFT gold labels against the judgment text.

This does not replace human review; it catches mechanical annotation
errors (a quote not in its passage, a date not stated, an answer that does
not follow from the gold events, a 'supported' claim whose facts are not in
its passages) and lists the judgement calls a reviewer should look at.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from app.services.temporal.temporal_expressions import find_temporal_expressions, interval
from app.services.verification.verifier import fact_coverage, key_facts

DATA = Path(__file__).parent / "data"


def _norm(t: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", (t or "").lower()).split())


def _chunks(collection, case_id: str) -> dict[int, str]:
    got = collection.get(where={"case_id": case_id}, include=["documents", "metadatas"])
    return {int(m["chunk_index"]): " ".join(d.split()) for d, m in zip(got["documents"], got["metadatas"])}


def _iv(precision: str, value: str | None):
    return interval(precision if precision != "unknown" else None, value)


def audit_events(collection) -> dict[str, Any]:
    gold = json.loads((DATA / "event_gold.json").read_text(encoding="utf-8"))
    issues, notes = [], []
    for doc in gold["documents"]:
        chunks = _chunks(collection, doc["case_id"])
        evs = {e["id"]: e for e in doc["events"]}
        for e in doc["events"]:
            near = " ".join(chunks.get(i, "") for i in (e["chunk"] - 1, e["chunk"], e["chunk"] + 1))
            score = fuzz.partial_ratio(_norm(e["text"]), _norm(near))
            if score < 90:
                issues.append({"file": "event_gold", "id": e["id"], "problem": f"quoted text not found near passage {e['chunk']} (match {score:.0f})"})
            if e["date"]:
                stated = [t for t in find_temporal_expressions(e["text"], include_relative=False) if t.value_start]
                gi = _iv(e["precision"], e["date"])
                ok = any(gi and gi[0] <= t.value_start and (t.value_end or t.value_start) <= gi[1] for t in stated)
                ok = ok or bool(re.search(r"\bof\s+" + e["date"][:4], e["text"], re.I))  # case-number year
                if not ok:
                    issues.append({"file": "event_gold", "id": e["id"], "problem": f"date {e['date']} not stated in the quoted text"})
        for r in doc["relations"]:
            a, b = evs[r["a"]], evs[r["b"]]
            if r["basis"] == "dates":
                ia, ib = _iv(a["precision"], a["date"]), _iv(b["precision"], b["date"])
                derived = ("BEFORE" if ia[1] < ib[0] else "AFTER" if ia[0] > ib[1] else "UNDETERMINED") if ia and ib else "UNDETERMINED"
                if derived != r["relation"]:
                    issues.append({"file": "event_gold", "id": f"{r['a']}-{r['b']}", "problem": f"relation {r['relation']} but dates give {derived}"})
        # Judgement calls a reviewer should confirm.
        for e in doc["events"]:
            if re.search(r"\bno\.?\s*\d+.*\bof\s+\d{4}", e["text"], re.I):
                notes.append({"id": e["id"], "note": "filing dated by a case-number year (registration year, not a stated filing date)"})
            if "adjourned" in e["text"].lower():
                notes.append({"id": e["id"], "note": "a scheduled (adjourned-to) hearing counted as an event"})
            if e["text"].strip().lower() in ("leave granted.",):
                notes.append({"id": e["id"], "note": "'Leave granted' annotated as APPEAL_FILED"})
            if e["precision"] == "month" and re.search(r"\d+,\s*\d+\s+and\s+\d+", e["text"]):
                notes.append({"id": e["id"], "note": "several days collapsed into one month-precision event"})
    return {"issues": issues, "judgement_calls": notes}


def audit_temporal_qa() -> dict[str, Any]:
    gold = json.loads((DATA / "event_gold.json").read_text(encoding="utf-8"))
    qa = json.loads((DATA / "temporal_qa_gold.json").read_text(encoding="utf-8"))
    evs = {d["key"]: {e["id"]: e for e in d["events"]} for d in gold["documents"]}
    issues = []
    for q in qa["questions"]:
        g = q["gold"]
        if g["type"] == "gap_days":
            nums = [e for e in evs[q["doc"]].values() if e["precision"] == "day"]
            pairs = {abs((date.fromisoformat(a["date"]) - date.fromisoformat(b["date"])).days)
                     for a in nums for b in nums if a is not b}
            if g["value"] not in pairs:
                issues.append({"file": "temporal_qa_gold", "id": q["id"], "problem": f"{g['value']} days is not a difference of two gold day-dates"})
        if g["type"] == "date" and not any(e["date"] == g["value"] for e in evs[q["doc"]].values()):
            issues.append({"file": "temporal_qa_gold", "id": q["id"], "problem": f"date {g['value']} is no gold event's date"})
        if g["type"] in ("set", "sequence"):
            missing = [x for x in g["events"] if x not in evs[q["doc"]]]
            if missing:
                issues.append({"file": "temporal_qa_gold", "id": q["id"], "problem": f"unknown events {missing}"})
        if g["type"] == "sequence":
            ds = [_iv(evs[q["doc"]][x]["precision"], evs[q["doc"]][x]["date"]) for x in g["events"]]
            for i in range(len(ds) - 1):
                if ds[i] and ds[i + 1] and ds[i][0] > ds[i + 1][1]:
                    issues.append({"file": "temporal_qa_gold", "id": q["id"], "problem": f"sequence out of order at position {i}"})
    return {"issues": issues}


def audit_claims(collection) -> dict[str, Any]:
    spec = json.loads((DATA / "claims_gold.json").read_text(encoding="utf-8"))
    issues, notes = [], []
    for it in spec["items"]:
        chunks = _chunks(collection, spec["cases"][it["doc"]])
        text = " ".join(chunks.get(i, "") for i in it["chunks"])
        if not text:
            issues.append({"file": "claims_gold", "id": it["id"], "problem": "passages not found"})
            continue
        cov, missing = fact_coverage(key_facts(it["claim"]), text)
        if it["gold"] == "SUPPORTED" and cov < 1.0:
            notes.append({"id": it["id"], "note": f"SUPPORTED claim has facts not literally in the passages: {missing}"})
        if it["perturbation"] in ("date", "number") and cov == 1.0:
            issues.append({"file": "claims_gold", "id": it["id"], "problem": "perturbed fact is present in the passages"})
    return {"issues": issues, "judgement_calls": notes}


def audit_qa_benchmark(collection) -> dict[str, Any]:
    spec = json.loads((DATA / "qa_benchmark.json").read_text(encoding="utf-8"))
    issues = []
    texts = {k: _norm(" ".join(_chunks(collection, c["case_id"]).values())) for k, c in spec["cases"].items()}
    for q in spec["questions"]:
        for group in q.get("must_contain", []):
            if not any(_norm(alt) in texts[q["doc"]] for alt in group):
                issues.append({"file": "qa_benchmark", "id": q["id"], "problem": f"none of {group} occurs in the judgment"})
    return {"issues": issues}


def run(collection) -> dict[str, Any]:
    out = {
        "events_and_relations": audit_events(collection),
        "temporal_qa": audit_temporal_qa(),
        "claims": audit_claims(collection),
        "qa_benchmark": audit_qa_benchmark(collection),
    }
    out["total_issues"] = sum(len(v["issues"]) for v in out.values() if isinstance(v, dict))
    return out
