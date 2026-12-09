"""In-app retrieval benchmarks (BM25 vs the hybrid pipeline).

A thin service over the existing benchmark package (backend/benchmarks/
retrieval): the same dataset validation, the same systems (which call the
production retrieval components) and the same output files as
scripts/run_retrieval_benchmark.py.

Storage — files only, never the application database:
  <BENCHMARK_RESULTS_DIR>/<dataset_id>/dataset/questions.json   datasets
  <BENCHMARK_RESULTS_DIR>/runs/<run_id>/status.json              runs started here
  <BENCHMARK_RESULTS_DIR>/<folder>/exp_*/                        earlier CLI runs (read-only)
The default BENCHMARK_RESULTS_DIR is <repo>/benchmark_results.

Safety:
  * the vector store is opened with get_collection (never created) behind
    benchmarks.retrieval.systems.ReadOnlyCollection, which refuses writes;
  * ids (datasets, runs, files) are matched against strict patterns and the
    resolved path must stay inside the results directory;
  * one run at a time, only the configurations the runner supports;
  * the corpus fingerprint is taken before and after every run; a run whose
    corpus changed while it ran is marked failed, not completed.

Run states: queued -> running -> finalizing -> completed, or failed /
cancelled (POST .../cancel) / interrupted (the server stopped mid-run).
While running, status.json carries `live`: the same aggregates as the final
results, over the questions every system has finished so far.
"""

import asyncio
import csv
import json
import re
import secrets
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from loguru import logger

from app.core.config import settings

SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
DOWNLOADS = {
    "aggregate_metrics.csv": "text/csv",
    "per_question.csv": "text/csv",
    "run_config.json": "application/json",
    "rewrites.json": "application/json",
    "latency_breakdown.json": "application/json",
    "report.md": "text/markdown",
}
PAIRS = [("bm25", "hybrid"), ("bm25@all", "hybrid@all"), ("bm25@dense", "hybrid@dense")]
METRICS = [("recall@5", "Recall@5"), ("recall@10", "Recall@10"), ("mrr@10", "MRR@10")]
REWRITE_MODES = ("off", "llm", "replay")
ACTIVE_STATES = ("queued", "running", "finalizing")


class BenchmarkError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ─── Paths ──────────────────────────────────────────────────────────────────

def results_root() -> Path:
    configured = getattr(settings, "BENCHMARK_RESULTS_DIR", "") or ""
    root = Path(configured) if configured else Path(__file__).resolve().parents[3] / "benchmark_results"
    return root.resolve()


def _inside(root: Path, path: Path) -> Path:
    resolved = path.resolve()
    if resolved != root and root not in resolved.parents:
        raise BenchmarkError("Not found", 404)
    return resolved


def _check_id(value: str, what: str) -> str:
    if not isinstance(value, str) or not SAFE_ID.match(value) or ".." in value:
        raise BenchmarkError(f"Unknown {what}", 404)
    return value


# ─── Corpus (read-only, cached briefly) ─────────────────────────────────────

_corpus_cache: dict[str, Any] = {"at": 0.0, "corpus": None, "collection": None}
CORPUS_TTL_SECONDS = 300.0


def _read_only_collection():
    from app.services.ai.embedding_service import _get_chroma_client
    from benchmarks.retrieval.systems import ReadOnlyCollection

    # get_collection raises if it is missing — it never creates one.
    return ReadOnlyCollection(_get_chroma_client().get_collection(settings.CHROMA_COLLECTION_NAME))


def load_corpus_cached(force: bool = False):
    from benchmarks.retrieval.systems import load_corpus

    now = time.monotonic()
    if force or _corpus_cache["corpus"] is None or now - _corpus_cache["at"] > CORPUS_TTL_SECONDS:
        collection = _read_only_collection()
        _corpus_cache.update(at=now, corpus=load_corpus(collection), collection=collection)
    return _corpus_cache["corpus"], _corpus_cache["collection"]


def corpus_summary(corpus) -> dict:
    from benchmarks.retrieval.runner import corpus_fingerprint

    fp = corpus_fingerprint(corpus)
    names = {}
    for m in corpus.metadatas:
        names.setdefault(m.get("case_id", ""), m.get("case_name") or m.get("case_id", ""))
    return {
        "collection": fp["collection"], "passages": fp["passages"], "sha256": fp["sha256"],
        "judgments": [{"case_id": cid, "case_name": names.get(cid, cid), "passages": n} for cid, n in fp["judgments"].items()],
    }


# ─── Datasets ───────────────────────────────────────────────────────────────

def _dataset_path(dataset_id: str) -> Path:
    root = results_root()
    return _inside(root, root / _check_id(dataset_id, "dataset") / "dataset" / "questions.json")


