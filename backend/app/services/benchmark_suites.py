"""Additional benchmark suites: retrieval ablation, legal answer quality and
efficiency/robustness (see benchmarks/suites).

Built on the same pieces as app/services/benchmark_runs.py — the labelled
datasets, the read-only corpus, the runner, warm-up and the reproducibility
record — and stored the same way, as files only:
  <BENCHMARK_RESULTS_DIR>/suites/<suite>/<run_id>/
    status.json          state, progress, error
    run_config.json      dataset, corpus fingerprint, settings, models, git, hardware, protocol
    results.json         the machine-readable report (everything the page shows)
    per_question.csv     one row per (question, configuration)
    ...                  suite-specific files (see DOWNLOADS)

Safety: the vector store is opened read-only (ReadOnlyCollection), nothing is
written to the application database, ids and paths are validated, and only
one benchmark (of any kind) runs at a time.
"""

import asyncio
import csv
import io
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
from app.services import benchmark_runs as runs

SUITES = {
    "ablation": "Retrieval ablation: BM25 only, dense only, hybrid without rerank, full ChronoLegal",
    "answer_quality": "Legal answer quality: same LLM and prompts, BM25 evidence vs ChronoLegal evidence",
    "robustness": "Efficiency and robustness: quality and latency by query category and corpus scope",
}
DOWNLOADS = {
    "results.json": "application/json",
    "run_config.json": "application/json",
    "per_question.csv": "text/csv",
    "aggregate_metrics.csv": "text/csv",
    "latency_breakdown.json": "application/json",
    "rewrites.json": "application/json",
    "review_packet.csv": "text/csv",
    "review_template.csv": "text/csv",
    "human_grades.csv": "text/csv",
    "report.md": "text/markdown",
}
DEFAULT_TRIALS = 3
MAX_TRIALS = 5
JUDGE_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")
CATEGORIES_FILE = "categories.json"
UNSUPPORTED_FILE = "unsupported_questions.json"

METRIC_DEFINITIONS = {
    "recall@k": "share of a question's labelled relevant passages in the top k, averaged over questions",
    "mrr@10": "mean over questions of 1 / rank of the first labelled relevant passage in the top 10 (0 if none)",
    "ndcg@10": "binary-relevance nDCG: DCG of the top 10 over the DCG of an ideal ranking, averaged over questions",
    "candidate_recall": "share of the labelled relevant passages present anywhere in the configuration's candidate pool",
    "latency": "retrieval time per query in ms (excludes answer generation); median and nearest-rank p95 over "
               "every timed query (questions x trials), after untimed warm-up",
    "end_to_end_latency": "retrieval + answer generation for one answer, ms (answer-quality suite)",
    "difference_ci": "paired by question: mean difference with a 95% percentile bootstrap interval "
                     "(10,000 resamples, fixed seed); a 'clear' win needs the whole interval on one side of zero",
}


class SuiteError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ─── Storage ─────────────────────────────────────────────────────────────────

def suites_root() -> Path:
    return runs.results_root() / "suites"


def _check_suite(suite: str) -> str:
    if suite not in SUITES:
        raise SuiteError("Unknown benchmark suite", 404)
    return suite


def _run_dir(suite: str, run_id: str, must_exist: bool = True) -> Path:
    _check_suite(suite)
    if not isinstance(run_id, str) or not runs.SAFE_ID.match(run_id) or ".." in run_id:
        raise SuiteError("Unknown run", 404)
    root = runs.results_root()
    path = (suites_root() / suite / run_id).resolve()
    if root not in path.parents:
        raise SuiteError("Unknown run", 404)
    if must_exist and not path.is_dir():
        raise SuiteError("Unknown run", 404)
    return path


