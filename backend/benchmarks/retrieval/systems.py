"""The corpus and the two retrieval configurations being compared.

Both reuse ChronoLegal's own components (app.services.ai.rag_pipeline); nothing
here changes their behaviour, prompts, thresholds or configuration.

* BM25-only  — RAGPipeline._bm25_rank (rank_bm25 BM25Okapi, lowercase
  whitespace tokens) over ALL passages in scope (the whole corpus, or one
  judgment when a question has a case_id), queried with the user's question.
  In production BM25 only re-orders dense candidates; this is the stand-alone
  lexical baseline.
* Hybrid     — the retrieval stages of RAGPipeline.run(), in the same order
  and with the same arguments: query rewrite -> dense retrieval for question
  and rewrite (_retrieve_candidates) -> BM25 + RRF fusion on the rewrite
  (_fuse_results) -> cross-encoder rerank against question and rewrite
  (_rerank). Only the rerank depth differs: production keeps TOP_K_RERANKED
  passages for the LLM; @10 metrics need the top 10, so the benchmark asks
  _rerank for `depth` results. tests/unit/test_retrieval_benchmark.py fails if
  run() and this sequence diverge.

The vector store is opened read-only: get_collection (never get_or_create)
behind ReadOnlyCollection, which raises on any write method.
"""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any


class ReadOnlyCollection:
    """Wraps a Chroma collection; only read methods pass through."""

    _READ = {"get", "query", "count", "peek", "name", "metadata", "id"}

    def __init__(self, collection: Any) -> None:
        object.__setattr__(self, "_c", collection)

    def __getattr__(self, name: str) -> Any:
        if name not in self._READ:
            raise PermissionError(f"benchmark corpus is read-only: {name}() is not allowed")
        return getattr(self._c, name)

    def __setattr__(self, name: str, value: Any) -> None:
        raise PermissionError("benchmark corpus is read-only")


@dataclass
class Corpus:
    ids: list[str]
    documents: list[str]
    metadatas: list[dict]
    collection_name: str = ""

    def scope(self, case_id: str | None) -> tuple[list[str], list[str]]:
        if not case_id:
            return self.ids, self.documents
        keep = [i for i, m in enumerate(self.metadatas) if m.get("case_id") == case_id]
        return [self.ids[i] for i in keep], [self.documents[i] for i in keep]

    def case_name(self, case_id: str | None) -> str | None:
        if not case_id:
            return None
        return next((m.get("case_name") for m in self.metadatas if m.get("case_id") == case_id), None)


def load_corpus(collection: Any, page: int = 2000) -> Corpus:
    """Every passage in the collection, in a stable order (case, chunk)."""
    ids, docs, metas = [], [], []
    offset = 0
    while True:
        got = collection.get(include=["documents", "metadatas"], limit=page, offset=offset)
        if not got["ids"]:
            break
        ids += got["ids"]; docs += got["documents"]; metas += [m or {} for m in got["metadatas"]]
        offset += len(got["ids"])
    order = sorted(range(len(ids)), key=lambda i: (metas[i].get("case_id", ""), int(metas[i].get("chunk_index", 0)), ids[i]))
    return Corpus([ids[i] for i in order], [docs[i] for i in order], [metas[i] for i in order],
                  getattr(collection, "name", ""))


def passage_id(meta: dict) -> str:
    """Same ID the pipeline uses for citations (and Chroma uses as the record ID)."""
    return f"{meta.get('case_id', '')}__chunk_{meta.get('chunk_index', 0)}"


@dataclass
class Retrieval:
    ranked_ids: list[str]
    latency_ms: float
    details: dict[str, Any] = field(default_factory=dict)


class BM25System:
    name = "bm25"

    def __init__(self, rag, corpus: Corpus) -> None:
        self.rag, self.corpus = rag, corpus

    async def retrieve(self, question, depth: int) -> Retrieval:
        ids, docs = self.corpus.scope(question.case_id)
        t0 = time.perf_counter()
        order = self.rag._bm25_rank(question.question, docs) if docs else []
        ms = (time.perf_counter() - t0) * 1000
        return Retrieval([ids[i] for i in order[:depth]], ms, {"candidates": len(docs), "candidate_ids": ids})


# (question, case name) -> rewritten query; the Question is passed so replays key by id.
Rewriter = Callable[[Any, str | None], Awaitable[str]]