def list_datasets(corpus=None) -> list[dict]:
    from benchmarks.retrieval.dataset import DatasetError, check_against_corpus, load_dataset

    root = results_root()
    out = []
    if not root.is_dir():
        return out
    ids = set(corpus.ids) if corpus is not None else None
    for path in sorted(root.glob("*/dataset/questions.json")):
        dataset_id = path.parent.parent.name
        if not SAFE_ID.match(dataset_id):
            continue
        entry: dict[str, Any] = {"id": dataset_id, "valid": False, "errors": []}
        try:
            ds = load_dataset(path)
            entry.update(name=ds.name, version=ds.version, description=ds.description, sha256=ds.sha256,
                         questions=len(ds.questions),
                         labelled_passages=sum(len(q.relevant_passage_ids) for q in ds.questions))
            if ids is not None:
                check_against_corpus(ds, ids)
            entry["valid"] = True
        except DatasetError as e:
            entry["errors"] = [line.strip() for line in str(e).splitlines() if line.strip()][:20]
        out.append(entry)
    return out


def get_dataset(dataset_id: str, corpus):
    from benchmarks.retrieval.dataset import DatasetError, check_against_corpus, load_dataset

    path = _dataset_path(dataset_id)
    if not path.is_file():
        raise BenchmarkError("Unknown dataset", 404)
    try:
        ds = load_dataset(path)
        check_against_corpus(ds, set(corpus.ids))
    except DatasetError as e:
        raise BenchmarkError(str(e), 422)
    return ds


# ─── Runs on disk ───────────────────────────────────────────────────────────

def _runs_dir() -> Path:
    return results_root() / "runs"


def _run_dir(run_id: str) -> Path:
    """Runs started here live in runs/<id>; earlier CLI runs are <folder>--<exp_dir>."""
    _check_id(run_id, "run")
    root = results_root()
    if "--" in run_id:
        folder, exp = run_id.split("--", 1)
        if not exp.startswith("exp_"):
            raise BenchmarkError("Unknown run", 404)
        path = root / _check_id(folder, "run") / _check_id(exp, "run")
    else:
        path = _runs_dir() / run_id
    path = _inside(root, path)
    if not path.is_dir():
        raise BenchmarkError("Unknown run", 404)
    return path