def _write_json(path: Path, data: Any) -> None:
    """Atomic write. On Windows the final rename can fail for a moment while
    another request is reading the file (WinError 5), so it is retried."""
    tmp = path.with_name(path.name + f".{secrets.token_hex(3)}.tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
    for attempt in range(20):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 19:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_active: dict[str, asyncio.Task] = {}


def active_run() -> str | None:
    for key, task in list(_active.items()):
        if task.done():
            _active.pop(key, None)
        else:
            return key
    return None


def busy_reason() -> str | None:
    """Why a new run cannot start now (one benchmark of any kind at a time,
    so runs never compete for the CPU and skew each other's latency)."""
    if active_run():
        return "A benchmark suite is already running. Wait for it to finish."
    if runs.active_run_id():
        return "A main-comparison benchmark is running. Wait for it to finish."
    return None


# ─── Dataset helpers ─────────────────────────────────────────────────────────

def _dataset_dir(dataset_id: str) -> Path:
    return runs._dataset_path(dataset_id).parent


def ensure_categories(dataset_id: str, dataset, corpus) -> tuple[dict, str]:
    """The fixed category assignment for this dataset, created from the rules
    the first time it is needed (before any run uses it) and never rewritten."""
    from benchmarks.suites import categories as cat

    path = _dataset_dir(dataset_id) / CATEGORIES_FILE
    if path.is_file():
        try:
            return cat.load_record(path, dataset)
        except ValueError as e:
            raise SuiteError(f"{CATEGORIES_FILE}: {e}", 422)
    unsupported, _ = load_unsupported(dataset_id)
    text = dict(zip(corpus.ids, corpus.documents))
    record = cat.build_record(dataset, text, unsupported)
    sha = cat.save_record(path, record)
    logger.info(f"Category assignment written for {dataset_id} ({len(record['questions'])} questions)")
    return record, sha


def load_unsupported(dataset_id: str) -> tuple[list[dict], str | None]:
    from benchmarks.suites.categories import load_unsupported as _load

    try:
        return _load(_dataset_dir(dataset_id) / UNSUPPORTED_FILE)
    except ValueError as e:
        raise SuiteError(f"{UNSUPPORTED_FILE}: {e}", 422)


def label_provenance(dataset) -> dict:
    desc = dataset.description or ""
    return {
        "dataset_version": dataset.version,
        "dataset_sha256": dataset.sha256,
        "description": desc,
        "human_reviewed": False if re.search(r"should be reviewed by a human|not yet reviewed|human review pending",
                                             desc, re.IGNORECASE) else None,
    }


# ─── Requests ────────────────────────────────────────────────────────────────

def validate(suite: str, req: dict, corpus) -> dict:
    from benchmarks.suites.ablation import CONFIGS

    _check_suite(suite)
    dataset = runs.get_dataset(req.get("dataset_id") or "", corpus)
    rewrite = req.get("rewrite") or "off"
    if rewrite not in ("off", "llm"):
        raise SuiteError("rewrite must be 'off' or 'llm'")
    trials = req.get("trials", DEFAULT_TRIALS if suite != "answer_quality" else 1)
    if not isinstance(trials, int) or isinstance(trials, bool) or not 1 <= trials <= MAX_TRIALS:
        raise SuiteError(f"trials must be a whole number from 1 to {MAX_TRIALS}")
    v = {"suite": suite, "dataset": dataset, "dataset_id": req["dataset_id"], "rewrite": rewrite, "trials": trials}
    if suite == "ablation":
        configs = req.get("configs") or list(CONFIGS)
        if not isinstance(configs, list) or any(c not in CONFIGS for c in configs) or len(set(configs)) != len(configs):
            raise SuiteError(f"configs must be a subset of {list(CONFIGS)}")
        v["configs"] = [c for c in CONFIGS if c in configs]  # fixed A-D order
    if suite == "answer_quality":
        judge = req.get("judge") or "none"
        if judge not in ("none", "llm"):
            raise SuiteError("judge must be 'none' or 'llm'")
        model = req.get("judge_model") or JUDGE_MODELS[0]
        if model not in JUDGE_MODELS:
            raise SuiteError(f"judge_model must be one of {list(JUDGE_MODELS)}")
        v.update(judge=judge, judge_model=model, include_unsupported=bool(req.get("include_unsupported", True)))
    return v


def start(suite: str, req: dict, user_id: str, loaded=None) -> dict:
    reason = busy_reason()
    if reason:
        raise SuiteError(reason, 409)
    corpus, collection = loaded or runs.load_corpus_cached(force=True)
    v = validate(suite, req, corpus)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
    path = _run_dir(suite, run_id, must_exist=False)
    path.mkdir(parents=True, exist_ok=False)
    status = {
        "id": run_id, "suite": suite, "state": "queued", "phase": None,
        "created_at": datetime.now(timezone.utc).isoformat(), "started_at": None, "finished_at": None,
        "progress": {"done": 0, "total": None, "label": "Queued"},
        "request": {k: v[k] for k in v if k not in ("dataset",)},
        "requested_by": str(user_id), "error": None, "warnings": [],
        "integrity": {"before": runs._fingerprint_sha(corpus), "after": None, "unchanged": None},
    }
    _write_json(path / "status.json", status)
    key = f"{suite}:{run_id}"
    _active[key] = asyncio.get_running_loop().create_task(_execute(suite, run_id, path, v, corpus, collection, status))
    return status


def cancel(suite: str, run_id: str) -> dict:
    path = _run_dir(suite, run_id)
    task = _active.get(f"{suite}:{run_id}")
    if task is None or task.done():
        raise SuiteError("This run is not running, so it cannot be cancelled.", 409)
    task.cancel()
    return {**(_read_json(path / "status.json") or {}), "cancel_requested": True}


# ─── Execution ───────────────────────────────────────────────────────────────

def _pipeline(collection):
    from app.services.ai.embedding_service import EmbeddingService
    from app.services.ai.rag_pipeline import RAGPipeline

    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = collection  # the read-only wrapper
    rag._embedder.query_cache = False  # every timed query embeds its own question
    return rag


def _base_config(v: dict, corpus, rag, *, trials: int, warm: dict, rewrite_desc: str) -> dict:
    from benchmarks.retrieval.runner import CUTOFFS, MRR_CUTOFF, build_config
    from benchmarks.retrieval.systems import measurement_conditions

    cfg = build_config(settings, v["dataset"], corpus, rewrite_mode=rewrite_desc, depth=max(max(CUTOFFS), MRR_CUTOFF),
                       warmup_ms=warm, measurement=measurement_conditions(rag, trials=trials, warmup=warm))
    cfg["suite"] = {"id": v["suite"], "description": SUITES[v["suite"]]}
    cfg["labels"] = label_provenance(v["dataset"])
    cfg["metric_definitions"] = METRIC_DEFINITIONS
    cfg["cache_policy"] = {"query_vector_cache": "off", "answer_cache": "not used (retrieval and generation called directly)",
                           "rewrite": rewrite_desc}
    cfg["source"] = "chronolegal-app"
    return cfg


async def _execute(suite: str, run_id: str, path: Path, v: dict, corpus, collection, status: dict) -> None:
    def save(**changes):
        status.update(changes)
        _write_json(path / "status.json", status)

    try:
        save(state="running", started_at=datetime.now(timezone.utc).isoformat())
        runner = {"ablation": _run_ablation, "answer_quality": _run_answer_quality, "robustness": _run_robustness}[suite]
        results, config = await runner(run_id, path, v, corpus, collection, save, status)
        save(state="finalizing", phase="checking corpus")
        from benchmarks.retrieval.systems import load_corpus

        reread = await asyncio.to_thread(load_corpus, collection)
        integrity = {**status["integrity"], "after": runs._fingerprint_sha(reread)}
        integrity["unchanged"] = integrity["before"] == integrity["after"]
        config["integrity"] = integrity
        _write_json(path / "run_config.json", config)
        results["run"] = {"id": run_id, "suite": suite, "created_at": status["created_at"]}
        _write_json(path / "results.json", results)
        if not integrity["unchanged"]:
            save(state="failed", integrity=integrity, finished_at=datetime.now(timezone.utc).isoformat(),
                 error="The corpus changed while the benchmark ran, so these results are not comparable. Run it again.")
        else:
            save(state="completed", integrity=integrity, phase=None, finished_at=datetime.now(timezone.utc).isoformat())
            logger.info(f"Benchmark suite {suite} run {run_id} completed")
    except asyncio.CancelledError:
        save(state="cancelled", finished_at=datetime.now(timezone.utc).isoformat(),
             error="Cancelled before it finished; no results were saved as complete.")
    except SuiteError as e:
        save(state="failed", finished_at=datetime.now(timezone.utc).isoformat(), error=str(e))
    except Exception as e:  # recorded on the run, never raised into the server
        logger.exception(f"Benchmark suite {suite} run {run_id} failed")
        save(state="failed", finished_at=datetime.now(timezone.utc).isoformat(), error=f"{type(e).__name__}: {e}"[:500])
    finally:
        _active.pop(f"{suite}:{run_id}", None)


def _progress_hooks(save, status: dict, label: str):
    last = [0.0]

    def on_progress(done, total):
        now = time.monotonic()
        if now - last[0] > 0.5 or done == total:
            last[0] = now
            save(progress={"done": done, "total": total, "label": label})
    return on_progress


def _rewriter(v: dict):
    from app.services.ai.rag_pipeline import rewrite_query
    from benchmarks.retrieval.systems import make_rewriter

    rewrite, mode = make_rewriter(v["rewrite"], rewrite_query=rewrite_query)
    return rewrite, (f"llm:{getattr(settings, 'LLM_PROVIDER', '')}" if mode == "llm" else "off")


def _add_ndcg(results) -> None:
    from benchmarks.suites.stats import ndcg_at_k

    for r in results:
        r.metrics["ndcg@10"] = ndcg_at_k(r.ranked_ids, r.relevant_ids, 10)


def _aggregates(results) -> list[dict]:
    from benchmarks.retrieval.runner import aggregate

    rows = aggregate(results)
    for row in rows:
        rs = [r for r in results if r.system == row["system"]]
        row["ndcg@10"] = round(statistics.fmean(r.metrics["ndcg@10"] for r in rs), 4)
        row["relevant_passages_mean"] = round(statistics.fmean(len(r.relevant_ids) for r in rs), 2)
        row["errors"] = sum(1 for r in rs if r.details.get("error"))
    return rows


QUALITY_KEYS = (("recall@5", "Recall@5"), ("recall@10", "Recall@10"), ("rr@10", "MRR@10"), ("ndcg@10", "nDCG@10"))


def compare(results, baseline: str, candidate: str, *, label_suffix: str = "") -> list[dict]:
    """Paired comparisons candidate - baseline over the questions both ran."""
    from benchmarks.retrieval.runner import latency_samples
    from benchmarks.suites.stats import paired_bootstrap, verdict

    by = {(r.question_id, r.system): r for r in results}
    qids = [q for q in dict.fromkeys(r.question_id for r in results) if (q, baseline) in by and (q, candidate) in by]
    out = []
    if not qids:
        return out
    for key, label in QUALITY_KEYS:
        ci = paired_bootstrap([by[(q, baseline)].metrics[key] for q in qids], [by[(q, candidate)].metrics[key] for q in qids])
        out.append({"metric": label + label_suffix, "key": key, "baseline": baseline, "candidate": candidate,
                    "higher_is_better": True, **ci, "verdict": verdict(ci, True)})
    med = lambda r: statistics.median(latency_samples(r))  # noqa: E731
    ci = paired_bootstrap([med(by[(q, baseline)]) for q in qids], [med(by[(q, candidate)]) for q in qids])
    out.append({"metric": "Median latency (ms)" + label_suffix, "key": "latency_ms", "baseline": baseline,
                "candidate": candidate, "higher_is_better": False, **ci, "verdict": verdict(ci, False)})
    return out


def _winners(aggregates: list[dict]) -> dict:
    """Which configuration has the best value of each metric (ties listed)."""
    keys = {"recall@5": True, "recall@10": True, "mrr@10": True, "ndcg@10": True,
            "latency_ms_median": False, "latency_ms_p95": False}
    out = {}
    for k, higher in keys.items():
        vals = [(a["system"], a.get(k)) for a in aggregates if a.get(k) is not None]
        if not vals:
            continue
        best = max(v for _, v in vals) if higher else min(v for _, v in vals)
        out[k] = [s for s, v in vals if v == best]
    return out


def _per_question(results, categories: dict | None) -> list[dict]:
    rows: dict[str, dict] = {}
    cats = (categories or {}).get("questions") or {}
    for r in results:
        q = rows.setdefault(r.question_id, {"question_id": r.question_id, "question": r.question,
                                            "relevant_passages": len(r.relevant_ids),
                                            "categories": (cats.get(r.question_id) or {}).get("categories", []),
                                            "systems": {}})
        q["systems"][r.system] = {k: round(v, 4) for k, v in r.metrics.items()} | {
            "first_relevant_rank": r.first_relevant_rank, "latency_ms": r.latency_ms,
            "candidates": r.details.get("candidates"), "error": r.details.get("error")}
    return list(rows.values())


def by_category(results, categories: dict | None, systems: list[str]) -> list[dict]:
    from benchmarks.retrieval.runner import latency_samples
    from benchmarks.suites.stats import percentile

    cats = (categories or {}).get("questions") or {}
    names = ["keyword_heavy", "paraphrased", "legal_principle", "multi_passage"]
    out = []
    for name in names:
        qids = {q for q, c in cats.items() if name in c.get("categories", [])}
        row = {"category": name, "questions": len(qids), "systems": {}}
        for s in systems:
            rs = [r for r in results if r.system == s and r.question_id in qids]
            if not rs:
                continue
            lat = [x for r in rs for x in latency_samples(r)]
            row["systems"][s] = {
                "recall@5": round(statistics.fmean(r.metrics["recall@5"] for r in rs), 4),
                "recall@10": round(statistics.fmean(r.metrics["recall@10"] for r in rs), 4),
                "mrr@10": round(statistics.fmean(r.metrics["rr@10"] for r in rs), 4),
                "ndcg@10": round(statistics.fmean(r.metrics["ndcg@10"] for r in rs), 4),
                "latency_ms_median": round(statistics.median(lat), 2),
                "latency_ms_p95": round(percentile(lat, 0.95), 2),
            }
        out.append(row)
    return out


async def _run_ablation(run_id, path, v, corpus, collection, save, status):
    from benchmarks.retrieval.runner import run_benchmark, write_outputs
    from benchmarks.retrieval.systems import warm_up
    from benchmarks.suites.ablation import CONFIGS, build_ablation_systems

    categories, cat_sha = ensure_categories(v["dataset_id"], v["dataset"], corpus)
    rag = _pipeline(collection)
    rewrite, rewrite_desc = _rewriter(v)
    systems = build_ablation_systems(rag, corpus, rewrite, tuple(v["configs"]))
    save(phase="warming up", progress={"done": 0, "total": None, "label": "Warming up (untimed)"})
    warm = await warm_up(rag, systems, v["dataset"])
    save(phase="measuring")
    results = await run_benchmark(v["dataset"], systems, trials=v["trials"],
                                  on_progress=_progress_hooks(save, status, "Retrievals"))
    _add_ndcg(results)
    aggregates = _aggregates(results)
    config = _base_config(v, corpus, rag, trials=v["trials"], warm=warm, rewrite_desc=rewrite_desc)
    config["configurations"] = {c: CONFIGS[c] for c in v["configs"]}
    config["intentional_differences"] = [
        "B (dense only) retrieves max(10, TOP_K_RETRIEVAL) passages per query so that @10 metrics exist; "
        f"production's dense pool is TOP_K_RETRIEVAL={settings.TOP_K_RETRIEVAL}.",
        "C and D use the production candidate pool unchanged; where it holds fewer than 10 passages, "
        "@10 metrics count only what exists.",
        "A is the main comparison's BM25 baseline (whole corpus, whitespace tokens).",
    ]
    config["categories"] = {"file": CATEGORIES_FILE, "sha256": cat_sha, "rules_version": categories.get("rules_version")}
    write_outputs(path, results, aggregates, config)
    comparisons = [c for base in v["configs"] if base != "hybrid" for c in compare(results, base, "hybrid")] \
        if "hybrid" in v["configs"] else []
    return {
        "suite": "ablation", "configs": v["configs"], "config_labels": {c: CONFIGS[c]["label"] for c in v["configs"]},
        "questions": len(v["dataset"].questions), "trials": v["trials"],
        "aggregates": aggregates, "winners": _winners(aggregates), "comparisons": comparisons,
        "per_question": _per_question(results, categories),
        "by_category": by_category(results, categories, v["configs"]),
        "errors": [{"question_id": r.question_id, "system": r.system, "error": r.details.get("error_message")}
                   for r in results if r.details.get("error")],
    }, config


async def _run_robustness(run_id, path, v, corpus, collection, save, status):
    from benchmarks.retrieval.runner import latency_samples, run_benchmark, write_outputs
    from benchmarks.retrieval.systems import BM25System, HybridSystem, warm_up
    from benchmarks.suites import robustness as rb
    from benchmarks.suites.categories import check_absent
    from benchmarks.suites.stats import percentile

    categories, cat_sha = ensure_categories(v["dataset_id"], v["dataset"], corpus)
    rewrite, rewrite_desc = _rewriter(v)
    first = v["dataset"].questions[0]

    # Cold start: a fresh pipeline's first query, before any warm-up. The
    # embedding and reranker models are process-wide and may already be
    # loaded by the server; this measures index builds + first queries.
    save(phase="cold start", progress={"done": 0, "total": None, "label": "Measuring cold start"})
    cold_rag = _pipeline(collection)
    from app.services.ai import lexical_index

    lexical_index.invalidate()
    cold = {"bm25_ms": await rb.timed_first_query(BM25System(cold_rag, corpus), first),
            "hybrid_ms": await rb.timed_first_query(HybridSystem(cold_rag, corpus, rewrite), first),
            "note": "first retrieval of a fresh pipeline after clearing the lexical index; includes building the BM25 "
                    "and lexical indexes. Model weights are process-wide and were already loaded by the server."}

    rag = _pipeline(collection)
    levels = {"full": v["dataset"], "judgment": rb.scoped_dataset(v["dataset"])}
    skipped_scoped = [q.id for q in v["dataset"].questions if not rb.judgment_of(q)]
    all_results, level_out = [], {}
    total_steps = sum(len(ds.questions) for ds in levels.values()) * 2
    done_before = [0]
    for level, ds in levels.items():
        systems = [rb.GuardedSystem(BM25System(rag, corpus)), rb.GuardedSystem(HybridSystem(rag, corpus, rewrite))]
        save(phase=f"warming up ({level})")
        warm = await warm_up(rag, [s.inner for s in systems], ds)
        save(phase=f"measuring ({level})")
        offset = done_before[0]
        hook = _progress_hooks(save, status, f"Retrievals ({level} corpus)")

        def on_progress(done, total, offset=offset, hook=hook):
            hook(offset + done, total_steps)
        results = await run_benchmark(ds, systems, trials=v["trials"], on_progress=on_progress)
        done_before[0] += len(ds.questions) * 2
        _add_ndcg(results)
        for r in results:
            r.details["level"] = level
        aggregates = _aggregates(results)
        errors = {s.name: s.errors for s in systems}
        level_out[level] = {
            "questions": len(ds.questions), "warm_up": warm, "aggregates": aggregates,
            "by_category": by_category(results, categories, ["bm25", "hybrid"]),
            "comparisons": compare(results, "bm25", "hybrid"),
            "error_rate": {name: {"errors": sum(1 for e in errs if e["kind"] == "error"),
                                  "timeouts": sum(1 for e in errs if e["kind"] == "timeout"),
                                  "queries": len(ds.questions) * v["trials"],
                                  "rate": len(errs) / (len(ds.questions) * v["trials"])} for name, errs in errors.items()},
            "errors": errors,
            "passages_in_scope": {"full": len(corpus.ids)}.get(level) or
            round(statistics.fmean(len(corpus.scope(q.case_id)[0]) for q in ds.questions), 1),
        }
        for r in results:
            r.system = f"{r.system}@{level}"
        all_results += results

    # Unsupported questions: retrieval cannot be scored (nothing is relevant);
    # what matters is whether ChronoLegal's production evidence gate refuses.
    unsupported, unsupported_sha = load_unsupported(v["dataset_id"])
    hits = check_absent(unsupported, corpus.documents)
    usable = [u for u in unsupported if not hits.get(u["id"])]
    gate = []
    if usable:
        save(phase="unsupported questions")
        hybrid = rb.GuardedSystem(HybridSystem(rag, corpus, rewrite))
        for u in usable:
            from benchmarks.retrieval.systems import _WarmupQuestion

            r = await hybrid.retrieve(_WarmupQuestion(u["id"], u["question"]), 10)
            top = (r.details.get("rerank_scores") or [])[: settings.TOP_K_RERANKED]
            best = max(top) if top else None
            gate.append({"id": u["id"], "question": u["question"], "max_rerank_score": best,
                         "gate_refuses": best is None or best < settings.SIMILARITY_THRESHOLD,
                         "latency_ms": round(r.latency_ms, 1), "error": r.details.get("error")})

    config = _base_config(v, corpus, rag, trials=v["trials"], warm=level_out["full"]["warm_up"], rewrite_desc=rewrite_desc)
    config["levels"] = {"full": "whole collection (production global path)",
                        "judgment": "the question's own judgment (production case-scoped path, case_id filter)"}
    config["timeout_s"] = rb.DEFAULT_TIMEOUT_S
    config["categories"] = {"file": CATEGORIES_FILE, "sha256": cat_sha, "rules_version": categories.get("rules_version")}
    config["unsupported_questions"] = {"file": UNSUPPORTED_FILE, "sha256": unsupported_sha,
                                       "excluded_because_terms_found": {k: v2 for k, v2 in hits.items() if v2}}
    write_outputs(path, all_results, _aggregates(all_results), config)
    return {
        "suite": "robustness", "questions": len(v["dataset"].questions), "trials": v["trials"],
        "cold_start": cold, "levels": level_out, "skipped_at_judgment_level": skipped_scoped,
        "categories": {"rules_version": categories.get("rules_version"), "median_overlap": categories.get("median_overlap"),
                       "counts": {c: sum(1 for q in categories["questions"].values() if c in q["categories"])
                                  for c in ("keyword_heavy", "paraphrased", "legal_principle", "multi_passage")}},
        "unsupported": {"questions": len(unsupported), "used": len(usable), "gate": gate,
                        "gate_refusal_rate": (sum(1 for g in gate if g["gate_refuses"]) / len(gate)) if gate else None,
                        "excluded": {k: v2 for k, v2 in hits.items() if v2}},
        "scaling_note": ("Only two corpus scopes exist in production (one judgment, the whole collection) and the "
                         f"collection holds {len(set(m.get('case_id') for m in corpus.metadatas))} judgments; "
                         "this is too small a range to draw conclusions about larger corpora."),
        "latency_overall": {s: {"median": round(statistics.median(x), 2), "p95": round(percentile(x, 0.95), 2), "n": len(x)}
                            for s in ("bm25@full", "hybrid@full", "bm25@judgment", "hybrid@judgment")
                            if (x := [y for r in all_results if r.system == s for y in latency_samples(r)])},
    }, config


async def _run_answer_quality(run_id, path, v, corpus, collection, save, status):
    from benchmarks.retrieval.systems import BM25System, HybridSystem, _WarmupQuestion, passage_id, warm_up
    from benchmarks.suites import answers as aq
    from benchmarks.suites.categories import check_absent

    rag = _pipeline(collection)
    rewrite, rewrite_desc = _rewriter(v)
    systems = {"bm25": BM25System(rag, corpus), "hybrid": HybridSystem(rag, corpus, rewrite)}
    k = settings.TOP_K_RERANKED
    meta_by_id = {pid: m for pid, m in zip(corpus.ids, corpus.metadatas)}
    text_by_id = dict(zip(corpus.ids, corpus.documents))

    items = [{"id": q.id, "question": q.question, "kind": "supported", "case_id": q.case_id,
              "relevant": list(q.relevant_passage_ids)} for q in v["dataset"].questions]
    unsupported, unsupported_sha = load_unsupported(v["dataset_id"]) if v["include_unsupported"] else ([], None)
    hits = check_absent(unsupported, corpus.documents)
    items += [{"id": u["id"], "question": u["question"], "kind": "unsupported", "case_id": None, "relevant": None}
              for u in unsupported if not hits.get(u["id"])]

    save(phase="warming up", progress={"done": 0, "total": len(items) * 2, "label": "Warming up (untimed)"})
    warm = await warm_up(rag, list(systems.values()), v["dataset"])
    rows: list[dict] = []
    partial = path / "answers.partial.json"
    for i, item in enumerate(items):
        order = ["bm25", "hybrid"] if i % 2 == 0 else ["hybrid", "bm25"]
        for name in order:
            save(phase="answering", progress={"done": len(rows), "total": len(items) * 2,
                                              "label": f"Answering {item['id']} ({'ChronoLegal' if name == 'hybrid' else 'BM25'})"})
            q = _WarmupQuestion(item["id"], item["question"], item["case_id"])
            row: dict[str, Any] = {"question_id": item["id"], "system": name, "kind": item["kind"], "question": item["question"]}
            try:
                r = await systems[name].retrieve(q, 10)
                evidence_ids = r.ranked_ids[:k]
                evidence = [{"id": pid, "case_id": meta_by_id[pid].get("case_id"), "case_name": meta_by_id[pid].get("case_name"),
                             "court": meta_by_id[pid].get("court"), "date": meta_by_id[pid].get("date"),
                             "text": text_by_id[pid]} for pid in evidence_ids]
                row.update(retrieval_ms=round(r.latency_ms, 1), evidence_ids=evidence_ids)
                scores = (r.details.get("rerank_scores") or [])[:k]
                gated = name == "hybrid" and (not scores or max(scores) < settings.SIMILARITY_THRESHOLD)
                row["gate"] = None if name != "hybrid" else {"max_rerank_score": max(scores) if scores else None, "refused": gated}
                if not evidence or gated:
                    gen = {"raw_answer": aq.REFUSAL_TEXT, "answer": aq.REFUSAL_TEXT, "generation_ms": 0.0, "llm_attempts": 0}
                else:
                    gen = await aq.generate(item["question"], evidence)
                row.update(gen)
                row["end_to_end_ms"] = round(row["retrieval_ms"] + gen["generation_ms"], 1)
                row["refused"] = aq.is_refusal(gen["raw_answer"])
                row["citations"] = aq.citation_check(gen["raw_answer"], evidence_ids,
                                                     set(item["relevant"]) if item["relevant"] else None)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # counted as a failed answer, never dropped
                row.update(error=f"{type(e).__name__}: {e}"[:300], refused=False,
                           citations={"markers": 0, "invalid_markers": 0, "cited_passages": [], "missing_citations": False})
            rows.append(row)
            _write_json(partial, rows)

    if v["judge"] == "llm":
        await _judge(rows, items, text_by_id, v["judge_model"], run_id, save)

    # Blinded packet for human review (system identities only in blind_key.json, never downloadable).
    _write_review_packet(path, run_id, rows, items, text_by_id)
    summary = {s: aq.summarize_system([r for r in rows if r["system"] == s]) for s in ("bm25", "hybrid")}
    comparisons = _answer_comparisons(rows)
    config = _base_config(v, corpus, rag, trials=1, warm=warm, rewrite_desc=rewrite_desc)
    config["generation"] = {
        "provider": settings.LLM_PROVIDER, "model": settings.GROQ_MODEL if settings.LLM_PROVIDER == "groq" else settings.LLM_MODEL,
        "temperature": settings.LLM_TEMPERATURE, "max_tokens": settings.LLM_MAX_TOKENS,
        "reasoning_effort": getattr(settings, "GROQ_REASONING_EFFORT", None), **aq.prompt_record(),
        "evidence_passages": k, "history": "none", "path": "provenance.document_block + LEGAL_QA prompts + generate_text "
                                                           "+ RAGPipeline._strip_invalid_citations (as RAGPipeline.run)",
        "chronolegal_gate": f"production evidence gate kept: no LLM call when the best rerank score < {settings.SIMILARITY_THRESHOLD}",
        "bm25_gate": "none (BM25 has no reranker); refusals come from the LLM following the same prompt",
        "rate_limits": "LLM calls retried with exponential backoff on rate-limit errors; attempts recorded per answer",
    }
    config["judge"] = None if v["judge"] == "none" else {
        "kind": "automated LLM judge (not ground truth)", "model": v["judge_model"], "rubric_version": aq.JUDGE_RUBRIC_VERSION,
        "system_prompt": aq.JUDGE_SYSTEM, "blinding": "system names withheld; answers judged one at a time in a fixed shuffled order",
        "reference": "the question's labelled relevant passages (AI-labelled; see labels)",
    }
    config["unsupported_questions"] = {"file": UNSUPPORTED_FILE, "sha256": unsupported_sha,
                                       "excluded_because_terms_found": {k2: v2 for k2, v2 in hits.items() if v2}}
    _write_answer_csv(path, rows)
    partial.unlink(missing_ok=True)
    return {
        "suite": "answer_quality", "questions": {"supported": sum(1 for i in items if i["kind"] == "supported"),
                                                 "unsupported": sum(1 for i in items if i["kind"] == "unsupported")},
        "answers": len(rows), "failed": sum(1 for r in rows if r.get("error")),
        "judge": config["judge"] and {"model": v["judge_model"], "rubric_version": aq.JUDGE_RUBRIC_VERSION},
        "systems": summary, "comparisons": comparisons,
        "per_question": [{k2: r.get(k2) for k2 in ("question_id", "system", "kind", "question", "answer", "refused", "error",
                                                    "evidence_ids", "citations", "gate", "judge", "judge_error",
                                                    "retrieval_ms", "generation_ms", "end_to_end_ms", "llm_attempts")}
                         for r in rows],
    }, config


async def _judge(rows, items, text_by_id, model: str, run_id: str, save) -> None:
    from langchain_core.messages import HumanMessage, SystemMessage

    from app.services.ai.llm_provider import _build_llm, _extract_text
    from benchmarks.suites import answers as aq

    llm = _build_llm(provider="groq", model=model, base_url=settings.ollama_base_url, temperature=0.0,
                     max_tokens=1500, timeout=settings.LLM_TIMEOUT_SECONDS)
    item_by = {i["id"]: i for i in items}
    todo = [r for r in rows if r["kind"] == "supported" and not r.get("error")]
    for r in todo:
        if r["refused"]:
            r["judge"] = {"correctness": "abstained", "completeness": 0.0, "citations": [], "claims_total": 0,
                          "claims_supported": 0, "reason": "refused (graded without a judge call)"}
    pending = aq.blind_order([r for r in todo if not r["refused"]], run_id)
    for n, r in enumerate(pending):
        save(phase="judging", progress={"done": n, "total": len(pending), "label": "Automated judge"})
        item = item_by[r["question_id"]]
        prompt = aq.judge_prompt(item["question"], [text_by_id[p] for p in item["relevant"]],
                                 [text_by_id[p] for p in r["evidence_ids"]], r["answer"])
        try:
            reply, _ = await aq.call_with_retry(
                lambda: llm.ainvoke([SystemMessage(content=aq.JUDGE_SYSTEM), HumanMessage(content=prompt)]))
            r["judge"] = aq.parse_judgement(_extract_text(reply.content))
        except asyncio.CancelledError:
            raise
        except Exception as e:
            r["judge_error"] = f"{type(e).__name__}: {e}"[:300]


def _answer_comparisons(rows) -> list[dict]:
    from benchmarks.suites import answers as aq
    from benchmarks.suites.stats import paired_bootstrap, verdict

    b = aq.per_question_scores([r for r in rows if r["system"] == "bm25"])
    h = aq.per_question_scores([r for r in rows if r["system"] == "hybrid"])
    labels = {"judge_correct": "Correct answers (automated judge)", "judge_completeness": "Completeness (automated judge)",
              "appropriate_refusal": "Refuses unsupported questions", "answered": "Answers supported questions"}
    out = []
    for key, label in labels.items():
        qids = [q for q in b if key in b[q] and q in h and key in h[q]]
        if len(qids) < 2:
            continue
        ci = paired_bootstrap([b[q][key] for q in qids], [h[q][key] for q in qids])
        out.append({"metric": label, "key": key, "baseline": "bm25", "candidate": "hybrid", "higher_is_better": True,
                    **ci, "verdict": verdict(ci, True)})
    return out


def _write_answer_csv(path: Path, rows) -> None:
    with open(path / "per_question.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "system", "kind", "refused", "error", "retrieval_ms", "generation_ms", "end_to_end_ms",
                    "citation_markers", "invalid_markers", "missing_citations", "cited_labelled_relevant",
                    "judge_correctness", "judge_completeness", "evidence_ids", "answer"])
        for r in rows:
            c, j = r.get("citations") or {}, r.get("judge") or {}
            w.writerow([r["question_id"], r["system"], r["kind"], r.get("refused"), r.get("error") or "", r.get("retrieval_ms"),
                        r.get("generation_ms"), r.get("end_to_end_ms"), c.get("markers"), c.get("invalid_markers"),
                        c.get("missing_citations"), c.get("cited_labelled_relevant", ""), j.get("correctness", ""),
                        j.get("completeness", ""), "|".join(r.get("evidence_ids") or []), r.get("answer") or ""])


