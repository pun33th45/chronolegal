"""Runs each system on every question and writes the results.

Outputs (in the chosen directory):
  aggregate_metrics.csv  one row per system: Recall@5, Recall@10, MRR@10,
                         latency mean / median / p95 / max
  per_question.csv       one row per (question, system): metrics, first
                         relevant rank, latency, ranked passage IDs, details
  run_config.json        dataset hash, corpus fingerprint, settings, models,
                         library versions, git commit, cutoffs
  rewrites.json          the query rewrite used per question (replayable)
  latency_breakdown.json per system and pipeline stage: median / mean / p95 ms
                         over every timed query (questions x trials)
"""

import csv
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

from benchmarks.retrieval.metrics import first_relevant_rank, mean, ndcg_at_k, recall_at_k, reciprocal_rank_at_k

CUTOFFS = (5, 10)
MRR_CUTOFF = 10


@dataclass
class QuestionResult:
    question_id: str
    system: str
    question: str
    case_id: str | None
    relevant_ids: list[str]
    ranked_ids: list[str]
    latency_ms: float
    metrics: dict[str, float]
    first_relevant_rank: int | None
    details: dict[str, Any] = field(default_factory=dict)


async def run_benchmark(dataset, systems, cutoffs=CUTOFFS, mrr_cutoff=MRR_CUTOFF, on_progress=None,
                        on_result=None, trials: int = 1) -> list[QuestionResult]:
    """Questions run in dataset order. Each question is retrieved `trials`
    times by every system, alternating which system goes first, and the
    systems take turns within a trial so neither runs on a consistently
    warmer or cooler machine. Rankings come from the first trial (metrics
    are deterministic; details.ranking_varied_across_trials flags any
    difference); every trial's latency is kept (latency_ms = this question's
    median, details.latency_samples_ms = all of them, details.stage_samples
    = the per-stage timings of each trial). on_result(result) then
    on_progress(done, total) are called after each (question, system) pair,
    once all its trials are done."""
    if trials < 1:
        raise ValueError("trials must be at least 1")
    depth = max(max(cutoffs), mrr_cutoff)
    results = []
    total, done = len(dataset.questions) * len(systems), 0
    for q in dataset.questions:
        runs: dict[str, list] = {s.name: [] for s in systems}
        for t in range(trials):
            for system in (systems if t % 2 == 0 else list(reversed(systems))):
                runs[system.name].append(await system.retrieve(q, depth))
        for system in systems:
            r = runs[system.name][0]
            samples = [x.latency_ms for x in runs[system.name]]
            ranked = r.ranked_ids[:depth]
            m = {f"recall@{k}": recall_at_k(ranked, q.relevant_passage_ids, k) for k in cutoffs}
            m[f"rr@{mrr_cutoff}"] = reciprocal_rank_at_k(ranked, q.relevant_passage_ids, mrr_cutoff)
            m[f"ndcg@{mrr_cutoff}"] = ndcg_at_k(ranked, q.relevant_passage_ids, mrr_cutoff)
            details = dict(r.details)
            # Candidate recall: share of the labelled passages that were in the
            # system's candidate set at all (the ceiling for its ranking). Labels
            # are used only here, to evaluate — never to build candidates.
            cand = details.pop("candidate_ids", None)
            if cand is not None:
                m["candidate_recall"] = recall_at_k(cand, q.relevant_passage_ids, max(len(cand), 1)) if cand else 0.0
            if trials > 1:
                details["latency_samples_ms"] = [round(s, 2) for s in samples]
                details["stage_samples"] = [_stage_timings(x.details) for x in runs[system.name]]
                details["ranking_varied_across_trials"] = any(
                    x.ranked_ids[:depth] != ranked for x in runs[system.name][1:])
            results.append(QuestionResult(
                q.id, system.name, q.question, q.case_id, list(q.relevant_passage_ids), ranked,
                round(statistics.median(samples), 2), m, first_relevant_rank(ranked, q.relevant_passage_ids, depth), details,
            ))
            done += 1
            if on_result:
                on_result(results[-1])
            if on_progress:
                on_progress(done, total)
    return results