def _write_json(path: Path, data: dict) -> None:
    """Atomic write. On Windows the final rename fails (WinError 5) while
    another request is reading the file — e.g. the Benchmarks page polling a
    running run's status.json — so it is retried briefly instead of failing
    the run (as benchmark_suites._write_json does)."""
    tmp = path.with_name(path.name + f".{secrets.token_hex(3)}.tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    for attempt in range(40):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 39:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read_csv(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


_active: dict[str, asyncio.Task] = {}


def _status(run_id: str, path: Path) -> dict:
    status = _read_json(path / "status.json")
    config = _read_json(path / "run_config.json") or {}
    if status is None:  # an earlier CLI run: completed if its outputs exist
        complete = (path / "aggregate_metrics.csv").is_file() and (path / "per_question.csv").is_file()
        status = {
            "id": run_id, "state": "completed" if complete else "failed", "source": "cli",
            "created_at": config.get("created_at"), "finished_at": config.get("created_at"),
            "progress": {"done": 1, "total": 1},
            "request": {"dataset_id": run_id.split("--", 1)[0],
                        "experiment": _experiment_key(config.get("experiment", "")),
                        "rewrite": str((config.get("systems", {}).get("hybrid") or {}).get("query_rewrite", "")).split(":")[0] or None,
                        "systems": config.get("systems_run")},
            "error": None if complete else "Incomplete outputs",
        }
    elif status.get("state") in ACTIVE_STATES and run_id not in _active:
        status = {**status, "state": "interrupted",
                  "error": status.get("error") or "The server stopped before this run finished."}
    status["id"] = run_id
    status["config"] = config or None
    return status


def _experiment_key(description: str) -> str | None:
    if description.startswith("A:"):
        return "end_to_end"
    if description.startswith("B1:"):
        return "matched_all"
    if description.startswith("B2:"):
        return "matched_dense"
    return None


def _all_run_dirs() -> list[tuple[str, Path]]:
    root = results_root()
    found = []
    if _runs_dir().is_dir():
        found += [(p.name, p) for p in _runs_dir().iterdir() if p.is_dir() and SAFE_ID.match(p.name)]
    if root.is_dir():
        for p in root.glob("*/exp_*"):
            if p.is_dir() and SAFE_ID.match(p.parent.name) and SAFE_ID.match(p.name) and p.parent.name != "runs":
                found.append((f"{p.parent.name}--{p.name}", p))
    return found


def summarize(rows: list[dict]) -> dict:
    """Per-system aggregates and hybrid-vs-BM25 comparisons from aggregate_metrics.csv."""
    systems = []
    for r in rows:
        def num(k):
            try:
                return float(r[k]) if r.get(k) not in (None, "") else None
            except ValueError:
                return None
        systems.append({
            "system": r.get("system"), "questions": int(float(r.get("questions") or 0)),
            "recall@5": num("recall@5"), "recall@10": num("recall@10"), "mrr@10": num("mrr@10"),
            "questions_with_hit@10": int(float(r["questions_with_hit@10"])) if r.get("questions_with_hit@10") else None,
            "candidate_recall": num("candidate_recall"), "candidates_mean": num("candidates_mean"),
            "latency_ms_mean": num("latency_ms_mean"), "latency_ms_median": num("latency_ms_median"),
            "latency_ms_p95": num("latency_ms_p95"), "latency_ms_max": num("latency_ms_max"),
        })
    by = {s["system"]: s for s in systems}
    comparisons = []
    for base, cand in PAIRS:
        if base in by and cand in by:
            for key, label in METRICS:
                b, h = by[base][key], by[cand][key]
                if b is None or h is None:
                    continue
                comparisons.append({
                    "metric": label, "baseline": base, "candidate": cand, "baseline_value": b, "candidate_value": h,
                    "difference_pp": round((h - b) * 100, 1),
                    # Relative change only when the baseline is non-zero.
                    "relative_change_pct": round((h - b) / b * 100, 1) if b > 0 else None,
                    "better": cand if h > b else base if b > h else "tie",
                })
    return {"systems": systems, "comparisons": comparisons}


# Completed runs never change, so their list entries are cached, keyed by the
# files they are read from (any change to them, or to the answer evaluations,
# rebuilds the entry). The Benchmarks page polls the list every 1.5 s while a
# run is active; on a bind-mounted results folder reading every run's files
# took ~2.4 s per call, which also delayed the run being measured.
_list_cache: dict[str, tuple[tuple, dict]] = {}


def _mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def list_runs() -> list[dict]:
    runs = []
    evals = _answer_eval_candidates()
    eval_key = tuple((str(linked), data.get("created_at"), data.get("status")) for linked, data in evals)
    for run_id, path in _all_run_dirs():
        files_key = (_mtime(path / "status.json"), _mtime(path / "aggregate_metrics.csv"), _mtime(path / "run_config.json"))
        cached = _list_cache.get(run_id)
        if cached and cached[0] == (files_key, eval_key) and run_id not in _active:
            runs.append(cached[1])
            continue
        st = _status(run_id, path)
        summary = summarize(_read_csv(path / "aggregate_metrics.csv")) if st["state"] == "completed" else None
        cfg = st.pop("config") or {}
        entry = {**st, "summary": summary, "dataset": cfg.get("dataset"), "corpus": cfg.get("corpus"),
                 "experiment_description": cfg.get("experiment"),
                 # So the page can point from an unevaluated run to one that has answer-quality results.
                 "answer_quality_status": answer_quality(path, evals)["status"] if st["state"] == "completed" else None}
        if st["state"] not in ACTIVE_STATES:  # finished runs only; an active run is always re-read
            _list_cache[run_id] = ((files_key, eval_key), entry)
        runs.append(entry)
    runs.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return runs


ANSWER_EVAL_FIELDS = ("status", "label", "created_at", "sample", "protocol", "systems", "human_review", "limitations")  # + applies_via


def _same_evidence(data: dict, run_path: Path) -> bool:
    """True when this run used the same dataset and corpus as the evaluated
    run and retrieved exactly the same top passages, in the same order, for
    every evaluated question and both systems — so the evaluated answers are
    exactly the answers this run's evidence produces."""
    evidence = data.get("evidence")
    k = data.get("context_passages")
    if not isinstance(evidence, dict) or not evidence or not isinstance(k, int) or k <= 0:
        return False
    cfg = _read_json(run_path / "run_config.json") or {}
    if not data.get("dataset_sha256") or (cfg.get("dataset") or {}).get("sha256") != data.get("dataset_sha256"):
        return False
    if not data.get("corpus_sha256") or (cfg.get("corpus") or {}).get("sha256") != data.get("corpus_sha256"):
        return False
    ranked = {(r.get("question_id"), r.get("system")): [x for x in (r.get("ranked_ids") or "").split("|") if x][:k]
              for r in _read_csv(run_path / "per_question.csv")}
    for qid, by_system in evidence.items():
        if not isinstance(by_system, dict) or set(by_system) != {"bm25", "hybrid"}:
            return False
        for system, ids in by_system.items():
            if ranked.get((qid, system)) != list(ids):
                return False
    return True


def _answer_eval_candidates() -> list[tuple[Path, dict]]:
    """(linked retrieval run, summary) for every <dataset folder>/answer_eval*/summary.json.
    An unreadable summary is returned as (None-path, {"_unreadable": name})."""
    root = results_root()
    out: list[tuple[Path, dict]] = []
    for summary_path in sorted(root.glob("*/answer_eval*/summary.json")):
        summary_path = _inside(root, summary_path)
        data = _read_json(summary_path)
        if data is None:
            out.append((Path("/nonexistent"), {"_unreadable": summary_path.parent.name}))
            continue
        try:
            linked = Path(str(data.get("retrieval_run", ""))).resolve()
        except (OSError, ValueError):
            continue
        out.append((linked, data))
    return out


def answer_quality(run_path: Path, candidates: list[tuple[Path, dict]] | None = None) -> dict:
    """The answer/citation-quality evaluation for this retrieval run, if one
    exists (<dataset folder>/answer_eval*/summary.json): either evaluated on
    this run itself, or on another run whose dataset, corpus and retrieved
    top passages for every evaluated question are identical to this run's
    (then "applies_via" names that run). Otherwise status "pending" — never a
    score. An unreadable summary is reported as "failed"."""
    target = run_path.resolve()
    if candidates is None:
        candidates = _answer_eval_candidates()
    for _, data in candidates:
        if "_unreadable" in data:
            return {"status": "failed", "reason": f"{data['_unreadable']}/summary.json could not be read"}

    def shaped(data: dict, via: dict | None) -> dict:
        out = {k: data.get(k) for k in ANSWER_EVAL_FIELDS}
        out["applies_via"] = via
        if out["status"] not in ("evaluated", "insufficient_data", "failed"):
            out["status"] = "failed"
            out["reason"] = "unknown evaluation status"
        return out

    for linked, data in candidates:  # evaluated on this very run
        if linked == target:
            return shaped(data, None)
    for linked, data in candidates:  # evaluated on a run with identical evidence
        if _same_evidence(data, run_path):
            return shaped(data, {"run": linked.name, "reason": (
                f"This run retrieved exactly the same top {data.get('context_passages')} passages as run {linked.name} "
                f"for all {len(data.get('evidence') or {})} evaluated questions (same dataset and corpus), "
                "so that run's answer evaluation applies unchanged.")})
    return {"status": "pending",
            "reason": "No answer-quality evaluation has been run for this retrieval run."}


# Older runs named the whole candidate stage "dense" (it also held the BM25
# candidate lookup); it is reported as "candidates" like newer runs.
_LEGACY_STAGES = {"dense": "candidates"}


def latency_breakdown(run_path: Path) -> dict | None:
    """Per system and pipeline stage: median / mean / p95 ms, from the run's
    latency_breakdown.json, or (runs made before it existed) recomputed from
    the stage timings stored per question in per_question.csv."""
    saved = _read_json(run_path / "latency_breakdown.json")
    if saved:
        return saved
    from benchmarks.retrieval.runner import _pct

    rows = _read_csv(run_path / "per_question.csv")
    by: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        stages = by.setdefault(r.get("system") or "", {})
        try:
            details = json.loads(r.get("details_json") or "{}")
        except ValueError:
            details = {}
        for k, v in details.items():
            if k.endswith("_ms") and isinstance(v, (int, float)):
                stages.setdefault(_LEGACY_STAGES.get(k[:-3], k[:-3]), []).append(float(v))
        if r.get("latency_ms"):
            stages.setdefault("total", []).append(float(r["latency_ms"]))
    if not any(by.values()):
        return None
    return {system: {k: {"median": round(statistics.median(v), 2), "mean": round(statistics.fmean(v), 2),
                         "p95": round(_pct(v, 0.95), 2), "n": len(v)} for k, v in stages.items() if v}
            for system, stages in by.items() if system}


def get_run(run_id: str) -> dict:
    path = _run_dir(run_id)
    st = _status(run_id, path)
    if st["state"] == "completed":
        st["summary"] = summarize(_read_csv(path / "aggregate_metrics.csv"))
        st["answer_quality"] = answer_quality(path)
        st["latency_breakdown"] = latency_breakdown(path)
    st["files"] = [name for name in DOWNLOADS if name == "report.md" and st["state"] == "completed" or (path / name).is_file()]
    return st


def run_questions(run_id: str, corpus=None) -> list[dict]:
    """Per-question evidence: both systems' rankings with passage text/page."""
    path = _run_dir(run_id)
    rows = _read_csv(path / "per_question.csv")
    if not rows:
        raise BenchmarkError("This run has no per-question results", 404)
    dataset = None
    st = _status(run_id, path)
    ds_id = (st.get("request") or {}).get("dataset_id")
    if ds_id:
        try:
            from benchmarks.retrieval.dataset import load_dataset

            dataset = load_dataset(_dataset_path(ds_id))
        except Exception:
            dataset = None
    notes = {q.id: q.notes for q in dataset.questions} if dataset else {}
    passages = {}
    if corpus is not None:
        for pid, doc, m in zip(corpus.ids, corpus.documents, corpus.metadatas):
            passages[pid] = {"case_name": m.get("case_name"), "page_number": m.get("page_number"),
                             "chunk_index": m.get("chunk_index"), "text": doc}
    questions: dict[str, dict] = {}
    for r in rows:
        q = questions.setdefault(r["question_id"], {
            "question_id": r["question_id"], "question": r["question"], "case_id": r.get("case_id") or None,
            "relevant_ids": [x for x in r["relevant_ids"].split("|") if x],
            "label_notes": notes.get(r["question_id"]), "systems": [],
        })
        details = {}
        try:
            details = json.loads(r.get("details_json") or "{}")
        except ValueError:
            pass
        rel = set(q["relevant_ids"])
        ranked = [x for x in r["ranked_ids"].split("|") if x]
        scores = details.get("rerank_scores") or []
        metrics = {k: float(r[k]) for k in ("recall@5", "recall@10", "rr@10", "candidate_recall") if r.get(k) not in (None, "")}
        q["systems"].append({
            "system": r["system"], "metrics": metrics,
            "first_relevant_rank": int(r["first_relevant_rank"]) if r.get("first_relevant_rank") else None,
            "latency_ms": float(r["latency_ms"]) if r.get("latency_ms") else None,
            "candidates": int(float(r["candidates"])) if r.get("candidates") else None,
            "rewritten_query": r.get("rewritten_query") or None,
            "timings": {k: v for k, v in details.items() if k.endswith("_ms") and isinstance(v, (int, float))},
            "ranked": [{"rank": i + 1, "passage_id": pid, "relevant": pid in rel,
                        "rerank_score": scores[i] if i < len(scores) else None,
                        **(passages.get(pid) or {})} for i, pid in enumerate(ranked)],
        })
    for q in questions.values():
        q["relevant"] = [{"passage_id": pid, **(passages.get(pid) or {})} for pid in q["relevant_ids"]]
    return list(questions.values())


def download_path(run_id: str, filename: str) -> Path:
    if filename not in DOWNLOADS or filename == "report.md":
        raise BenchmarkError("Not found", 404)
    path = _inside(results_root(), _run_dir(run_id) / filename)
    if not path.is_file():
        raise BenchmarkError("Not found", 404)
    return path


def build_report(run_id: str) -> str:
    """A concise Markdown report generated from the run's measured outputs."""
    run = get_run(run_id)
    if run["state"] != "completed":
        raise BenchmarkError("The run has not completed", 409)
    cfg = run.get("config") or {}
    s = run["summary"]
    lines = [f"# ChronoLegal retrieval benchmark — run {run_id}", "",
             f"- Created: {run.get('created_at')}",
             f"- Experiment: {cfg.get('experiment') or (run.get('request') or {}).get('experiment')}",
             f"- Dataset: {(cfg.get('dataset') or {}).get('name')} ({(cfg.get('dataset') or {}).get('questions')} questions, sha256 {str((cfg.get('dataset') or {}).get('sha256', ''))[:12]}…)",
             f"- Corpus: {(cfg.get('corpus') or {}).get('passages')} passages in {len((cfg.get('corpus') or {}).get('judgments') or {})} judgments (sha256 {str((cfg.get('corpus') or {}).get('sha256', ''))[:12]}…)",
             f"- Query rewrite: {((cfg.get('systems') or {}).get('hybrid') or {}).get('query_rewrite', 'n/a')}",
             "", "## Results (measured)", "",
             "| System | Recall@5 | Recall@10 | MRR@10 | Hits@10 | Candidate recall | Median latency (ms) | p95 latency (ms) |",
             "|---|---|---|---|---|---|---|---|"]
    for x in s["systems"]:
        def f(v, d=3):
            return "—" if v is None else f"{v:.{d}f}"
        lines.append(f"| {x['system']} | {f(x['recall@5'])} | {f(x['recall@10'])} | {f(x['mrr@10'])} | "
                     f"{x['questions_with_hit@10'] if x['questions_with_hit@10'] is not None else '—'}/{x['questions']} | "
                     f"{f(x['candidate_recall'])} | {f(x['latency_ms_median'], 1)} | {f(x['latency_ms_p95'], 1)} |")
    if s["comparisons"]:
        lines += ["", "## Hybrid minus BM25", "", "| Metric | Difference | Relative change | Better |", "|---|---|---|---|"]
        for c in s["comparisons"]:
            rel = f"{c['relative_change_pct']:+.1f}%" if c["relative_change_pct"] is not None else "n/a (baseline 0)"
            lines.append(f"| {c['metric']} | {c['difference_pp']:+.1f} pp | {rel} | {c['better']} |")
    by = {x["system"]: x for x in s["systems"]}
    if "bm25" in by and "hybrid" in by and by["bm25"]["latency_ms_median"] and by["hybrid"]["latency_ms_median"]:
        b, h = by["bm25"], by["hybrid"]
        lines += ["", "## Latency (retrieval only, lower is better)", "",
                  "| Statistic | BM25 (ms) | ChronoLegal (ms) | Difference (ms) | ChronoLegal ÷ BM25 |", "|---|---|---|---|---|"]
        for label, k in (("Median", "latency_ms_median"), ("p95", "latency_ms_p95"), ("Mean", "latency_ms_mean")):
            if b.get(k) and h.get(k):
                lines.append(f"| {label} | {b[k]:.1f} | {h[k]:.1f} | {h[k] - b[k]:+.1f} | {h[k] / b[k]:.1f}× |")
    breakdown = (run.get("latency_breakdown") or {}).get("hybrid")
    if breakdown:
        lines += ["", "### ChronoLegal stages (ms)", "", "| Stage | Median | p95 |", "|---|---|---|"]
        for stage, v in breakdown.items():
            if isinstance(v, dict):
                lines.append(f"| {stage} | {v['median']:.1f} | {v['p95']:.1f} |")
    m = cfg.get("measurement") or {}
    if m:
        lines += ["", f"Measured with {m.get('trials', 1)} trial(s) per question after untimed warm-up queries; "
                      f"query-vector cache: {m.get('query_embedding_cache', 'n/a')}; CPU: {m.get('cpu', 'n/a')} "
                      f"({m.get('logical_cpus', '?')} logical, torch threads {m.get('torch_threads', '?')}); "
                      f"power: {m.get('power', 'n/a')}."]
    lines += ["", "## Method", "",
              "BM25 = BM25Okapi over the passages in scope (index prebuilt once per scope, as `RAGPipeline._bm25_rank` "
              "tokenises). Hybrid = the production retrieval stages "
              "(query rewrite → LegalBERT dense retrieval → BM25 + RRF fusion → cross-encoder rerank). Recall@k is the share "
              "of labelled relevant passages in the top k; MRR@10 averages 1 / rank of the first relevant passage. "
              "The vector store is read-only during runs.",
              "", "## Limitations", "",
              "Results depend on the size of the corpus and on the relevance labels of the dataset; differences on small "
              "datasets are preliminary and not tested for statistical significance here. See run_config.json for the exact "
              "configuration, models and library versions."]
    return "\n".join(lines) + "\n"


# ─── Starting runs ──────────────────────────────────────────────────────────

# Each question is retrieved this many times per system; latency statistics
# cover every one (quality comes from the first — rankings are deterministic).
DEFAULT_TRIALS = 3
MAX_TRIALS = 5

# ─── Three-way presets (BM25 vs dense vs ChronoLegal) ──────────────────────
#
# Both presets read the SAME dataset file and relevance labels as the full
# 30-question benchmark; "quick" only keeps six of its questions. The presets
# are fixed here (the client cannot change their questions, systems or
# trials), so every Quick run is the same comparison.
#
# The six questions were chosen by question type and judgment, before any
# three-way run, one per kind of question in the set:
#   ak02  statistics lookup            (Arnesh Kumar)
#   ak07  procedural duty               (Arnesh Kumar, 5 labelled passages)
#   ak12  outcome of the case           (Arnesh Kumar; both earlier systems missed it)
#   x01   question spanning both judgments (6 labelled passages)
#   dk02  constitutional doctrine       (D.K. Basu, Article 21)
#   dk11  specific custodial requirement (D.K. Basu)
# dk16 / dk17 (compensation, sovereign immunity) were left out: Rudul Sah,
# added to the library after the labels were made, covers the same ground and
# its passages are unlabelled. On the last full BM25-vs-hybrid run these six
# gave BM25 R@10 0.55 / MRR 0.64 and hybrid 0.62 / 0.83 (all 30: 0.53 / 0.62
# and 0.67 / 0.84) — the subset narrows ChronoLegal's recall lead rather than
# widening it. Six questions are a demonstration sample, not an evaluation.
THREE_WAY_SYSTEMS = ("bm25", "dense", "hybrid")
QUICK_QUESTION_IDS = ("ak02", "ak07", "ak12", "x01", "dk02", "dk11")
PRESETS: dict[str, dict] = {
    "quick": {"dataset_id": "retrieval_2026-10-12", "question_ids": QUICK_QUESTION_IDS,
              "systems": THREE_WAY_SYSTEMS, "trials": 1, "rewrite": "off",
              "label": "Quick benchmark (demonstration sample)"},
    "extended": {"dataset_id": "retrieval_2026-10-12", "question_ids": None,
                 "systems": THREE_WAY_SYSTEMS, "trials": 1, "rewrite": "off",
                 "label": "Extended benchmark (all 30 questions)"},
}


def presets_info() -> list[dict]:
    return [{"id": k, "label": v["label"], "dataset_id": v["dataset_id"],
             "question_ids": list(v["question_ids"]) if v["question_ids"] else None,
             "systems": list(v["systems"]), "trials": v["trials"], "rewrite": v["rewrite"]} for k, v in PRESETS.items()]


def validate_request(req: dict, corpus) -> dict:
    from dataclasses import replace

    from benchmarks.retrieval.systems import APP_SYSTEMS, END_TO_END_SYSTEMS, EXPERIMENTS

    preset_id = req.get("preset")
    preset = None
    if preset_id:
        if preset_id not in PRESETS:
            raise BenchmarkError(f"preset must be one of {sorted(PRESETS)}")
        preset = PRESETS[preset_id]
        # A preset fixes everything that affects the comparison.
        req = {**req, "dataset_id": preset["dataset_id"], "experiment": "end_to_end", "systems": list(preset["systems"]),
               "trials": preset["trials"], "rewrite": preset["rewrite"], "replay_run_id": None}
    experiment = req.get("experiment") or "end_to_end"
    if experiment not in EXPERIMENTS:
        raise BenchmarkError(f"experiment must be one of {sorted(EXPERIMENTS)}")
    systems = tuple(req.get("systems") or END_TO_END_SYSTEMS)
    if experiment == "end_to_end":
        if not systems or len(set(systems)) != len(systems) or any(s not in APP_SYSTEMS for s in systems):
            raise BenchmarkError("systems must be one or more of bm25, dense and hybrid")
    else:
        systems = ("bm25", "hybrid")  # matched experiments always compare both rankers
    rewrite = req.get("rewrite") or "off"
    if rewrite not in REWRITE_MODES:
        raise BenchmarkError(f"rewrite must be one of {list(REWRITE_MODES)}")
    if rewrite != "off" and experiment == "end_to_end" and "hybrid" not in systems:
        rewrite = "off"  # BM25 never uses the rewrite
    dataset = get_dataset(req.get("dataset_id") or "", corpus)
    question_ids = None
    if preset and preset["question_ids"]:
        wanted = set(preset["question_ids"])
        found = {q.id for q in dataset.questions}
        if not wanted <= found:
            raise BenchmarkError(f"The {preset_id} preset's questions are missing from the dataset: "
                                 f"{sorted(wanted - found)}", 422)
        # Same labels, same order as the dataset file; only the other questions are left out.
        dataset = replace(dataset, questions=tuple(q for q in dataset.questions if q.id in wanted))
        question_ids = [q.id for q in dataset.questions]
    replay = None
    replay_from = req.get("replay_run_id")
    if rewrite == "replay":
        if not replay_from:
            raise BenchmarkError("replay needs replay_run_id (a previous run with rewrites)")
        replay = _read_json(_run_dir(replay_from) / "rewrites.json")
        if not replay:
            raise BenchmarkError("That run has no saved query rewrites")
        missing = [q.id for q in dataset.questions if q.id not in replay]
        if missing:
            raise BenchmarkError(f"That run has no rewrite for {len(missing)} question(s), e.g. {missing[:3]}")
    trials = req.get("trials", DEFAULT_TRIALS)
    if not isinstance(trials, int) or isinstance(trials, bool) or not 1 <= trials <= MAX_TRIALS:
        raise BenchmarkError(f"trials must be a whole number from 1 to {MAX_TRIALS}")
    return {"dataset": dataset, "dataset_id": req["dataset_id"], "experiment": experiment, "systems": list(systems),
            "rewrite": rewrite, "replay": replay, "replay_run_id": replay_from if rewrite == "replay" else None,
            "trials": trials, "preset": preset_id or None, "question_ids": question_ids}


def active_run_id() -> str | None:
    for run_id, task in list(_active.items()):
        if task.done():
            _active.pop(run_id, None)
        else:
            return run_id
    return None


def _fingerprint_sha(corpus) -> str:
    from benchmarks.retrieval.runner import corpus_fingerprint

    return corpus_fingerprint(corpus)["sha256"]


def cancel_run(run_id: str) -> dict:
    """Cancels a run started in this server process. The run stops at its next
    await (after the retrieval in progress) and is recorded as cancelled."""
    path = _run_dir(run_id)
    task = _active.get(run_id)
    if task is None or task.done():
        raise BenchmarkError("This run is not running, so it cannot be cancelled.", 409)
    task.cancel()
    return {**_status(run_id, path), "cancel_requested": True}


class _Guarded:
    """A system whose failed retrieval becomes an empty, flagged result."""

    def __init__(self, system) -> None:
        self.system, self.name = system, system.name

    async def retrieve(self, question, depth: int):
        from benchmarks.retrieval.systems import Retrieval

        t0 = time.perf_counter()
        try:
            return await self.system.retrieve(question, depth)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"Benchmark retrieval failed ({self.name}, {getattr(question, 'id', '?')}): {e!r}")
            return Retrieval([], (time.perf_counter() - t0) * 1000, {"error": f"{type(e).__name__}: {e}"[:300]})