def _write_review_packet(path: Path, run_id: str, rows, items, text_by_id) -> None:
    from benchmarks.suites import answers as aq

    item_by = {i["id"]: i for i in items}
    entries, key = [], {}
    for r in rows:
        if r.get("error"):
            continue
        bid = aq.blind_id(run_id, r["question_id"], r["system"])
        key[bid] = {"question_id": r["question_id"], "system": r["system"]}
        item = item_by[r["question_id"]]
        evidence = "\n\n".join(f"[{n + 1}] {text_by_id[p][:1500]}" for n, p in enumerate(r.get("evidence_ids") or []))
        reference = "\n\n".join(text_by_id[p][:1500] for p in (item["relevant"] or [])) or "(unsupported question: no passage answers it)"
        entries.append({"item_id": bid, "question": item["question"], "answer": r.get("answer") or "",
                        "evidence_passages": evidence, "reference_passages": reference})
    entries = aq.blind_order(entries, run_id + "|review")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["item_id", "question", "answer", "evidence_passages", "reference_passages"])
    w.writeheader(); w.writerows(entries)
    (path / "review_packet.csv").write_text(buf.getvalue(), encoding="utf-8")
    tmpl = io.StringIO()
    tw = csv.writer(tmpl)
    tw.writerow(aq.HUMAN_GRADE_COLUMNS)
    for e in entries:
        tw.writerow([e["item_id"], "", "", "", "", ""])
    (path / "review_template.csv").write_text(tmpl.getvalue(), encoding="utf-8")
    _write_json(path / "blind_key.json", key)


