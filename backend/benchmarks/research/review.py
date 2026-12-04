"""Human review of the gold labels.

export  -> one CSV per label set (UTF-8 with BOM, opens in Excel/LibreOffice/
           Google Sheets) with the label, the supporting passage text from the
           index, and empty columns for the reviewer:
             verdict     correct | incorrect | uncertain
             correction  required for 'incorrect', forbidden otherwise:
                         field=value; field=value
                         (e.g. "date=1983-04-17; precision=day" or "gold=UNSUPPORTED")
             notes       free text
import  -> validates EVERY row first (verdicts, keys, duplicate keys, unexpected
           CSV files, correction fields and values) and writes nothing if any
           row is invalid. Then, unless it is a dry run:
             * backs up the gold files it is about to change,
             * appends one entry per verdict to the item's "review_history"
               (reviewer, review date, import date, verdict, correction, notes),
             * applies a correction only for 'incorrect', recording the
               AI-drafted original value once in "ai_draft_original" and every
               change in the file's changelog,
             * appends the import to review_log.json.
           Re-importing the same rows is a no-op. 'uncertain' never counts as
           reviewed: a file is "HUMAN-REVIEWED" only when every item's latest
           verdict is correct or incorrect-with-correction.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import re
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

DATA = Path(__file__).parent / "data"
VERDICTS = {"correct", "incorrect", "uncertain"}
REVIEW_COLS = ["verdict", "correction", "notes"]
GOLD_FILES = ["event_gold.json", "heldout_gold.json", "temporal_qa_gold.json", "claims_gold.json", "qa_benchmark.json"]
# review CSV -> (kind of every row, gold files its keys may point to)
CSV_FILES = {
    "1_events.csv": ("event", ("event_gold.json", "heldout_gold.json")),
    "2_relations.csv": ("relation", ("event_gold.json", "heldout_gold.json")),
    "3_temporal_questions.csv": ("question", ("temporal_qa_gold.json", "heldout_gold.json")),
    "4_claims.csv": ("claim", ("claims_gold.json",)),
    "5_end_to_end_questions.csv": ("e2e", ("qa_benchmark.json",)),
}
TRACKING = Path("tracking") / "review_tracking.csv"
STATUSES = ("confirmed", "corrected", "uncertain", "unreviewed")


# --------------------------------------------------------------------------- export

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


# --------------------------------------------------------------------------- correction parsing

def _split_parts(text: str) -> list[str]:
    """Split on ';' except inside "double quotes", [brackets] or {braces}."""
    parts, buf, depth, quoted, esc = [], [], 0, False, False
    for ch in text:
        if quoted:
            buf.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                quoted = False
            continue
        if ch == '"':
            quoted = True
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if quoted:
        raise ValueError('unclosed double quote')
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _parse_correction(text: str) -> dict[str, Any]:
    """'field=value; field=value' -> {field: raw value}. A value may be
    "quoted" (to contain ';'), a JSON list/object, or null. Other values stay
    strings: typing is done per field by _FIELDS, never guessed (so a year
    like 1983 stays the string "1983")."""
    out: dict[str, Any] = {}
    for part in _split_parts(text or ""):
        if "=" not in part:
            raise ValueError(f"'{part}' is not field=value")
        k, v = (s.strip() for s in part.split("=", 1))
        if not k:
            raise ValueError(f"'{part}' has no field name")
        if k in out:
            raise ValueError(f"field '{k}' given twice")
        if v.lower() in ("null", "none", ""):
            out[k] = None
        elif v[0] in '"[{':
            try:
                out[k] = json.loads(v)
            except json.JSONDecodeError as e:
                raise ValueError(f"value of '{k}' is not valid JSON/quoted text: {e.msg}") from None
        else:
            out[k] = v
    return out


# --------------------------------------------------------------------------- field validation

_DATE_RE = {"day": r"\d{4}-\d{2}-\d{2}", "month": r"\d{4}-\d{2}", "year": r"\d{4}"}


def _valid_date(s: str, precision: str | None = None) -> bool:
    for p, pat in _DATE_RE.items():
        if (precision in (None, p)) and re.fullmatch(pat, s):
            try:
                datetime.strptime(s, {"day": "%Y-%m-%d", "month": "%Y-%m", "year": "%Y"}[p])
                return True
            except ValueError:
                return False
    return False


def _str(v):
    if not isinstance(v, str) or not v.strip():
        raise ValueError("must be non-empty text")
    return v.strip()


def _opt(conv):
    return lambda v: None if v is None else conv(v)


def _enum(*allowed, case=str.upper):
    def conv(v):
        if not isinstance(v, str) or case(v.strip()) not in allowed:
            raise ValueError(f"must be one of {list(allowed)}")
        return case(v.strip())
    return conv


def _int(v):
    if isinstance(v, int) and not isinstance(v, bool):
        n = v
    elif isinstance(v, str) and re.fullmatch(r"\d+", v.strip()):
        n = int(v)
    else:
        raise ValueError("must be a whole number")
    if n < 0:
        raise ValueError("must not be negative")
    return n


def _list(conv):
    def inner(v):
        if isinstance(v, str):
            v = [x.strip() for x in v.split(",") if x.strip()]
        if not isinstance(v, list) or not v:
            raise ValueError("must be a non-empty list (comma-separated or JSON)")
        return [conv(x) for x in v]
    return inner


def _date(v):
    v = _str(v)
    if not _valid_date(v):
        raise ValueError("must be a date YYYY-MM-DD, YYYY-MM or YYYY")
    return v


def _day(v):
    v = _str(v)
    if not _valid_date(v, "day"):
        raise ValueError("must be a full date YYYY-MM-DD")
    return v


def _event_type(v):
    v = _str(v).upper()
    if not re.fullmatch(r"[A-Z][A-Z_]*", v):
        raise ValueError("must be an UPPER_CASE event type such as ORDER_PASSED")
    return v


def _must_contain(v):
    if not isinstance(v, list) or not v or not all(isinstance(g, list) and g and all(isinstance(s, str) and s.strip() for s in g) for g in v):
        raise ValueError('must be a JSON list of lists of text, e.g. [["Singhvi"], ["three years", "3 years"]]')
    return v


def _str_list(v):
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or not v or not all(isinstance(s, (str, int)) and str(s).strip() for s in v):
        raise ValueError('must be text or a JSON list of text, e.g. ["244", "8 months"]')
    return [str(s) for s in v]


QUESTION_TYPES = ("set", "sequence", "relation", "gap_days", "gap_inexact", "date", "date_within", "date_inferred",
                  "no_date", "unanswerable")
RELATIONS = ("BEFORE", "AFTER", "SIMULTANEOUS", "UNDETERMINED")

# kind -> field the reviewer writes -> (path inside the gold item, converter)
_FIELDS: dict[str, dict[str, tuple[tuple[str, ...], Callable]]] = {
    "event": {
        "type": (("type",), _event_type),
        "date": (("date",), _opt(_date)),
        "precision": (("precision",), _enum("day", "month", "year", "unknown", case=str.lower)),
        "chunk": (("chunk",), _int),
        "text": (("text",), _str),
    },
    "relation": {
        "relation": (("relation",), _enum(*RELATIONS)),
        "basis": (("basis",), _enum("dates", "cue", "text", "cue+dates", "none", case=str.lower)),
        "evidence": (("evidence",), _opt(_str)),
    },
    "question": {
        "question": (("question",), _str),
        "answer_type": (("gold", "type"), _enum(*QUESTION_TYPES, case=str.lower)),
        "answer_events": (("gold", "events"), _opt(_list(_str))),
        "answer_value": (("gold", "value"), lambda v: v),  # typed in _check_question once the type is known
        "answer_precision": (("gold", "precision"), _opt(_enum("day", "month", "year", case=str.lower))),
        "answer_yes_no": (("gold", "answer"), _opt(_enum("yes", "no", case=str.lower))),
    },
    "claim": {
        "claim": (("claim",), _str),
        "gold": (("gold",), _enum("SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED")),
        "chunks": (("chunks",), _list(_int)),
    },
    "e2e": {
        "question": (("question",), _str),
        "category": (("category",), _enum("factual", "temporal", "multi_event", "unanswerable", case=str.lower)),
        "must_contain": (("must_contain",), _opt(_must_contain)),
        "expect_date": (("expect_date",), _opt(_day)),
        "expect_relation": (("expect_relation",), _opt(_enum("before", "after", case=str.lower))),
        "expect_gap": (("expect_gap",), _opt(_str_list)),
        "expect_dates": (("expect_dates",), _opt(_list(_date))),
    },
}
# Spreadsheet column names reviewers may use instead of the gold field names.
ALIASES = {"event": {"passage": "chunk", "quoted_text": "text"}, "claim": {"gold_label": "gold", "passages": "chunks"},
           "question": {"expected_answer": "answer_events"}, "e2e": {}, "relation": {"relation (a is ... b)": "relation"}}


def _get(item: dict, path: tuple[str, ...]):
    for p in path[:-1]:
        item = item.get(p) or {}
    return item.get(path[-1])


def _set(item: dict, path: tuple[str, ...], value) -> None:
    for p in path[:-1]:
        item = item.setdefault(p, {})
    if value is None:
        item.pop(path[-1], None)
    else:
        item[path[-1]] = value


def _check_event(e: dict, _ctx) -> None:
    p, d = e.get("precision"), e.get("date")
    if p == "unknown" and d is not None:
        raise ValueError("precision=unknown needs date=null")
    if p != "unknown" and (d is None or not _valid_date(d, p)):
        raise ValueError(f"date {d!r} does not match precision {p!r} ({_DATE_RE.get(p, '?')})")


def _check_question(q: dict, ctx) -> None:
    g = q.get("gold") or {}
    t = g.get("type")
    need = {"set": {"events"}, "sequence": {"events"}, "relation": {"value"}, "gap_days": {"value"},
            "gap_inexact": set(), "date": {"value"}, "date_within": {"value", "precision"}, "date_inferred": {"value"},
            "no_date": set(), "unanswerable": set()}[t]
    allowed = need | ({"answer"} if t == "relation" else set()) | {"type"}
    extra, missing = set(g) - allowed, need - set(g)
    names = {"events": "answer_events", "value": "answer_value", "precision": "answer_precision", "answer": "answer_yes_no"}
    if missing:
        raise ValueError(f"answer_type={t} also needs {sorted(names[m] for m in missing)}")
    if extra:
        raise ValueError(f"answer_type={t} does not use {sorted(names[x] for x in extra)}; set them to null")
    v = g.get("value")
    if t == "gap_days":
        g["value"] = _int(v)
    elif t in ("date", "date_inferred"):
        g["value"] = _day(v)
    elif t == "date_within":
        if not (isinstance(v, str) and _valid_date(v, g["precision"])):
            raise ValueError(f"answer_value {v!r} does not match answer_precision {g['precision']!r}")
    elif t == "relation":
        g["value"] = _enum(*RELATIONS)(v)
    if "events" in g:
        unknown = [x for x in g["events"] if x not in ctx["doc_events"]]
        if unknown:
            raise ValueError(f"answer_events {unknown} are not events of this judgment")


def _check_e2e(q: dict, _ctx) -> None:
    c = q.get("category")
    present = {k for k in ("must_contain", "expect_date", "expect_relation", "expect_gap", "expect_dates") if k in q}
    ok = {"factual": present == {"must_contain"},
          "temporal": len(present) == 1 and present <= {"expect_date", "expect_relation", "expect_gap"},
          "multi_event": present == {"expect_dates"},
          "unanswerable": not present}[c]
    if not ok:
        rule = {"factual": "exactly must_contain", "temporal": "exactly one of expect_date / expect_relation / expect_gap",
                "multi_event": "exactly expect_dates", "unanswerable": "no must_/expect_ fields"}[c]
        raise ValueError(f"category={c} needs {rule}; it now has {sorted(present) or 'none'} (set unused fields to null)")


def _check_claim(it: dict, _ctx) -> None:
    pass


_CHECKS = {"event": _check_event, "relation": lambda *_: None, "question": _check_question, "claim": _check_claim,
           "e2e": _check_e2e}


# --------------------------------------------------------------------------- gold lookup

def _index(specs: dict[str, dict]) -> dict[str, tuple[str, dict, str, dict]]:
    """key -> (gold file, item, kind, context)."""
    idx: dict[str, tuple[str, dict, str, dict]] = {}
    doc_events: dict[tuple[str, str], set[str]] = {}
    for f in ("event_gold.json", "heldout_gold.json"):
        for d in specs[f]["documents"]:
            doc_events[(f, d["key"])] = {e["id"] for e in d["events"]}
            for e in d["events"]:
                idx[f"{f}#{e['id']}"] = (f, e, "event", {})
            for r in d["relations"]:
                idx[f"{f}#{r['a']}-{r['b']}"] = (f, r, "relation", {})
    for q in specs["heldout_gold.json"].get("questions", []):
        idx[f"heldout_gold.json#{q['id']}"] = ("heldout_gold.json", q, "question",
                                               {"doc_events": doc_events.get(("heldout_gold.json", q["doc"]), set())})
    for q in specs["temporal_qa_gold.json"]["questions"]:
        idx[f"temporal_qa_gold.json#{q['id']}"] = ("temporal_qa_gold.json", q, "question",
                                                   {"doc_events": doc_events.get(("event_gold.json", q["doc"]), set())})
    for it in specs["claims_gold.json"]["items"]:
        idx[f"claims_gold.json#{it['id']}"] = ("claims_gold.json", it, "claim", {})
    for q in specs["qa_benchmark.json"]["questions"]:
        idx[f"qa_benchmark.json#{q['id']}"] = ("qa_benchmark.json", q, "e2e", {})
    return idx


def _all_items(spec: dict) -> list[dict]:
    if "documents" in spec:
        out = [x for d in spec["documents"] for x in d["events"] + d["relations"]]
        return out + spec.get("questions", [])
    return spec.get("items") or spec.get("questions") or []


# --------------------------------------------------------------------------- review status

def _history(item: dict) -> list[dict]:
    if "review_history" in item:
        return item["review_history"]
    old = item.get("human_review")  # format written by the first version of this importer
    if old and "verdict" in old:
        return [{"verdict": old["verdict"], "notes": old.get("notes", ""), "reviewer": old.get("reviewer"),
                 "review_date": None, "import_date": old.get("date"), "correction": {}, "applied_changes": {}}]
    return []


def item_status(item: dict) -> str:
    """confirmed | corrected | uncertain | unreviewed, from the latest verdict.
    'uncertain' is never treated as reviewed or confirmed."""
    hist = _history(item)
    if not hist:
        return "unreviewed"
    latest = hist[-1]["verdict"]
    if latest == "uncertain":
        return "uncertain"
    if latest == "incorrect" or any(h.get("applied_changes") for h in hist):
        return "corrected"
    return "confirmed"


def _disputed(item: dict) -> bool:
    """Reviewers' latest definite verdicts differ: one says correct and another
    incorrect, or two give different corrections. 'uncertain' is not a position."""
    last: dict[str, tuple[str, str]] = {}
    for h in _history(item):
        who = (h.get("reviewer") or "").casefold()
        if h["verdict"] == "uncertain":
            last.pop(who, None)
        else:
            last[who] = (h["verdict"], json.dumps(h.get("correction") or {}, sort_keys=True, ensure_ascii=False))
    return len(set(last.values())) > 1


def _file_status(spec: dict) -> tuple[str, list[str]]:
    items = _all_items(spec)
    counts = {s: 0 for s in STATUSES}
    for i in items:
        counts[item_status(i)] += 1
    reviewers = sorted({h["reviewer"] for i in items for h in _history(i) if h.get("reviewer")})
    disputed = sum(1 for i in items if _disputed(i))
    if counts["confirmed"] + counts["corrected"] == len(items) and not disputed:
        return "HUMAN-REVIEWED", reviewers
    return (f"DRAFT - HUMAN REVIEW IN PROGRESS ({counts['confirmed']} confirmed, {counts['corrected']} corrected, "
            f"{counts['uncertain']} uncertain, {counts['unreviewed']} unreviewed of {len(items)}"
            + (f"; {disputed} with reviewers disagreeing" if disputed else "") + ")"), reviewers


def label_status(data_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Per gold file: how many labels are AI-drafted, human-confirmed, corrected,
    uncertain, unreviewed (and disputed between reviewers). Read-only."""
    data_dir = data_dir or DATA
    out = {}
    for f in GOLD_FILES:
        p = data_dir / f
        if not p.exists():
            continue
        spec = json.loads(p.read_text(encoding="utf-8"))
        items = _all_items(spec)
        row: dict[str, Any] = {"total": len(items),
                               "ai_drafted": len(items) if "AI" in str(spec.get("annotator", "")) else 0}
        for s in STATUSES:
            row[s] = sum(1 for i in items if item_status(i) == s)
        row["disputed"] = sum(1 for i in items if _disputed(i))
        row["annotation_status"] = spec.get("annotation_status")
        out[f] = row
    return out


