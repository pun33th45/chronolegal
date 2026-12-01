"""Controlled latency experiments, one variable at a time, on the v2 labelled
set, both production scopes. Quality (Recall@5/10, MRR@10, nDCG@10) and
retrieval latency (median/p95 over questions x trials, after warm-up) through
the production HybridSystem stages, with exactly one change per variant:

  baseline         production code as it is
  sorted           reranker pairs sorted by passage length before batching
                   (scores must be unchanged; checked against baseline)
  sorted_bs32      sorted + batch size 32
  sorted_bs8       sorted + batch size 8
  cap<K>           production reranker; scoped rerank limited to the top K fused candidates
                   (the dense+BM25 pool itself is unchanged)

Usage: python experiments.py <out.json> <variant,...> [trials]
"""
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import numpy as np  # noqa: E402
import torch  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services import benchmark_runs as runs  # noqa: E402
from app.services.ai.embedding_service import EmbeddingService  # noqa: E402
from app.services.ai.rag_pipeline import RAGPipeline  # noqa: E402
from app.services.ai.reranker import Reranker  # noqa: E402
from benchmarks.retrieval.dataset import load_dataset  # noqa: E402
from benchmarks.retrieval.metrics import recall_at_k, reciprocal_rank_at_k  # noqa: E402
from benchmarks.retrieval.runner import latency_samples, run_benchmark  # noqa: E402
from benchmarks.retrieval.systems import HybridSystem, make_rewriter, warm_up  # noqa: E402
from benchmarks.suites.robustness import scoped_dataset  # noqa: E402
from benchmarks.suites.stats import ndcg_at_k, percentile  # noqa: E402

ORIG_PREDICT_RERANK = Reranker.rerank


def make_rerank(sort: bool, batch: int):
    async def rerank(self, query, documents, top_k=None):
        if not documents:
            return []
        pairs = [[query, d] for d in documents]
        order = sorted(range(len(pairs)), key=lambda i: len(pairs[i][1])) if sort else list(range(len(pairs)))

        def _predict():
            s = self.model.predict([pairs[i] for i in order], batch_size=batch, show_progress_bar=False, activation_fn=torch.sigmoid)
            out = np.empty(len(pairs), dtype=float)
            out[order] = np.asarray(s, dtype=float)
            return out
        scores = await asyncio.get_event_loop().run_in_executor(None, _predict)
        indexed = sorted(enumerate(scores.tolist()), key=lambda x: x[1], reverse=True)
        return indexed[:top_k] if top_k else indexed
    return rerank


def apply(variant: str, rag):
    """Now uses the production setting: TOP_K_RERANK_SCOPED (0 = no cap)."""
    Reranker.rerank = ORIG_PREDICT_RERANK
    settings.TOP_K_RERANK_SCOPED = 0
    if variant == "baseline":
        return
    sort = True
    batch = 16
    if variant == "sorted_bs32":
        batch = 32
    if variant == "sorted_bs8":
        batch = 8
    if variant.startswith("cap"):
        settings.TOP_K_RERANK_SCOPED = int(variant[3:])  # one variable: production cap, reranker unchanged
        return
    Reranker.rerank = make_rerank(sort, batch)


def install_cap(rag):
    """Scoped-only cap on how many fused candidates are reranked."""
    orig = RAGPipeline._rerank

    async def _rerank(self, query, rewritten, documents, top_k):
        cap = getattr(self, "_rerank_cap", None)
        if cap and getattr(self, "_scoped", False):
            documents = documents[:cap]
        return await orig(self, query, rewritten, documents, top_k)
    rag._rerank = _rerank.__get__(rag)

    orig_retrieve = HybridSystem.retrieve

    async def retrieve(self, question, depth):
        self.rag._scoped = bool(question.case_id)
        return await orig_retrieve(self, question, depth)
    HybridSystem.retrieve = retrieve


def metrics(results):
    rows = {}
    for r in results:
        rows[r.question_id] = {"r5": recall_at_k(r.ranked_ids, r.relevant_ids, 5), "r10": recall_at_k(r.ranked_ids, r.relevant_ids, 10),
                               "rr": reciprocal_rank_at_k(r.ranked_ids, r.relevant_ids, 10), "ndcg": ndcg_at_k(r.ranked_ids, r.relevant_ids, 10),
                               "ranked": r.ranked_ids, "scores": r.details.get("rerank_scores")}
    lat = [s for r in results for s in latency_samples(r)]
    agg = {k: round(statistics.fmean(v[k] for v in rows.values()), 4) for k in ("r5", "r10", "rr", "ndcg")}
    agg.update(median_ms=round(statistics.median(lat), 1), p95_ms=round(percentile(lat, 0.95), 1), n=len(lat))
    return agg, rows


async def main():
    out = Path(sys.argv[1])
    variants = sys.argv[2].split(",")
    trials = int(sys.argv[3]) if len(sys.argv) > 3 else 2
    corpus, collection = runs.load_corpus_cached(force=True)
    import os
    ds = load_dataset(runs._dataset_path(os.environ.get("DATASET", "retrieval_2026-10-12_v2")))
    levels = {"full": ds, "judgment": scoped_dataset(ds)}
    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = collection
    rag._embedder.query_cache = False
    rewrite, _ = make_rewriter("off")
    system = HybridSystem(rag, corpus, rewrite)
    await warm_up(rag, [system], ds)
    results = json.loads(out.read_text()) if out.exists() else {}
    for variant in variants:
        apply(variant, rag)
        results[variant] = {}
        for level, d in levels.items():
            if level == "full" and os.environ.get("SCOPED_ONLY"):
                continue  # the cap only applies to case-scoped retrieval
            t0 = time.perf_counter()
            res = await run_benchmark(d, [system], trials=trials)
            agg, rows = metrics(res)
            agg["wall_s"] = round(time.perf_counter() - t0, 1)
            agg["pool"] = round(statistics.fmean(r.details.get("candidates", 0) for r in res), 1)
            results[variant][level] = {"agg": agg, "rows": rows}
            print(variant, level, agg, flush=True)
        out.write_text(json.dumps(results))


asyncio.run(main())