# ─── Reading ─────────────────────────────────────────────────────────────────

def _status(suite: str, run_id: str, path: Path) -> dict:
    st = _read_json(path / "status.json") or {"id": run_id, "suite": suite, "state": "failed", "error": "status.json unreadable"}
    if st.get("state") in ("queued", "running", "finalizing") and f"{suite}:{run_id}" not in _active:
        st = {**st, "state": "interrupted", "error": st.get("error") or "The server stopped before this run finished."}
    return st


def list_runs(suite: str | None = None) -> list[dict]:
    out = []
    for s in ([suite] if suite else list(SUITES)):
        _check_suite(s)
        d = suites_root() / s
        if not d.is_dir():
            continue
        for p in d.iterdir():
            if p.is_dir() and runs.SAFE_ID.match(p.name):
                st = _status(s, p.name, p)
                st.pop("warnings", None)
                out.append(st)
    out.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return out


def _rederive_verdicts(results: dict | None) -> dict | None:
    """Verdicts are recomputed from each comparison's stored interval with the
    current rule, so a run saved before a rule fix (for example the rounding-
    noise tolerance) is shown correctly; the stored file is not modified."""
    from benchmarks.suites.stats import verdict

    if not isinstance(results, dict):
        return results
    groups = [results.get("comparisons") or []] + [d.get("comparisons") or [] for d in (results.get("levels") or {}).values()]
    for comps in groups:
        for c in comps:
            if all(k in c for k in ("n", "ci_low", "ci_high", "higher_is_better")):
                c["verdict"] = verdict(c, c["higher_is_better"])
    return results