# --------------------------------------------------------------------------- import

def _fingerprint(key: str, reviewer: str, verdict: str, correction: dict, notes: str, review_date: str) -> str:
    blob = json.dumps([key, reviewer.strip().casefold(), verdict, correction, notes, review_date], sort_keys=True,
                      ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _read_tracking(folder: Path, reviewer: str, errors: list[str]) -> dict[str, str]:
    p = folder / TRACKING
    if not p.exists():
        return {}
    dates = {}
    with p.open(encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            key = (row.get("review_item_id") or "").strip()
            name = (row.get("reviewer_name") or "").strip()
            d = (row.get("review_date") or "").strip()
            if name and name.casefold() != reviewer.strip().casefold():
                errors.append(f"{TRACKING.as_posix()} row {n} ({key}): reviewer_name '{name}' is not --reviewer "
                              f"'{reviewer}' (import one reviewer's files at a time)")
            if d:
                dates[key] = d
    return dates


def _check_date(d: str, where: str, errors: list[str]) -> str | None:
    try:
        parsed = date.fromisoformat(d)
    except ValueError:
        errors.append(f"{where}: review date '{d}' is not YYYY-MM-DD")
        return None
    if parsed > date.today():
        errors.append(f"{where}: review date {d} is in the future")
        return None
    return d


def _load_rows(folder: Path, errors: list[str]) -> list[tuple[str, int, dict]]:
    unexpected = sorted(p.name for p in folder.glob("*.csv") if p.name not in CSV_FILES)
    if unexpected:
        errors.append(f"unexpected CSV file(s) in {folder}: {unexpected}. Only {sorted(CSV_FILES)} may be here; "
                      f"move other spreadsheets (e.g. the tracking sheet) into a subfolder")
    rows = []
    for name in CSV_FILES:
        p = folder / name
        if not p.exists():
            continue
        try:
            with p.open(encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                cols = set(reader.fieldnames or [])
                if not {"key", "verdict"} <= cols:
                    errors.append(f"{name}: missing column(s) {sorted({'key', 'verdict'} - cols)}")
                    continue
                for n, row in enumerate(reader, start=2):
                    rows.append((name, n, row))
        except UnicodeDecodeError:
            errors.append(f"{name}: not UTF-8. Save it as 'CSV UTF-8' and retry")
    return rows


def import_review(folder: Path, reviewer: str, review_date: str | None = None, dry_run: bool = False,
                  data_dir: Path | None = None) -> dict[str, Any]:
    """Validate every row, then (unless dry_run) apply. Raises ValueError listing
    every problem, before anything is written."""
    data_dir = data_dir or DATA
    folder = Path(folder)
    errors: list[str] = []
    reviewer = (reviewer or "").strip()
    if not reviewer:
        errors.append("a reviewer name is required")
    import_date = date.today().isoformat()
    if review_date:
        review_date = _check_date(review_date, "--review-date", errors)

    originals = {f: (data_dir / f).read_bytes() for f in GOLD_FILES}  # exact bytes, for backup and change check
    specs = {f: json.loads(b.decode("utf-8")) for f, b in originals.items()}
    index = _index(specs)
    tracking_dates = _read_tracking(folder, reviewer, errors)
    rows = _load_rows(folder, errors)

    seen: dict[str, str] = {}
    plan: list[dict] = []
    for name, n, row in rows:
        where = f"{name} row {n}"
        key = (row.get("key") or "").strip()
        if not key:
            errors.append(f"{where}: empty key")
            continue
        where = f"{where} ({key})"
        if key in seen:
            errors.append(f"{where}: duplicate key (also {seen[key]})")
            continue
        seen[key] = f"{name} row {n}"
        kind, allowed_files = CSV_FILES[name]
        hit = index.get(key)
        if hit is None or hit[2] != kind or hit[0] not in allowed_files:
            errors.append(f"{where}: unknown key — no {kind} with this key in {list(allowed_files)}"
                          if hit is None or hit[0] not in allowed_files else
                          f"{where}: key is a {hit[2]}, but {name} holds {kind}s")
            continue
        verdict = (row.get("verdict") or "").strip().lower()
        corr_text = (row.get("correction") or "").strip()
        notes = (row.get("notes") or "").strip()
        if not verdict:
            if corr_text:
                errors.append(f"{where}: correction given but verdict is empty")
            continue
        if verdict not in VERDICTS:
            errors.append(f"{where}: verdict '{verdict}' is not one of {sorted(VERDICTS)}")
            continue
        try:
            raw = _parse_correction(corr_text)
        except ValueError as e:
            errors.append(f"{where}: correction: {e}")
            continue
        if verdict != "incorrect" and raw:
            errors.append(f"{where}: a correction is only allowed with verdict 'incorrect' "
                          f"(for '{verdict}', put suggestions in notes)")
            continue
        if verdict == "incorrect" and not raw:
            errors.append(f"{where}: verdict 'incorrect' needs a correction (field=value). If you cannot say what "
                          f"is right, use 'uncertain' and explain in notes")
            continue
        rdate = (row.get("review_date") or "").strip() or tracking_dates.get(key) or review_date
        if not rdate:
            errors.append(f"{where}: no review date (tracking sheet review_date, a review_date column, or --review-date)")
            continue
        if rdate != review_date and _check_date(rdate, where, errors) is None:
            continue

        gold_file, item, _, ctx = hit
        fields = _FIELDS[kind]
        conv: dict[str, Any] = {}
        bad = False
        for k, v in raw.items():
            field = ALIASES[kind].get(k, k)
            if field not in fields:
                errors.append(f"{where}: '{k}' cannot be corrected in {name}; allowed fields: {sorted(fields)}")
                bad = True
                continue
            try:
                conv[field] = fields[field][1](v)
            except ValueError as e:
                errors.append(f"{where}: {field}={v!r} {e}")
                bad = True
        if bad:
            continue

        fp = _fingerprint(key, reviewer, verdict, conv, notes, rdate)
        if any(h.get("id") == fp for h in _history(item)):
            plan.append({"key": key, "file": gold_file, "status": "already imported", "verdict": verdict, "id": fp})
            continue
        # apply to a scratch copy to validate the resulting label as a whole
        trial = copy.deepcopy(item)
        changes = {}
        for field, new in conv.items():
            path = fields[field][0]
            old = _get(trial, path)
            if old != new:
                changes[".".join(path)] = {"old": old, "new": new}
            _set(trial, path, new)
        if verdict == "incorrect":
            if not changes and not item.get("ai_draft_original"):
                errors.append(f"{where}: the correction does not change the label (values already as given)")
                continue
            # no changes on an already-corrected label: this reviewer agrees with a correction that
            # is already applied (a second reviewer, or a re-import after editing notes). Recorded,
            # nothing changed.
            try:
                _CHECKS[kind](trial, ctx)
            except ValueError as e:
                errors.append(f"{where}: corrected label is invalid: {e}")
                continue
            # converters in _CHECKS may normalise values (e.g. answer_value -> int)
            for path_s, ch in changes.items():
                ch["new"] = _get(trial, tuple(path_s.split(".")))
        plan.append({"key": key, "file": gold_file, "status": "new", "verdict": verdict, "id": fp,
                     "correction": conv, "changes": changes, "notes": notes, "review_date": rdate,
                     "_item": item, "_trial": trial})

    if errors:
        raise ValueError(f"{len(errors)} problem(s); nothing was written:\n  - " + "\n  - ".join(errors))

    new = [p for p in plan if p["status"] == "new"]
    for p in new:  # apply to the in-memory specs
        item, trial = p["_item"], p["_trial"]
        hist = _history(item)
        if p["changes"]:
            orig = dict(item.get("ai_draft_original") or {})
            for path_s, ch in p["changes"].items():
                orig.setdefault(path_s, ch["old"])  # the AI-drafted value is kept once, never overwritten
            review_keys = ("review_history", "human_review", "ai_draft_original")
            kept = {k: item[k] for k in review_keys if k in item}
            item.clear()  # rebuild in the label's own key order, review fields last
            item.update({k: v for k, v in trial.items() if k not in review_keys})
            item.update(kept)
            item["ai_draft_original"] = orig
            specs[p["file"]].setdefault("changelog", []).append(
                {"date": import_date, "review_date": p["review_date"], "id": p["key"], "change": p["changes"],
                 "by": reviewer, "source": "human review", "review_id": p["id"]})
        hist.append({"id": p["id"], "reviewer": reviewer, "verdict": p["verdict"], "correction": p["correction"],
                     "notes": p["notes"], "review_date": p["review_date"], "import_date": import_date,
                     "applied_changes": p["changes"]})
        item["review_history"] = hist
        item["human_review"] = {"status": item_status(item), "verdict": p["verdict"], "reviewer": reviewer,
                                "review_date": p["review_date"], "import_date": import_date, "notes": p["notes"]}

    touched = sorted({p["file"] for p in new})
    status = {}
    for f in touched:
        s, reviewers = _file_status(specs[f])
        specs[f]["annotation_status"] = s
        specs[f]["reviewed_by"] = ", ".join(reviewers) if s == "HUMAN-REVIEWED" else None
        status[f] = s

    public_plan = [{k: v for k, v in p.items() if not k.startswith("_")} for p in plan]
    result = {"dry_run": dry_run, "reviewer": reviewer, "import_date": import_date, "recorded": len(new),
              "already_imported": len(plan) - len(new), "corrections": sum(1 for p in new if p["changes"]),
              "uncertain": sum(1 for p in new if p["verdict"] == "uncertain"), "status": status, "plan": public_plan}
    if dry_run or not new:
        return result

    # back up, then write each gold file atomically
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = folder / "gold_backups" / stamp
    backup.mkdir(parents=True)
    manifest = {}
    for f in touched:
        (backup / f).write_bytes(originals[f])
        manifest[f] = hashlib.sha256(originals[f]).hexdigest()
    (backup / "MANIFEST.json").write_text(json.dumps({"created": stamp, "source": str(data_dir), "sha256": manifest},
                                                     indent=1), encoding="utf-8")
    for f in touched:
        if (data_dir / f).read_bytes() != originals[f]:
            raise RuntimeError(f"{f} changed on disk during the import; nothing further written (backup in {backup})")
    for f in touched:
        tmp = data_dir / (f + ".tmp")
        text = json.dumps(specs[f], indent=2, ensure_ascii=False)
        nl = "\r\n" if b"\r\n" in originals[f] else "\n"  # keep the file's own line endings
        text = text.replace("\n", nl) + (nl if originals[f].endswith(b"\n") else "")
        tmp.write_bytes(text.encode("utf-8"))
        os.replace(tmp, data_dir / f)

    log_path = folder / "review_log.json"
    log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {"imports": []}
    if "imports" not in log:  # first-version format: one import, overwritten each run
        log = {"imports": [log]}
    log["imports"].append({"import_date": import_date, "imported_at": stamp, "reviewer": reviewer, "backup": str(backup),
                           "recorded": len(new), "already_imported": result["already_imported"],
                           "entries": [p for p in public_plan if p["status"] == "new"], "status": status})
    log_path.write_bytes((json.dumps(log, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
    result["backup"] = str(backup)
    return result


def format_plan(res: dict) -> str:
    """Human-readable dry-run / import summary."""
    lines = []
    for p in res["plan"]:
        if p["status"] == "already imported":
            lines.append(f"  = {p['key']}: {p['verdict']} (already imported, skipped)")
            continue
        lines.append(f"  + {p['key']}: {p['verdict']}  [reviewed {p['review_date']}]" + (f"  notes: {p['notes']}" if p["notes"] else ""))
        if p["verdict"] == "incorrect" and not p["changes"]:
            lines.append("      (agrees with a correction already applied; label unchanged)")
        for path_s, ch in p["changes"].items():
            lines.append(f"      {path_s}: {json.dumps(ch['old'], ensure_ascii=False)} -> {json.dumps(ch['new'], ensure_ascii=False)}")
    head = "DRY RUN — nothing written" if res["dry_run"] else ("Imported" if res["recorded"] else "Nothing new to import")
    lines.insert(0, f"{head}: {res['recorded']} new verdict(s), {res['corrections']} correction(s), "
                    f"{res['uncertain']} uncertain, {res['already_imported']} already imported. Reviewer: {res['reviewer']}")
    for f, s in res["status"].items():
        lines.append(f"  {f}: {'would become' if res['dry_run'] else 'now'} {s}")
    return "\n".join(lines)