def _pct(values: list[float], p: float) -> float:
    """Nearest-rank percentile: the smallest value with at least p of the
    values at or below it (rank ceil(p * n)). The previous form,
    round(p * (n - 1)), agreed with this for n = 30 but not for every n
    (e.g. n = 13 picked the 12th of 13 values for p95)."""
    if not values:
        raise ValueError("no values")
    v = sorted(values)
    return v[min(len(v), max(1, math.ceil(p * len(v)))) - 1]


def _stage_timings(details: dict) -> dict[str, float]:
    return {k: v for k, v in details.items() if k.endswith("_ms") and isinstance(v, (int, float))}


def latency_samples(r: QuestionResult) -> list[float]:
    """Every timed retrieval of this question (one per trial)."""
    return list(r.details.get("latency_samples_ms") or [r.latency_ms])


def latency_breakdown(results: list[QuestionResult]) -> dict:
    """Per system: median / mean / p95 of each pipeline stage over every timed
    query (questions x trials), plus the total, from the stages each system
    reports (BM25: score; hybrid: candidates = embed + vector_search with
    lexical alongside, fusion, rerank)."""
    out: dict[str, dict] = {}
    for system in dict.fromkeys(r.system for r in results):
        rs = [r for r in results if r.system == system]
        stages: dict[str, list[float]] = {}
        for r in rs:
            for sample in r.details.get("stage_samples") or [_stage_timings(r.details)]:
                for k, v in sample.items():
                    stages.setdefault(k[:-3], []).append(float(v))
        totals = [s for r in rs for s in latency_samples(r)]
        row = {k: {"median": round(statistics.median(v), 2), "mean": round(statistics.fmean(v), 2),
                   "p95": round(_pct(v, 0.95), 2), "n": len(v)} for k, v in stages.items()}
        row["total"] = {"median": round(statistics.median(totals), 2), "mean": round(statistics.fmean(totals), 2),
                        "p95": round(_pct(totals, 0.95), 2), "n": len(totals)}
        pairs = [r.details["rerank_pairs"] for r in rs if isinstance(r.details.get("rerank_pairs"), int)]
        if pairs:
            row["rerank_pairs_mean"] = round(statistics.fmean(pairs), 1)
        out[system] = row
    return out


def aggregate(results: list[QuestionResult], cutoffs=CUTOFFS, mrr_cutoff=MRR_CUTOFF) -> list[dict]:
    """Quality metrics per question (first trial); latency statistics over
    every timed query, so with N trials they cover questions x N samples."""
    rows = []
    for system in dict.fromkeys(r.system for r in results):
        rs = [r for r in results if r.system == system]
        lat = [s for r in rs for s in latency_samples(r)]
        row = {"system": system, "questions": len(rs)}
        for k in cutoffs:
            row[f"recall@{k}"] = round(mean([r.metrics[f"recall@{k}"] for r in rs]), 4)
        row[f"mrr@{mrr_cutoff}"] = round(mean([r.metrics[f"rr@{mrr_cutoff}"] for r in rs]), 4)
        if all(f"ndcg@{mrr_cutoff}" in r.metrics for r in rs):
            row[f"ndcg@{mrr_cutoff}"] = round(mean([r.metrics[f"ndcg@{mrr_cutoff}"] for r in rs]), 4)
        row["questions_with_hit@10"] = sum(1 for r in rs if r.first_relevant_rank is not None and r.first_relevant_rank <= 10)
        if all("candidate_recall" in r.metrics for r in rs):
            row["candidate_recall"] = round(mean([r.metrics["candidate_recall"] for r in rs]), 4)
            row["candidates_mean"] = round(statistics.fmean([r.details.get("candidates", 0) for r in rs]), 1)
        row["latency_ms_mean"] = round(statistics.fmean(lat), 2)
        row["latency_ms_median"] = round(statistics.median(lat), 2)
        row["latency_ms_p95"] = round(_pct(lat, 0.95), 2)
        row["latency_ms_max"] = round(max(lat), 2)
        rows.append(row)
    return rows