def get_run(suite: str, run_id: str) -> dict:
    path = _run_dir(suite, run_id)
    st = _status(suite, run_id, path)
    st["config"] = _read_json(path / "run_config.json")
    if st["state"] == "completed":
        st["results"] = _rederive_verdicts(_read_json(path / "results.json"))
        if suite == "answer_quality":
            st["human_review"] = human_review_summary(path)
        if suite == "robustness":
            st["end_to_end"] = _linked_end_to_end(st.get("config") or {})
    st["files"] = [n for n in DOWNLOADS if (path / n).is_file() or (n == "report.md" and st["state"] == "completed")]
    return st


def _linked_end_to_end(config: dict) -> dict | None:
    """End-to-end latency comes from the newest completed answer-quality run on
    the same dataset and corpus (it is measured there, with generation)."""
    ds, corpus = (config.get("dataset") or {}).get("sha256"), (config.get("corpus") or {}).get("sha256")
    for r in list_runs("answer_quality"):
        if r.get("state") != "completed":
            continue
        p = _run_dir("answer_quality", r["id"])
        cfg = _read_json(p / "run_config.json") or {}
        if (cfg.get("dataset") or {}).get("sha256") == ds and (cfg.get("corpus") or {}).get("sha256") == corpus:
            res = _read_json(p / "results.json") or {}
            return {"run_id": r["id"], "systems": {s: {k: v for k, v in (res.get("systems") or {}).get(s, {}).items()
                                                        if k.startswith(("end_to_end", "generation"))}
                                                    for s in ("bm25", "hybrid")}}
    return None