class HybridSystem:
    name = "hybrid"

    def __init__(self, rag, corpus: Corpus, rewrite: Rewriter) -> None:
        self.rag, self.corpus, self.rewrite = rag, corpus, rewrite

    async def retrieve(self, question, depth: int) -> Retrieval:
        rag = self.rag
        filters = {"case_id": question.case_id} if question.case_id else None
        marks: dict[str, float] = {}
        t0 = time.perf_counter()

        def mark(stage: str, since: float) -> float:
            now = time.perf_counter()
            marks[f"{stage}_ms"] = round((now - since) * 1000, 2)
            return now

        rewritten = await self.rewrite(question, self.corpus.case_name(question.case_id))
        t = mark("rewrite", t0)
        documents, metadatas = await rag._retrieve_candidates(question.question, rewritten, filters)
        t = mark("dense", t)
        if not documents:
            return Retrieval([], (time.perf_counter() - t0) * 1000, {**marks, "rewritten_query": rewritten, "candidates": 0})
        dense_order = list(range(len(documents)))
        fused_order = rag._fuse_results(rewritten, documents, dense_order)
        fused_docs = [documents[i] for i in fused_order]
        fused_meta = [metadatas[i] if i < len(metadatas) else {} for i in fused_order]
        t = mark("fusion", t)
        reranked = await rag._rerank(question.question, rewritten, fused_docs, depth)
        mark("rerank", t)
        ranked = [passage_id(fused_meta[i]) for i, _ in reranked]
        return Retrieval(ranked, (time.perf_counter() - t0) * 1000,
                         {**marks, "rewritten_query": rewritten, "candidates": len(documents),
                          "candidate_ids": [passage_id(m) for m in fused_meta],
                          "rerank_scores": [round(float(s), 4) for _, s in reranked]})


# ─── Experiment B: ranking methods over an identical candidate pool ─────────
#
# Both rankers see exactly the same candidate passages for a question; the
# pool is built WITHOUT relevance labels:
#   "all"   — every passage in scope (the whole corpus for these questions)
#   "dense" — the production dense pool: RAGPipeline._retrieve_candidates
#             (LegalBERT top TOP_K_RETRIEVAL for the question, and for the
#             rewrite when it differs), in dense order.
# Latency here is ranking time only; building the pool is timed separately
# (details["pool_ms"]) and shared by both rankers.


class MatchedPool:
    def __init__(self, rag, corpus: Corpus, mode: str, rewrite: Rewriter) -> None:
        if mode not in ("all", "dense"):
            raise ValueError("pool mode must be 'all' or 'dense'")
        self.rag, self.corpus, self.mode, self.rewrite = rag, corpus, mode, rewrite
        self._cache: dict[str, dict] = {}

    async def get(self, question) -> dict:
        """{docs, ids, rewritten, pool_ms} in dense order; computed once per question."""
        if question.id in self._cache:
            return self._cache[question.id]
        t0 = time.perf_counter()
        rewritten = await self.rewrite(question, self.corpus.case_name(question.case_id))
        filters = {"case_id": question.case_id} if question.case_id else None
        if self.mode == "dense":
            docs, metas = await self.rag._retrieve_candidates(question.question, rewritten, filters)
            ids = [passage_id(m) for m in metas]
        else:
            scope_ids, _ = self.corpus.scope(question.case_id)
            where = self.rag._build_chroma_filters(filters)
            queries = [question.question] if rewritten == question.question else [question.question, rewritten]
            from app.services.ai.search_service import SearchService

            raws = [await self.rag.embedder.similarity_search(query=q, n_results=len(scope_ids), where=where) for q in queries]
            docs, metas, _ = SearchService._merge_candidates(raws)  # same merge as _retrieve_candidates
            ids = [passage_id(m) for m in metas]
        pool = {"docs": docs, "ids": ids, "rewritten": rewritten, "pool_ms": round((time.perf_counter() - t0) * 1000, 2)}
        self._cache[question.id] = pool
        return pool