def write_outputs(out_dir: str | Path, results: list[QuestionResult], aggregates: list[dict], config: dict) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "aggregate_metrics.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(aggregates[0].keys()))
        w.writeheader(); w.writerows(aggregates)
    # Union over systems, in first-seen order (not every system reports every
    # metric, e.g. candidate_recall); a missing value is written as "".
    metric_keys = list(dict.fromkeys(k for r in results for k in r.metrics))
    with open(out / "per_question.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "system", "question", "case_id", *metric_keys, "first_relevant_rank",
                    "latency_ms", "relevant_ids", "ranked_ids", "rewritten_query", "candidates", "details_json"])
        for r in results:
            w.writerow([r.question_id, r.system, r.question, r.case_id or "",
                        *[round(r.metrics[k], 4) if k in r.metrics else "" for k in metric_keys],
                        r.first_relevant_rank or "", r.latency_ms, "|".join(r.relevant_ids), "|".join(r.ranked_ids),
                        r.details.get("rewritten_query", ""), r.details.get("candidates", ""),
                        json.dumps({k: v for k, v in r.details.items() if k not in ("rewritten_query", "candidates")})])
    rewrites = {r.question_id: r.details["rewritten_query"] for r in results if "rewritten_query" in r.details}
    (out / "rewrites.json").write_text(json.dumps(rewrites, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "run_config.json").write_text(json.dumps(config, indent=1, default=str), encoding="utf-8")
    (out / "latency_breakdown.json").write_text(json.dumps(latency_breakdown(results), indent=1), encoding="utf-8")
    return out


# ─── Reproducibility record ─────────────────────────────────────────────────

LIBRARIES = ("chromadb", "rank-bm25", "sentence-transformers", "transformers", "torch", "langchain-core", "numpy")
SETTINGS = ("HYBRID_SEARCH", "HYBRID_RRF_K", "HYBRID_BM25_CANDIDATES", "TOP_K_RETRIEVAL", "TOP_K_RETRIEVAL_SCOPED", "TOP_K_RERANK_SCOPED", "TOP_K_RERANKED",
            "SIMILARITY_THRESHOLD", "EMBEDDING_PROVIDER", "EMBEDDING_MODEL", "EMBEDDING_BATCH_SIZE",
            "RERANKER_MODEL", "RERANKER_INT8", "LLM_PROVIDER", "GROQ_MODEL", "CHROMA_MODE", "CHROMA_COLLECTION_NAME")


def corpus_fingerprint(corpus) -> dict:
    h = hashlib.sha256()
    for pid, doc in zip(corpus.ids, corpus.documents):
        h.update(pid.encode()); h.update(b"\0"); h.update(doc.encode()); h.update(b"\0")
    cases: dict[str, int] = {}
    for m in corpus.metadatas:
        cases[m.get("case_id", "")] = cases.get(m.get("case_id", ""), 0) + 1
    return {"collection": corpus.collection_name, "passages": len(corpus.ids), "judgments": cases, "sha256": h.hexdigest()}


def _git() -> dict:
    def run(*args):
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            return ""
    status = [line for line in run("status", "--porcelain").splitlines() if line.strip()]
    return {
        "commit": run("rev-parse", "HEAD"),
        "dirty": bool(status),
        "modified_tracked_files": sum(1 for line in status if not line.startswith("??")),
        "untracked_files": sum(1 for line in status if line.startswith("??")),
    }


# Source files whose code decides the retrieval results.
CODE_FILES = (
    "app/services/ai/rag_pipeline.py", "app/services/ai/lexical_index.py", "app/services/ai/reranker.py",
    "app/services/ai/embedding_service.py", "app/services/ai/search_service.py",
    "benchmarks/retrieval/systems.py", "benchmarks/retrieval/runner.py", "benchmarks/retrieval/metrics.py",
)
_BACKEND = Path(__file__).resolve().parents[2]


def _process_started() -> float | None:
    try:
        import psutil

        return psutil.Process().create_time()
    except Exception:
        return None


def code_record(started: float | None = None) -> dict:
    """Hashes of the retrieval source files on disk, and which of them changed
    after this process started. A long-running server keeps the code it
    imported at startup, so if any file changed since, the hashes describe the
    disk, not the code that produced the results — the run is flagged."""
    started = _process_started() if started is None else started
    files, changed = {}, []
    for rel in CODE_FILES:
        path = _BACKEND / rel
        try:
            data, mtime = path.read_bytes(), path.stat().st_mtime
        except OSError:
            files[rel] = None
            continue
        files[rel] = {"sha256": hashlib.sha256(data).hexdigest()[:16],
                      "modified": datetime.fromtimestamp(mtime, timezone.utc).isoformat()}
        if started is not None and mtime > started:
            changed.append(rel)
    return {
        "process_started": datetime.fromtimestamp(started, timezone.utc).isoformat() if started else None,
        "files": files,
        "modified_after_process_start": changed if started is not None else None,
        "code_matches_disk": (not changed) if started is not None else None,
    }


def build_config(settings, dataset, corpus, *, rewrite_mode: str, depth: int, cutoffs=CUTOFFS, mrr_cutoff=MRR_CUTOFF,
                 warmup_ms: dict | None = None, measurement: dict | None = None) -> dict:
    versions = {}
    for lib in LIBRARIES:
        try:
            versions[lib] = importlib_metadata.version(lib)
        except importlib_metadata.PackageNotFoundError:
            versions[lib] = None
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {"name": dataset.name, "version": dataset.version, "path": str(Path(dataset.path).resolve()) if dataset.path else dataset.path,
                    "sha256": dataset.sha256, "questions": len(dataset.questions)},
        "corpus": corpus_fingerprint(corpus),
        "cutoffs": {"recall": list(cutoffs), "mrr": mrr_cutoff},
        "systems": {
            "bm25": {"component": "rank_bm25.BM25Okapi over lowercase whitespace tokens (as RAGPipeline._bm25_rank)",
                     "index": "built once per scope before timing (bm25_index_build in warmup_ms); latency = scoring + sort",
                     "scope": "all passages (or the question's case_id)", "query": "original question"},
            "hybrid": {"component": "RAGPipeline: rewrite_query -> _retrieve_candidates -> _fuse_results -> _rerank",
                       "query_rewrite": rewrite_mode,
                       "rerank_depth": depth,
                       "note": f"production passes TOP_K_RERANKED={getattr(settings, 'TOP_K_RERANKED', None)} to the LLM; "
                               f"the benchmark ranks the top {depth} with the same stages for @{max(cutoffs)} metrics",
                       "reranker_activation": "sigmoid (Reranker.rerank)",
                       "candidate_pool": f"TOP_K_RETRIEVAL={getattr(settings, 'TOP_K_RETRIEVAL', None)} dense + "
                                         f"HYBRID_BM25_CANDIDATES={getattr(settings, 'HYBRID_BM25_CANDIDATES', None)} BM25 "
                                         f"per query, de-duplicated; all of it is reranked"},
        },
        "settings": {k: getattr(settings, k, None) for k in SETTINGS},
        "libraries": versions,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "git": _git(),
        "code": code_record(),
        "warmup_ms": warmup_ms or {},
        "measurement": measurement or {},
        "read_only": "Chroma opened with get_collection behind ReadOnlyCollection; no database access",
    }