def human_review_summary(path: Path) -> dict:
    from benchmarks.suites.answers import parse_human_grades
    from benchmarks.suites.stats import cohen_kappa

    key = _read_json(path / "blind_key.json") or {}
    grades_path = path / "human_grades.csv"
    if not grades_path.is_file():
        return {"status": "pending", "items": len(key)}
    try:
        grades = parse_human_grades(grades_path.read_text(encoding="utf-8"), set(key))
    except ValueError as e:
        return {"status": "failed", "error": str(e)}
    results = _read_json(path / "results.json") or {}
    judge = {(r["question_id"], r["system"]): (r.get("judge") or {}).get("correctness") for r in results.get("per_question") or []}
    per_system: dict[str, dict] = {}
    pairs_h, pairs_j = [], []
    for g in grades:
        k = key[g["item_id"]]
        s = per_system.setdefault(k["system"], {"graded": 0, "correct": 0, "completeness": 0.0, "cit_sup": 0, "cit_tot": 0})
        s["graded"] += 1
        s["correct"] += g["correctness"] == "correct"
        s["completeness"] += g["completeness"]
        s["cit_sup"] += g["citations_supported"] or 0
        s["cit_tot"] += g["citations_total"] or 0
        jc = judge.get((k["question_id"], k["system"]))
        if jc:
            pairs_h.append(g["correctness"]); pairs_j.append(jc)
    return {
        "status": "evaluated", "items_graded": len(grades), "items": len(key),
        "systems": {s: {"graded": v["graded"], "correct_rate": v["correct"] / v["graded"],
                        "completeness_mean": v["completeness"] / v["graded"],
                        "citation_support_rate": v["cit_sup"] / v["cit_tot"] if v["cit_tot"] else None}
                    for s, v in per_system.items()},
        "agreement_with_judge": {"items": len(pairs_h), "cohen_kappa": cohen_kappa(pairs_h, pairs_j),
                                 "raw_agreement": (sum(1 for a, b in zip(pairs_h, pairs_j) if a == b) / len(pairs_h)) if pairs_h else None},
    }