def start_run(req: dict, user_id: str, loaded=None) -> dict:
    """`loaded`: (corpus, collection) already read by the caller (the API
    reads it in a worker thread); otherwise it is read here."""
    if active_run_id():
        raise BenchmarkError("A benchmark is already running. Wait for it to finish.", 409)
    corpus, collection = loaded or load_corpus_cached(force=True)
    v = validate_request(req, corpus)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
    path = _runs_dir() / run_id
    path.mkdir(parents=True, exist_ok=False)
    status = {
        "id": run_id, "state": "queued", "source": "app",
        "created_at": datetime.now(timezone.utc).isoformat(), "started_at": None, "finished_at": None,
        "progress": {"done": 0, "total": len(v["dataset"].questions) * len(v["systems"]),
                     "questions_done": 0, "questions_total": len(v["dataset"].questions),
                     "systems": v["systems"]},
        "live": None,
        "integrity": {"before": _fingerprint_sha(corpus), "after": None, "unchanged": None},
        "request": {"dataset_id": v["dataset_id"], "experiment": v["experiment"], "systems": v["systems"],
                    "rewrite": v["rewrite"], "replay_run_id": v["replay_run_id"], "cutoffs": [5, 10], "mrr_cutoff": 10,
                    "trials": v.get("trials", 1), "preset": v.get("preset"), "question_ids": v.get("question_ids")},
        "retrievals": {s: {"ok": 0, "failed": 0} for s in v["systems"]},
        "requested_by": str(user_id), "error": None,
    }
    _write_json(path / "status.json", status)
    _active[run_id] = asyncio.get_running_loop().create_task(_execute(run_id, path, v, corpus, collection))
    return status