class MatchedBM25:
    def __init__(self, rag, pool: MatchedPool) -> None:
        self.rag, self.pool, self.name = rag, pool, f"bm25@{pool.mode}"

    async def retrieve(self, question, depth: int) -> Retrieval:
        p = await self.pool.get(question)
        t0 = time.perf_counter()
        order = self.rag._bm25_rank(question.question, p["docs"]) if p["docs"] else []
        ms = (time.perf_counter() - t0) * 1000
        return Retrieval([p["ids"][i] for i in order[:depth]], ms,
                         {"candidates": len(p["ids"]), "candidate_ids": p["ids"], "pool_ms": p["pool_ms"]})


class MatchedHybrid:
    """Hybrid ranking (BM25 + dense via RRF, then cross-encoder rerank — the
    pipeline's own _fuse_results and _rerank) over the shared pool."""

    def __init__(self, rag, pool: MatchedPool) -> None:
        self.rag, self.pool, self.name = rag, pool, f"hybrid@{pool.mode}"

    async def retrieve(self, question, depth: int) -> Retrieval:
        p = await self.pool.get(question)
        docs, rewritten = p["docs"], p["rewritten"]
        if not docs:
            return Retrieval([], 0.0, {"candidates": 0, "candidate_ids": [], "pool_ms": p["pool_ms"]})
        t0 = time.perf_counter()
        fused_order = self.rag._fuse_results(rewritten, docs, list(range(len(docs))))
        fused_docs = [docs[i] for i in fused_order]
        fused_ids = [p["ids"][i] for i in fused_order]
        t1 = time.perf_counter()
        reranked = await self.rag._rerank(question.question, rewritten, fused_docs, depth)
        t2 = time.perf_counter()
        return Retrieval([fused_ids[i] for i, _ in reranked], (t2 - t0) * 1000,
                         {"candidates": len(docs), "candidate_ids": p["ids"], "pool_ms": p["pool_ms"],
                          "rewritten_query": rewritten, "fusion_ms": round((t1 - t0) * 1000, 2),
                          "rerank_ms": round((t2 - t1) * 1000, 2),
                          "rerank_scores": [round(float(s), 4) for _, s in reranked]})


# ─── Shared by the CLI and the API ──────────────────────────────────────────

EXPERIMENTS = {
    "end_to_end": "A: BM25 over all passages vs the full hybrid pipeline (its own candidate generation)",
    "matched_all": "B1: BM25 ranking vs hybrid ranking (RRF + rerank) over an identical pool = all passages; "
                   "latency = ranking only (pool built once, details.pool_ms)",
    "matched_dense": "B2: BM25 ranking vs hybrid ranking over an identical pool = the production dense pool "
                     "(_retrieve_candidates); latency = ranking only",
}
END_TO_END_SYSTEMS = ("bm25", "hybrid")


def make_rewriter(mode: str, rewrite_query=None, replay: dict | None = None) -> tuple[Rewriter, str]:
    """mode: "off" | "llm" | "replay". Returns (rewriter, description for run_config)."""
    if mode == "off":
        async def rewrite(question, case_name=None):
            return question.question
        return rewrite, "off"
    if mode == "replay":
        if replay is None:
            raise ValueError("replay needs the saved rewrites")

        async def rewrite(question, case_name=None):
            return replay[question.id]
        return rewrite, "replay"
    if mode == "llm":
        if rewrite_query is None:
            raise ValueError("llm rewriting needs rewrite_query")

        async def rewrite(question, case_name=None):
            # Same call RAGPipeline.run() makes (case_name only for case-scoped questions).
            return await rewrite_query(question.question, case_name=case_name)
        return rewrite, "llm"
    raise ValueError(f"unknown rewrite mode {mode!r}")


def build_systems(rag, corpus: Corpus, experiment: str, rewrite: Rewriter, systems: tuple[str, ...] = END_TO_END_SYSTEMS) -> list:
    if experiment == "end_to_end":
        if not systems or any(s not in END_TO_END_SYSTEMS for s in systems):
            raise ValueError(f"systems must be a non-empty subset of {END_TO_END_SYSTEMS}")
        built = {"bm25": BM25System(rag, corpus), "hybrid": HybridSystem(rag, corpus, rewrite)}
        return [built[s] for s in systems]
    if experiment in ("matched_all", "matched_dense"):
        pool = MatchedPool(rag, corpus, "all" if experiment == "matched_all" else "dense", rewrite)
        return [MatchedBM25(rag, pool), MatchedHybrid(rag, pool)]
    raise ValueError(f"unknown experiment {experiment!r}")