def save_human_grades(run_id: str, content: bytes) -> dict:
    from benchmarks.suites.answers import parse_human_grades

    path = _run_dir("answer_quality", run_id)
    if (_read_json(path / "status.json") or {}).get("state") != "completed":
        raise SuiteError("Human grades can be added to a completed run only", 409)
    if len(content) > 2_000_000:
        raise SuiteError("File too large", 413)
    try:
        text = content.decode("utf-8-sig")
        parse_human_grades(text, set(_read_json(path / "blind_key.json") or {}))
    except (UnicodeDecodeError, ValueError) as e:
        raise SuiteError(f"Human grades not accepted: {e}", 422)
    (path / "human_grades.csv").write_text(text, encoding="utf-8")
    return human_review_summary(path)


def download_path(suite: str, run_id: str, filename: str) -> Path:
    if filename not in DOWNLOADS or filename == "report.md":
        raise SuiteError("Not found", 404)
    path = _run_dir(suite, run_id) / filename
    if not path.is_file():
        raise SuiteError("Not found", 404)
    return path


# ─── Where ChronoLegal wins (generated from measured comparisons) ───────────

def wins(suite: str, run: dict) -> list[dict]:
    """Comparisons where full ChronoLegal is clearly better than the BM25
    baseline (the whole 95% interval on its side), with sample sizes."""
    res = run.get("results") or {}
    comps = []
    if suite == "ablation":
        comps = [c for c in res.get("comparisons") or [] if c["baseline"] == "bm25"]
    elif suite == "robustness":
        comps = [{**c, "metric": f"{c['metric']} — {lvl} corpus"} for lvl, d in (res.get("levels") or {}).items()
                 for c in d.get("comparisons") or []]
    elif suite == "answer_quality":
        comps = res.get("comparisons") or []
    return [c for c in comps if c.get("verdict") == "better"]


# ─── Report ──────────────────────────────────────────────────────────────────

