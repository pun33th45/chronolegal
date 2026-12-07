"""Retrieval ablation: four configurations built from the production
retrieval components (app.services.ai.rag_pipeline.RAGPipeline), each
skipping stages on purpose rather than approximating them.

  A  bm25           BM25 only — benchmarks.retrieval.systems.BM25System (the
                    main comparison's baseline: BM25Okapi over every passage
                    in scope, tokenised as RAGPipeline._bm25_rank).
  B  dense          LegalBERT dense retrieval only — the dense half of
                    RAGPipeline._retrieve_candidates (embedder.similarity_search
                    for the question and the rewrite, merged by
                    SearchService._merge_candidates), in vector-distance order.
                    No BM25 candidates, no fusion, no rerank.
  C  hybrid_fusion  Hybrid candidates + fusion, no rerank —
                    RAGPipeline._retrieve_candidates (dense + BM25 candidates)
                    then RAGPipeline._fuse_results (BM25 + RRF), in fused order.
  D  hybrid         Full ChronoLegal — benchmarks.retrieval.systems.HybridSystem
                    (the stages of RAGPipeline.run up to and including the
                    cross-encoder rerank).

Intentional differences, recorded in each run's configuration:
  * B asks the vector store for max(depth, production pool) passages per
    query, so @10 metrics are defined even when the production dense pool
    (TOP_K_RETRIEVAL) is smaller than 10. Production never shows a dense-only
    ranking, so there is no production depth to copy.
  * C and D use exactly the production candidate pool. When that pool holds
    fewer than 10 passages, their @10 metrics are computed over what exists.
"""

import asyncio
import time

from benchmarks.retrieval.systems import (BM25System, Corpus, HybridSystem, Retrieval, Rewriter,
                                          passage_id)

CONFIGS = {
    "bm25": {"label": "A · BM25 only", "stages": ["bm25"]},
    "dense": {"label": "B · Dense (LegalBERT) only", "stages": ["rewrite", "dense"]},
    "hybrid_fusion": {"label": "C · Hybrid + fusion, no rerank", "stages": ["rewrite", "dense", "bm25 candidates", "rrf fusion"]},
    "hybrid": {"label": "D · Full ChronoLegal (hybrid + rerank)",
               "stages": ["rewrite", "dense", "bm25 candidates", "rrf fusion", "cross-encoder rerank"]},
}
ORDER = tuple(CONFIGS)


def _filters(question) -> dict | None:
    return {"case_id": question.case_id} if question.case_id else None


class DenseOnlySystem:
    """B: production dense retrieval, nothing else."""

    name = "dense"

    def __init__(self, rag, corpus: Corpus, rewrite: Rewriter) -> None:
        self.rag, self.corpus, self.rewrite = rag, corpus, rewrite

    async def retrieve(self, question, depth: int) -> Retrieval:
        from app.services.ai.search_service import SearchService

        rag = self.rag
        filters = _filters(question)
        t0 = time.perf_counter()
        rewritten = await self.rewrite(question, self.corpus.case_name(question.case_id))
        t1 = time.perf_counter()
        where = rag._build_chroma_filters(filters)
        n_results = max(depth, rag._retrieval_n_results(filters))
        queries = [question.question] if rewritten == question.question else [question.question, rewritten]
        raws = await asyncio.gather(*(rag.embedder.similarity_search(query=q, n_results=n_results, where=where)
                                      for q in queries))
        _, metas, _ = SearchService._merge_candidates(raws)
        t2 = time.perf_counter()
        ids = [passage_id(m) for m in metas]
        return Retrieval(ids[:depth], (t2 - t0) * 1000,
                         {"rewrite_ms": round((t1 - t0) * 1000, 2), "dense_ms": round((t2 - t1) * 1000, 2),
                          "rewritten_query": rewritten, "candidates": len(ids), "candidate_ids": ids,
                          "n_results_per_query": n_results})


class HybridFusionSystem:
    """C: production candidates (dense + BM25) and RRF fusion; no rerank."""

    name = "hybrid_fusion"

    def __init__(self, rag, corpus: Corpus, rewrite: Rewriter) -> None:
        self.rag, self.corpus, self.rewrite = rag, corpus, rewrite

    async def retrieve(self, question, depth: int) -> Retrieval:
        rag = self.rag
        t0 = time.perf_counter()
        rewritten = await self.rewrite(question, self.corpus.case_name(question.case_id))
        t1 = time.perf_counter()
        documents, metadatas = await rag._retrieve_candidates(question.question, rewritten, _filters(question))
        t2 = time.perf_counter()
        fused_order = rag._fuse_results(rewritten, documents, list(range(len(documents)))) if documents else []
        t3 = time.perf_counter()
        fused_ids = [passage_id(metadatas[i] if i < len(metadatas) else {}) for i in fused_order]
        return Retrieval(fused_ids[:depth], (t3 - t0) * 1000,
                         {"rewrite_ms": round((t1 - t0) * 1000, 2), "candidates_ms": round((t2 - t1) * 1000, 2),
                          "fusion_ms": round((t3 - t2) * 1000, 2), "rewritten_query": rewritten,
                          "candidates": len(documents), "candidate_ids": fused_ids})


def build_ablation_systems(rag, corpus: Corpus, rewrite: Rewriter, configs=ORDER) -> list:
    unknown = [c for c in configs if c not in CONFIGS]
    if unknown or not configs:
        raise ValueError(f"configurations must be a non-empty subset of {list(CONFIGS)}")
    built = {
        "bm25": lambda: BM25System(rag, corpus),
        "dense": lambda: DenseOnlySystem(rag, corpus, rewrite),
        "hybrid_fusion": lambda: HybridFusionSystem(rag, corpus, rewrite),
        "hybrid": lambda: HybridSystem(rag, corpus, rewrite),
    }
    return [built[c]() for c in configs]
