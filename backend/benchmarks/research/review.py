"""Human review of the gold labels.

export  -> one CSV per label set (UTF-8 with BOM, opens in Excel/LibreOffice/
           Google Sheets) with the label, the supporting passage text from the
           index, and empty columns for the reviewer:
             verdict     correct | incorrect | uncertain
             correction  only for 'incorrect': field=value; field=value
                         (e.g. "date=1983-04-17; precision=day" or "gold=UNSUPPORTED")
             notes       free text
import  -> records every verdict in the gold files ("human_review" on each item)
           and in review_log.json; applies a correction ONLY where the reviewer
           wrote one, logging old and new values in the file's changelog.
           Labels are never changed from model output. A file becomes
           "HUMAN-REVIEWED" only when every item has a verdict.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import Any

DATA = Path(__file__).parent / "data"
VERDICTS = {"correct", "incorrect", "uncertain"}
REVIEW_COLS = ["verdict", "correction", "notes"]
# Fields a reviewer may correct, per item kind.
EDITABLE = {
    "event": {"type", "date", "precision", "chunk", "text"},
    "relation": {"relation", "basis", "evidence"},
    "question": {"question"},
    "claim": {"claim", "gold", "chunks"},
    "e2e": {"question", "expect_date", "expect_relation"},
}


def _chunks(collection, case_id: str) -> dict[int, str]:
    got = collection.get(where={"case_id": case_id}, include=["documents", "metadatas"])
    return {int(m["chunk_index"]): " ".join(d.split()) for d, m in zip(got["documents"], got["metadatas"])}


def _write(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header + REVIEW_COLS)
        for r in rows:
            w.writerow([("" if v is None else json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                        for v in r] + ["", "", ""])


def export(collection, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    files = []
    ev_rows, rel_rows = [], []
    for name, set_label in (("event_gold.json", "development"), ("heldout_gold.json", "held-out")):
        spec = json.loads((DATA / name).read_text(encoding="utf-8"))
        for doc in spec["documents"]:
            chunks = _chunks(collection, doc["case_id"])
            evs = {e["id"]: e for e in doc["events"]}
            for e in doc["events"]:
                ev_rows.append([f"{name}#{e['id']}", set_label, doc["case_name"], e["id"], e["type"], e["date"],
                                e["precision"], e["chunk"], e["text"], chunks.get(e["chunk"], "(passage not found)")])
            for r in doc["relations"]:
                a, b = evs[r["a"]], evs[r["b"]]
                rel_rows.append([f"{name}#{r['a']}-{r['b']}", set_label, doc["case_name"],
                                 f"{r['a']} {a['type']} {a['date'] or 'undated'}: {a['text']}", r["relation"],
                                 f"{r['b']} {b['type']} {b['date'] or 'undated'}: {b['text']}", r["basis"], r.get("evidence", "")])
    p = out / "1_events.csv"
    _write(p, ["key", "set", "judgment", "event_id", "type", "date", "precision", "passage", "quoted_text", "passage_text"], ev_rows)
    files.append(p)
    p = out / "2_relations.csv"
    _write(p, ["key", "set", "judgment", "event_a", "relation (a is ... b)", "event_b", "basis", "evidence"], rel_rows)
    files.append(p)

    q_rows = []
    gold = json.loads((DATA / "event_gold.json").read_text(encoding="utf-8"))
    held = json.loads((DATA / "heldout_gold.json").read_text(encoding="utf-8"))
    evs = {d["key"]: {e["id"]: e for e in d["events"]} for d in gold["documents"] + held["documents"]}
    names = {d["key"]: d["case_name"] for d in gold["documents"] + held["documents"]}
    qa = json.loads((DATA / "temporal_qa_gold.json").read_text(encoding="utf-8"))
    for fname, qs in (("temporal_qa_gold.json", qa["questions"]), ("heldout_gold.json", held["questions"])):
        for q in qs:
            g = q["gold"]
            if "events" in g:
                ans = "; ".join(f"{x} ({evs[q['doc']][x]['date'] or 'undated'}) {evs[q['doc']][x]['text']}" for x in g["events"])
            else:
                ans = json.dumps(g, ensure_ascii=False)
            q_rows.append([f"{fname}#{q['id']}", "held-out" if fname.startswith("heldout") else "development",
                           names[q["doc"]], q["id"], q["kind"], q["question"], g["type"], ans])
    p = out / "3_temporal_questions.csv"
    _write(p, ["key", "set", "judgment", "id", "kind", "question", "answer_type", "expected_answer"], q_rows)
    files.append(p)

    claims = json.loads((DATA / "claims_gold.json").read_text(encoding="utf-8"))
    c_rows = []
    for it in claims["items"]:
        chunks = _chunks(collection, claims["cases"][it["doc"]])
        text = " || ".join(f"[{i}] {chunks.get(i, '(missing)')}" for i in it["chunks"])
        c_rows.append([f"claims_gold.json#{it['id']}", it["doc"], it["id"], it["claim"], it["gold"], it["perturbation"], text])
    p = out / "4_claims.csv"
    _write(p, ["key", "judgment", "id", "claim", "gold_label", "construction", "passages"], c_rows)
    files.append(p)

    e2e = json.loads((DATA / "qa_benchmark.json").read_text(encoding="utf-8"))
    e_rows = []
    for q in e2e["questions"]:
        exp = {k: v for k, v in q.items() if k.startswith(("must_", "expect_"))} or "the answer should decline / say it is not stated"
        e_rows.append([f"qa_benchmark.json#{q['id']}", e2e["cases"][q["doc"]]["case_name"], q["id"], q["category"],
                       q["question"], exp])
    p = out / "5_end_to_end_questions.csv"
    _write(p, ["key", "judgment", "id", "category", "question", "expected"], e_rows)
    files.append(p)
    return files


def _parse_correction(text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for part in filter(None, (p.strip() for p in (text or "").split(";"))):
        if "=" not in part:
            raise ValueError(f"correction '{part}' is not field=value")
        k, v = (s.strip() for s in part.split("=", 1))
        if v.lower() in ("null", "none", ""):
            out[k] = None
        elif v.lstrip("-").isdigit():
            out[k] = int(v)
        elif v.startswith("["):
            out[k] = json.loads(v)
        else:
            out[k] = v
    return out


def _find(key: str) -> tuple[Path, dict, dict, str]:
    """(file, spec, item, kind) for a CSV key like 'event_gold.json#R9'."""
    fname, ident = key.split("#", 1)
    path = DATA / fname
    spec = json.loads(path.read_text(encoding="utf-8"))
    if fname in ("event_gold.json", "heldout_gold.json"):
        for d in spec["documents"]:
            for e in d["events"]:
                if e["id"] == ident:
                    return path, spec, e, "event"
            for r in d["relations"]:
                if f"{r['a']}-{r['b']}" == ident:
                    return path, spec, r, "relation"
        for q in spec.get("questions", []):
            if q["id"] == ident:
                return path, spec, q, "question"
    if fname == "temporal_qa_gold.json":
        return path, spec, next(q for q in spec["questions"] if q["id"] == ident), "question"
    if fname == "claims_gold.json":
        return path, spec, next(i for i in spec["items"] if i["id"] == ident), "claim"
    if fname == "qa_benchmark.json":
        return path, spec, next(q for q in spec["questions"] if q["id"] == ident), "e2e"
    raise KeyError(key)


def import_review(folder: Path, reviewer: str) -> dict[str, Any]:
    """Apply completed review CSVs. Raises on invalid verdicts or corrections
    before writing anything."""
    today = date.today().isoformat()
    pending: list[tuple[str, dict]] = []
    for csv_path in sorted(folder.glob("*.csv")):
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                v = (row.get("verdict") or "").strip().lower()
                if not v:
                    continue
                if v not in VERDICTS:
                    raise ValueError(f"{csv_path.name} {row['key']}: verdict '{v}' is not one of {sorted(VERDICTS)}")
                corr = _parse_correction(row.get("correction", ""))
                if corr and v != "incorrect":
                    raise ValueError(f"{csv_path.name} {row['key']}: a correction needs verdict 'incorrect'")
                pending.append((row["key"], {"verdict": v, "correction": corr, "notes": row.get("notes", "").strip()}))

    specs: dict[Path, dict] = {}
    log = []
    for key, rev in pending:
        path, _, _, kind = _find(key)
        spec = specs.setdefault(path, json.loads(path.read_text(encoding="utf-8")))
        # re-find inside the cached spec so all edits land in one object
        item = _locate(spec, key.split("#", 1)[1], kind)
        bad = set(rev["correction"]) - EDITABLE[kind]
        if bad:
            raise ValueError(f"{key}: fields {sorted(bad)} cannot be corrected for a {kind}")
        changes = {}
        for k, new in rev["correction"].items():
            changes[k] = {"old": item.get(k), "new": new}
            item[k] = new
        item["human_review"] = {"verdict": rev["verdict"], "notes": rev["notes"], "reviewer": reviewer, "date": today}
        if changes:
            spec.setdefault("changelog", []).append({"date": today, "id": key, "change": changes, "by": reviewer,
                                                     "source": "human review"})
        log.append({"key": key, **rev, "applied_changes": changes})

    status = {}
    for path, spec in specs.items():
        items = _all_items(spec)
        reviewed = sum(1 for i in items if "human_review" in i)
        if reviewed == len(items):
            spec["annotation_status"] = "HUMAN-REVIEWED"
            spec["reviewed_by"] = reviewer
        else:
            spec["annotation_status"] = f"DRAFT - HUMAN REVIEW IN PROGRESS ({reviewed}/{len(items)} items)"
        path.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
        status[path.name] = spec["annotation_status"]
    (folder / "review_log.json").write_text(json.dumps({"reviewer": reviewer, "date": today, "entries": log,
                                                        "status": status}, indent=1, ensure_ascii=False),
                                             encoding="utf-8")
    return {"recorded": len(log), "corrections": sum(1 for x in log if x["applied_changes"]), "status": status}


def _all_items(spec: dict) -> list[dict]:
    if "documents" in spec:
        out = [x for d in spec["documents"] for x in d["events"] + d["relations"]]
        return out + spec.get("questions", [])
    return spec.get("items") or spec.get("questions") or []


def _locate(spec: dict, ident: str, kind: str) -> dict:
    if kind == "event":
        return next(e for d in spec["documents"] for e in d["events"] if e["id"] == ident)
    if kind == "relation":
        return next(r for d in spec["documents"] for r in d["relations"] if f"{r['a']}-{r['b']}" == ident)
    if kind == "claim":
        return next(i for i in spec["items"] if i["id"] == ident)
    return next(q for q in spec["questions"] if q["id"] == ident)