def build_report(suite: str, run_id: str) -> str:
    run = get_run(suite, run_id)
    if run["state"] != "completed":
        raise SuiteError("The run has not completed", 409)
    res, cfg = run["results"] or {}, run.get("config") or {}
    ds, corpus = cfg.get("dataset") or {}, cfg.get("corpus") or {}
    lines = [f"# ChronoLegal benchmark — {SUITES[suite]}", "", f"- Run: {run_id} ({run.get('created_at')})",
             f"- Git: {(cfg.get('git') or {}).get('commit') or 'n/a'} (uncommitted changes: {(cfg.get('git') or {}).get('dirty')})",
             f"- Dataset: {ds.get('name')} v{ds.get('version')} ({ds.get('questions')} questions, sha256 {str(ds.get('sha256'))[:12]}…)",
             f"- Corpus: {corpus.get('passages')} passages in {len(corpus.get('judgments') or {})} judgments (sha256 {str(corpus.get('sha256'))[:12]}…)",
             f"- Labels: {(cfg.get('labels') or {}).get('description', '')[:400]}", ""]

    def fmt(x, d=3):
        return "—" if x is None else f"{x:.{d}f}"

    def comp_table(comps):
        out = ["| Metric | Baseline | Candidate | Mean difference | 95% interval | Wins/losses/ties | Verdict |", "|---|---|---|---|---|---|---|"]
        for c in comps:
            out.append(f"| {c['metric']} | {c['baseline']} | {c['candidate']} | {c['mean_difference']:+.3f} | "
                       f"[{c['ci_low']:+.3f}, {c['ci_high']:+.3f}] | {c['wins']}/{c['losses']}/{c['ties']} (n={c['n']}) | {c['verdict']} |")
        return out

    if suite in ("ablation",):
        lines += ["## Results (measured)", "", "| Configuration | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Candidate recall | Pool size | Median ms | p95 ms | Errors |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for a in res.get("aggregates") or []:
            lines.append(f"| {res['config_labels'].get(a['system'], a['system'])} | {fmt(a['recall@5'])} | {fmt(a['recall@10'])} | "
                         f"{fmt(a['mrr@10'])} | {fmt(a.get('ndcg@10'))} | {fmt(a.get('candidate_recall'))} | {fmt(a.get('candidates_mean'), 1)} | "
                         f"{fmt(a['latency_ms_median'], 1)} | {fmt(a['latency_ms_p95'], 1)} | {a.get('errors', 0)} |")
        lines += ["", "## Paired comparisons (full ChronoLegal minus each configuration)", "", *comp_table(res.get("comparisons") or [])]
        lines += ["", "## Intentional differences", "", *[f"- {d}" for d in cfg.get("intentional_differences") or []]]
    elif suite == "robustness":
        for lvl, d in (res.get("levels") or {}).items():
            lines += [f"## {lvl} corpus ({d['questions']} questions, ~{d.get('passages_in_scope')} passages in scope)", "",
                      "| System | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Median ms | p95 ms | Errors+timeouts |", "|---|---|---|---|---|---|---|---|"]
            for a in d["aggregates"]:
                er = d["error_rate"].get(a["system"], {})
                lines.append(f"| {a['system']} | {fmt(a['recall@5'])} | {fmt(a['recall@10'])} | {fmt(a['mrr@10'])} | {fmt(a.get('ndcg@10'))} | "
                             f"{fmt(a['latency_ms_median'], 1)} | {fmt(a['latency_ms_p95'], 1)} | {er.get('errors', 0) + er.get('timeouts', 0)}/{er.get('queries')} |")
            lines += ["", "| Category | n | BM25 R@10 | ChronoLegal R@10 | BM25 MRR | ChronoLegal MRR |", "|---|---|---|---|---|---|"]
            for c in d["by_category"]:
                b, h = c["systems"].get("bm25") or {}, c["systems"].get("hybrid") or {}
                lines.append(f"| {c['category']} | {c['questions']} | {fmt(b.get('recall@10'))} | {fmt(h.get('recall@10'))} | {fmt(b.get('mrr@10'))} | {fmt(h.get('mrr@10'))} |")
            lines += ["", *comp_table(d.get("comparisons") or []), ""]
        u = res.get("unsupported") or {}
        lines += ["## Unsupported questions", "", f"{u.get('used')} of {u.get('questions')} used; ChronoLegal's evidence gate refused "
                  f"{fmt(u.get('gate_refusal_rate'), 2)} of them.", "", f"Cold start: {res.get('cold_start')}", "", res.get("scaling_note", "")]
    elif suite == "answer_quality":
        lines += ["## Results (measured)", "", "| Measure | BM25 evidence | ChronoLegal evidence |", "|---|---|---|"]
        s = res.get("systems") or {}
        rows = [("Answers (failed)", lambda x: f"{x['answers']} ({x['failed']})"),
                ("Refusal rate, unsupported questions", lambda x: fmt(x.get("refusal_rate_unsupported"), 2)),
                ("False refusal rate, supported questions", lambda x: fmt(x.get("false_refusal_rate_supported"), 2)),
                ("Invalid citation markers", lambda x: fmt(x.get("invalid_citation_rate"), 2)),
                ("Answers with no citation", lambda x: fmt(x.get("missing_citation_rate"), 2)),
                ("Cited passages that are labelled relevant", lambda x: fmt(x.get("cited_labelled_relevant_rate"), 2)),
                ("Judge: correct", lambda x: fmt((x.get("judge") or {}).get("correct_rate"), 2)),
                ("Judge: completeness", lambda x: fmt((x.get("judge") or {}).get("completeness_mean"), 2)),
                ("Judge: citation support", lambda x: fmt((x.get("judge") or {}).get("citation_support_rate"), 2)),
                ("Judge: faithfulness", lambda x: fmt((x.get("judge") or {}).get("faithfulness_rate"), 2)),
                ("End-to-end median ms", lambda x: fmt(x.get("end_to_end_ms_median"), 0)),
                ("End-to-end p95 ms", lambda x: fmt(x.get("end_to_end_ms_p95"), 0))]
        for label, f in rows:
            if "bm25" in s and "hybrid" in s:
                lines.append(f"| {label} | {f(s['bm25'])} | {f(s['hybrid'])} |")
        lines += ["", *comp_table(res.get("comparisons") or []), "",
                  "Automated judge results are not ground truth; the blinded review packet is for human grading.",
                  f"Human review: {(run.get('human_review') or {}).get('status')}"]
    w = wins(suite, run)
    lines += ["", "## Where ChronoLegal wins (clear, measured)", ""]
    lines += [f"- {c['metric']}: {c['mean_difference']:+.3f} (95% interval {c['ci_low']:+.3f} to {c['ci_high']:+.3f}, n={c['n']})" for c in w] \
        or ["- No metric in this run shows a clear win (every interval includes zero or favours the baseline)."]
    lines += ["", "## Limitations", "",
              "- Relevance labels were assigned by an AI assistant and have not been reviewed by a person.",
              "- Small samples: intervals are wide; differences of a few questions are within noise.",
              "- This is a research evaluation, not legal advice, and says nothing about other products."]
    return "\n".join(lines) + "\n"
