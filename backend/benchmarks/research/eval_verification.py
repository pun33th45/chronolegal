"""Claim verification against data/claims_gold.json (DRAFT, AI-prepared).

Each gold claim is verified against its listed real passages, exactly as the
pipeline verifies an answer's claims, with the NLI method and with the
lexical fallback (an ablation of the semantic check)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.services.verification.claims import Claim
from app.services.verification.verifier import EvidencePassage, verify_claims
from benchmarks.research.metrics import per_class, prf

DATA = Path(__file__).parent / "data"
LABELS = ["SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED"]


def evaluate(collection, use_nli: bool) -> dict[str, Any]:
    spec = json.loads((DATA / "claims_gold.json").read_text(encoding="utf-8"))
    gold, pred, rows = [], [], []
    t0 = time.perf_counter()
    for item in spec["items"]:
        case_id = spec["cases"][item["doc"]]
        ids = [f"{case_id}__chunk_{i}" for i in item["chunks"]]
        got = collection.get(ids=ids, include=["documents"])
        text_by_id = dict(zip(got["ids"], got["documents"]))
        passages = [EvidencePassage(n + 1, " ".join(text_by_id[i].split()), case_id, item["doc"], i)
                    for n, i in enumerate(ids) if i in text_by_id]
        claim = Claim("C1", item["claim"], 0, len(item["claim"]), cited_documents=[1])
        r = verify_claims([claim], passages, use_nli=use_nli)[0]
        gold.append(item["gold"])
        pred.append(r["verification_status"])
        rows.append({"id": item["id"], "perturbation": item["perturbation"], "gold": item["gold"],
                     "predicted": r["verification_status"], "confidence": r["confidence"], "scores": r["scores"],
                     "missing_facts": r["missing_facts"], "method": r["method"]})
    elapsed = (time.perf_counter() - t0) * 1000
    # "Is the claim fully supported?" as a binary detection task, and the
    # complementary "detect unsupported" task.
    sup = prf(sum(1 for g, p in zip(gold, pred) if g == p == "SUPPORTED"),
              sum(1 for g, p in zip(gold, pred) if p == "SUPPORTED" and g != "SUPPORTED"),
              sum(1 for g, p in zip(gold, pred) if g == "SUPPORTED" and p != "SUPPORTED"))
    uns = prf(sum(1 for g, p in zip(gold, pred) if g == p == "UNSUPPORTED"),
              sum(1 for g, p in zip(gold, pred) if p == "UNSUPPORTED" and g != "UNSUPPORTED"),
              sum(1 for g, p in zip(gold, pred) if g == "UNSUPPORTED" and p != "UNSUPPORTED"))
    by_pert: dict[str, list[bool]] = {}
    for r in rows:
        by_pert.setdefault(r["perturbation"], []).append(r["gold"] == r["predicted"])
    confusion = {g: {p: sum(1 for a, b in zip(gold, pred) if a == g and b == p) for p in LABELS} for g in LABELS}
    return {
        "annotation_status": spec["annotation_status"],
        "method": rows[0]["method"] if rows else None,
        "n": len(rows),
        "three_way": per_class(gold, pred, LABELS),
        "supported_detection": sup,
        "unsupported_detection": uns,
        "accuracy_by_perturbation": {k: {"n": len(v), "accuracy": round(sum(v) / len(v), 4)} for k, v in sorted(by_pert.items())},
        "confusion": confusion,
        "latency_ms_per_claim": round(elapsed / max(1, len(rows)), 1),
        "rows": rows,
    }