async def _execute(run_id: str, path: Path, v: dict, corpus, collection) -> None:
    from app.services.ai.embedding_service import EmbeddingService
    from app.services.ai.rag_pipeline import RAGPipeline, rewrite_query
    from benchmarks.retrieval.runner import CUTOFFS, MRR_CUTOFF, aggregate, build_config, run_benchmark, write_outputs
    from benchmarks.retrieval.systems import (APP_SYSTEMS, EXPERIMENTS, build_systems, load_corpus, make_rewriter,
                                              measurement_conditions, warm_up)

    status = _read_json(path / "status.json") or {}

    def save(**changes):
        status.update(changes)
        _write_json(path / "status.json", status)

    try:
        save(state="running", started_at=datetime.now(timezone.utc).isoformat())
        rag = RAGPipeline()
        rag._embedder = EmbeddingService()
        rag._embedder._collection = collection  # the read-only wrapper
        # Every timed query computes its own query vector (in every trial), so
        # a repeated run or trial never times a cache hit.
        rag._embedder.query_cache = False
        rewrite, mode = make_rewriter(v["rewrite"], rewrite_query=rewrite_query, replay=v["replay"])
        systems = build_systems(rag, corpus, v["experiment"], rewrite, tuple(v["systems"]), allowed=APP_SYSTEMS)
        n_systems = len(systems)
        progress = dict(status["progress"], systems=[s.name for s in systems])
        partial: list = []
        last = [0.0]
        question_finished = [False]

        counts = status.setdefault("retrievals", {})

        def on_result(result):
            partial.append(result)
            c = counts.setdefault(result.system, {"ok": 0, "failed": 0})
            c["failed" if result.details.get("error") else "ok"] += 1
            if len(partial) % n_systems == 0:
                # A question is finished by every system: refresh the live
                # aggregates over exactly the finished questions.
                progress["questions_done"] = len(partial) // n_systems
                status["live"] = {"questions": progress["questions_done"], **summarize(aggregate(partial))}
                question_finished[0] = True

        def on_progress(done, total):
            progress.update(done=done, total=total)
            now = time.monotonic()
            # Always saved when a question finishes (live metrics); otherwise at most every 0.5 s.
            if question_finished[0] or now - last[0] > 0.5 or done == total:
                question_finished[0] = False
                last[0] = now
                save(progress=dict(progress))

        # Untimed: build the indexes and run warm-up queries through each
        # system, so the first question measures steady state.
        save(state="running", phase="warming_up")
        warm = await warm_up(rag, systems, v["dataset"])
        save(phase="measuring")
        trials = v.get("trials", 1)
        # A retrieval that raises is recorded as failed (empty ranking, counted in
        # "retrievals") instead of ending the whole run.
        results = await run_benchmark(v["dataset"], [_Guarded(s) for s in systems], on_progress=on_progress,
                                      on_result=on_result, trials=trials)

        save(state="finalizing", progress=dict(progress))
        reread = await asyncio.to_thread(load_corpus, collection)
        integrity = {**status["integrity"], "after": _fingerprint_sha(reread)}
        integrity["unchanged"] = integrity["before"] == integrity["after"]
        depth = max(max(CUTOFFS), MRR_CUTOFF)
        rewrite_desc = f"replay:{v['replay_run_id']}" if mode == "replay" else (
            f"llm:{getattr(settings, 'LLM_PROVIDER', '')}" if mode == "llm" else "off")
        config = build_config(settings, v["dataset"], corpus, rewrite_mode=rewrite_desc, depth=depth, warmup_ms=warm,
                              measurement=measurement_conditions(rag, trials=trials, warmup=warm))
        config["experiment"] = EXPERIMENTS[v["experiment"]]
        config["systems_run"] = [s.name for s in systems]
        if v.get("preset"):
            config["preset"] = {"id": v["preset"], "label": PRESETS[v["preset"]]["label"],
                                "question_ids": v.get("question_ids"),
                                "note": "Same dataset file and relevance labels as the full benchmark"
                                        + ("; only these questions were run." if v.get("question_ids") else ".")}
        config["source"] = "chronolegal-app"
        config["integrity"] = integrity
        write_outputs(path, results, aggregate(results), config)
        if not integrity["unchanged"]:
            save(state="failed", integrity=integrity, finished_at=datetime.now(timezone.utc).isoformat(),
                 error="The corpus changed while the benchmark ran (fingerprint before and after differ), "
                       "so these results are not comparable. Run it again.")
            logger.warning(f"Benchmark run {run_id}: corpus changed during the run")
        else:
            save(state="completed", integrity=integrity, retrievals=counts, finished_at=datetime.now(timezone.utc).isoformat())
            logger.info(f"Benchmark run {run_id} completed ({len(results)} results)")
    except asyncio.CancelledError:
        save(state="cancelled", finished_at=datetime.now(timezone.utc).isoformat(),
             error="Cancelled before it finished. Live metrics cover only the questions completed by then.")
        logger.info(f"Benchmark run {run_id} cancelled")
    except Exception as e:  # recorded on the run, never raised into the server
        logger.exception(f"Benchmark run {run_id} failed")
        save(state="failed", finished_at=datetime.now(timezone.utc).isoformat(), error=f"{type(e).__name__}: {e}"[:500])
    finally:
        _active.pop(run_id, None)
