"""
Full RAG pipeline:
Query → Rewrite → Embed → [BM25] → RRF Fuse → Rerank
      → [Temporal: intent → event graph → reasoning + event passages]
      → Build Context → LLM → Answer + Citations
      → [Claim-level verification → corrected answer]

The bracketed stages are the research extensions (app/services/temporal,
app/services/verification); each can be switched off through
PipelineFeatures, which the ablation benchmark uses.
"""

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator

from loguru import logger

from app.core.config import settings
from app.core.redis import cache
from app.schemas.chat import Citation, RelatedCase, StreamChunk
from app.services.ai.embedding_service import EmbeddingService
from app.services.ai.llm_provider import generate_text, stream_text
from app.services.ai.prompt_templates import (
    CASE_COMPARE_SYSTEM,
    CASE_COMPARE_USER,
    COMPARE_GENERAL_QUESTION,
    COMPARE_NO_TEXT,
    COMPARE_RETRY_REMINDER,
    COMPARE_TRY_SPECIFIC,
    LEGAL_QA_SYSTEM,
    LEGAL_QA_USER,
)
from app.services.ai.query_rewriter import anchored_query, history_context, rewrite_query
from app.services.ai.question_frames import attribution_topic
from app.services.ai.reranker import Reranker
from app.services.ai.search_service import SearchService
from app.services.ai import monetary
from app.services.legal.access import Scope, filter_candidates
from app.services.legal.provenance import document_block, source_type

_RAG_CACHE_TTL = 3_600  # 1 hour — identical (query, filters) reuses the answer


@dataclass
class RAGResult:
    answer: str
    citations: list[Citation]
    related_cases: list[RelatedCase] = field(default_factory=list)
    rewritten_query: str | None = None
    context_used: bool = True
    sufficient_context: bool = True
    latency_ms: int = 0
    token_count: int | None = None
    # Research extensions (None when disabled or not applicable)
    temporal: dict | None = None
    verification: dict | None = None


@dataclass(frozen=True)
class PipelineFeatures:
    """Which research extensions run. ``temporal_graph`` adds the passages of
    the events a temporal question is about to the LLM context;
    ``temporal_reasoning`` also adds the graph's computed answer (order,
    dates, gaps); ``verification`` checks every claim of the answer."""

    temporal_graph: bool = True
    temporal_reasoning: bool = True
    verification: bool = True

    @classmethod
    def from_settings(cls) -> "PipelineFeatures":
        return cls(
            temporal_graph=settings.TEMPORAL_REASONING_ENABLED,
            temporal_reasoning=settings.TEMPORAL_REASONING_ENABLED,
            verification=settings.CLAIM_VERIFICATION_ENABLED,
        )

    def key(self) -> str:
        return f"g{int(self.temporal_graph)}r{int(self.temporal_reasoning)}v{int(self.verification)}"


_TEMPORAL_ANSWERED = {"answered", "answered_with_conflicts", "answered_empty", "undetermined", "insufficient_dates"}


class RAGPipeline:
    def __init__(self, features: PipelineFeatures | None = None, scope: Scope | None = None) -> None:
        """`scope`: the judgments this request may draw on (one user's
        readable case ids, services/legal/access.py). Every API request
        passes one; None (no restriction) is for offline tools only, such
        as benchmarks and evaluation scripts run by operators."""
        self.scope = scope
        self._embedder: EmbeddingService | None = None
        self._reranker: Reranker | None = None
        # Set to a dict by the retrieval benchmark to receive per-stage
        # timings (lexical_ms); None in production.
        self.stage_timings: dict[str, float] | None = None
        self._features = features

    @property
    def features(self) -> PipelineFeatures:
        return self._features or PipelineFeatures.from_settings()

    @property
    def embedder(self) -> EmbeddingService:
        if self._embedder is None:
            self._embedder = EmbeddingService()
        return self._embedder

    @property
    def reranker(self) -> Reranker:
        if self._reranker is None:
            self._reranker = Reranker()
        return self._reranker

    # ------------------------------------------------------------------
    # Hybrid retrieval helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _reciprocal_rank_fusion(
        ranked_lists: list[list[int]],
        k: int = 60,
    ) -> list[int]:
        """
        Fuse multiple ranked lists (of original document indices) using RRF.
        Returns indices sorted by descending fused score.
        """
        scores: dict[int, float] = {}
        for ranked in ranked_lists:
            for rank, idx in enumerate(ranked):
                scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank + 1)
        return sorted(scores, key=lambda i: scores[i], reverse=True)

    def _bm25_rank(self, query: str, documents: list[str]) -> list[int]:
        """Return document indices sorted by BM25 score descending."""
        from rank_bm25 import BM25Okapi

        tokenized = [doc.lower().split() for doc in documents]
        bm25 = BM25Okapi(tokenized)
        scores = bm25.get_scores(query.lower().split())
        return sorted(range(len(documents)), key=lambda i: scores[i], reverse=True)

    def _fuse_results(
        self,
        query: str,
        documents: list[str],
        dense_order: list[int],
    ) -> list[int]:
        """
        If HYBRID_SEARCH is enabled, fuse dense + BM25 ranks via RRF.
        Otherwise return dense order unchanged.
        """
        if not settings.HYBRID_SEARCH or not documents:
            return dense_order
        bm25_order = self._bm25_rank(query, documents)
        return self._reciprocal_rank_fusion(
            [dense_order, bm25_order],
            k=settings.HYBRID_RRF_K,
        )

    async def _retrieve_candidates(
        self, query: str, rewritten: str, filters: dict[str, Any] | None
    ) -> tuple[list[str], list[dict]]:
        """Dense retrieval with BOTH the user's question and the LLM rewrite,
        merged and de-duplicated by chunk id. The rewrite can pad a question
        with invented statutes/case names that pull the query vector toward
        the largest judgments; the original wording keeps the relevant case
        in the pool. Both retrievals use the same filters, so case-scoped
        chat still only ever sees the requested case.

        With HYBRID_SEARCH, BM25's own top HYBRID_BM25_CANDIDATES passages
        (same queries, same filters) are appended after the dense ones, so
        RRF and the reranker can choose passages dense retrieval ranked too
        low to return — before this, BM25 only re-ordered the dense pool.

        The lexical lookup needs no query vector, so it runs while the query
        is embedded and searched; the merge order (dense first, then new
        lexical passages) is unchanged."""
        where = self._build_chroma_filters(filters)
        if self.scope is not None:
            if self.scope.empty:  # nothing this user may read
                return [], []
            where = self.scope.combine(where)
        n_results = self._retrieval_n_results(filters)
        queries = [query] if rewritten == query else [query, rewritten]
        # Monetary questions: also search with payment wording (monetary.py).
        # Its passages are appended AFTER the usual pool, which is unchanged
        # (a case-scoped query reranks only the head of the pool).
        # The same for an attribution question's topic (question_frames.py).
        extra = [x for x in (monetary.expansion_query(query), attribution_topic(query)) if x]
        lexical = None
        if settings.HYBRID_SEARCH and settings.HYBRID_BM25_CANDIDATES > 0:
            from app.services.ai.lexical_index import lexical_candidates

            async def timed_lexical():
                t0 = time.perf_counter()
                try:
                    # In query order, so the extra queries' passages come last.
                    return await lexical_candidates(
                        lambda: self.embedder.collection, queries + extra, settings.HYBRID_BM25_CANDIDATES, where
                    )
                finally:
                    if self.stage_timings is not None:
                        self.stage_timings["lexical_ms"] = round((time.perf_counter() - t0) * 1000, 2)

            lexical = asyncio.ensure_future(timed_lexical())
        try:
            raws = await asyncio.gather(
                *(
                    self.embedder.similarity_search(query=q, n_results=n_results, where=where)
                    for q in queries + extra
                )
            )
        except BaseException:
            if lexical is not None:
                lexical.cancel()
            raise
        documents, metadatas, _ = SearchService._merge_candidates(raws[: len(queries)])
        key = lambda m: (m.get("case_id"), m.get("chunk_index"))  # noqa: E731
        seen = {key(m) for m in metadatas}
        tail: list[tuple[str, dict]] = []
        if lexical is not None:
            tail += await lexical
        if extra:
            ex_docs, ex_meta, _ = SearchService._merge_candidates(raws[len(queries):])
            tail += list(zip(ex_docs, ex_meta))
        for doc, meta in tail:
            if key(meta) not in seen:
                seen.add(key(meta))
                documents.append(doc)
                metadatas.append(meta)
        # Defence in depth: the stores were already filtered by scope.
        documents, metadatas = filter_candidates(documents, metadatas, self.scope)
        return documents, metadatas

    async def _rerank(
        self, query: str, rewritten: str, documents: list[str], top_k: int
    ) -> list[tuple[int, float]]:
        """Score each passage against the user's question AND the rewrite and
        keep the better score. The original wording protects against a
        drifted rewrite; the rewrite still helps vague questions ("what
        principle was established?") that only make sense once the case or
        topic is filled in — reranking on the original alone refused those.

        An attribution question ("Which judgment laid down X, and in which
        year?") is also scored by its topic alone (question_frames.py): its
        frame appears in no passage and pulled the right passages under the
        relevance gate."""
        queries = list(dict.fromkeys(q for q in (query, rewritten, attribution_topic(query)) if q))
        if len(queries) == 1:
            return await self.reranker.rerank(query, documents, top_k=top_k)
        scored = await asyncio.gather(*(self.reranker.rerank(q, documents) for q in queries))
        best: dict[int, float] = {}
        for idx, score in [pair for ranking in scored for pair in ranking]:
            best[idx] = max(score, best.get(idx, score))
        return sorted(best.items(), key=lambda s: s[1], reverse=True)[:top_k]

    @staticmethod
    async def _search_queries(
        query: str, case_name: str | None, history: list[Any] | None
    ) -> tuple[str, str]:
        """(searched question, rewrite) for retrieval, fusion and reranking.

        With earlier turns, the rewrite also resolves a follow-up's
        references ("these requirements", "that case") from them, and a
        follow-up is searched as the previous question + the follow-up rather
        than its bare words (see query_rewriter.anchored_query). The answer
        prompt, temporal analysis and claim verification keep the user's own
        question. A single-turn call is made exactly as before: (query,
        rewrite_query(query, case_name))."""
        if history_context(history):
            rewritten = await rewrite_query(query, case_name=case_name, history=history)
            return anchored_query(query, rewritten, history), rewritten
        return query, await rewrite_query(query, case_name=case_name)

    @staticmethod
    def _cache_key(
        query: str, top_k: int, filters: dict | None, features: str = "", history: str = "", scope: str = ""
    ) -> str:
        body: dict[str, Any] = {"q": query, "k": top_k, "f": filters or {}}
        if features:
            body["x"] = features
        if history:  # only when present, so single-turn keys are unchanged
            body["h"] = history
        if scope:
            # Which judgments the answer could draw on (access.Scope): an
            # answer built from one user's private uploads is never served
            # to a user who cannot read them.
            body["s"] = scope
        payload = json.dumps(body, sort_keys=True)
        return f"rag:{hashlib.md5(payload.encode()).hexdigest()}"

    # ------------------------------------------------------------------
    # Research extensions: temporal reasoning and claim verification
    # ------------------------------------------------------------------

    async def _temporal_analysis(
        self, query: str, filters: dict[str, Any] | None, top_meta: list[dict]
    ) -> dict | None:
        """Temporal reasoning over the judgment's event graph, for questions
        with a temporal intent. The judgment is the scoped case, else the
        case of the best-ranked passage. Never raises: any failure means the
        answer is produced exactly as without the extension."""
        f = self.features
        if not (f.temporal_graph or f.temporal_reasoning):
            return None
        from app.services.temporal import store as temporal_store
        from app.services.temporal.reasoning import answer_temporal_question, classify_intent

        intent = classify_intent(query)
        if not intent.is_temporal:
            return None
        case_id = (filters or {}).get("case_id") or next((m.get("case_id") for m in top_meta if m.get("case_id")), None)
        if not case_id:
            return None
        t0 = time.perf_counter()
        try:
            graph = await temporal_store.get_or_build(case_id, self.embedder.collection)
            if graph is None:
                return None
            result = answer_temporal_question(query, graph, intent)
        except Exception as exc:  # noqa: BLE001 - extension must not break QA
            logger.warning(f"Temporal analysis failed for case_id={case_id}: {exc}")
            return None
        result["latency_ms"] = int((time.perf_counter() - t0) * 1000)
        result["graph_stats"] = graph.get("stats")
        return result

    async def _fetch_passages(self, chunk_ids: list[str]) -> dict[str, tuple[str, dict]]:
        if not chunk_ids:
            return {}
        try:
            got = await asyncio.get_running_loop().run_in_executor(
                None, lambda: self.embedder.collection.get(ids=chunk_ids, include=["documents", "metadatas"])
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Could not load temporal evidence passages: {exc}")
            return {}
        return {
            i: (d, m or {})
            for i, d, m in zip(got.get("ids") or [], got.get("documents") or [], got.get("metadatas") or [])
            if d
        }

    async def _add_temporal_evidence(
        self,
        temporal: dict | None,
        context_parts: list[str],
        citations: list[dict],
        passages: list[tuple[int, str, dict]],
    ) -> str:
        """Append the passages of the events the temporal answer rests on
        (as cited documents) and return the analysis block for the prompt
        ("" when reasoning is off or not applicable)."""
        if not temporal:
            return ""
        f = self.features
        have = {c["chunk_id"]: c["rank"] for c in citations}
        wanted = [c for c in temporal.get("evidence_chunk_ids", []) if c not in have]
        wanted = wanted[: settings.TEMPORAL_MAX_EVIDENCE_PASSAGES]
        if f.temporal_graph and wanted:
            fetched = await self._fetch_passages(wanted)
            for chunk_id in wanted:
                if chunk_id not in fetched:
                    continue
                doc, meta = fetched[chunk_id]
                n = len(citations) + 1
                context_parts.append(document_block(
                    n, meta.get("case_id"),
                    [f"Case: {meta.get('case_name', 'Unknown')}",
                     f"Court: {meta.get('court', 'N/A')} | Date: {meta.get('date', 'N/A')}",
                     "Selected as: source passage of an extracted event",
                     *monetary.amount_header(doc)],
                    doc,
                ))
                citations.append({
                    "rank": n, "case_id": meta.get("case_id", ""), "case_name": meta.get("case_name", "Unknown"),
                    "chunk_id": chunk_id, "source_type": source_type(meta.get("case_id")),
                    "page_number": meta.get("page_number"), "content": doc[:500], "similarity_score": 0.0,
                    "court": meta.get("court"), "date": meta.get("date"), "selected_for": "temporal evidence",
                })
                passages.append((n, doc, meta))
                have[chunk_id] = n
        if not f.temporal_reasoning:
            return ""
        from app.services.temporal.reasoning import explain

        temporal["citation_map"] = {k: v for k, v in have.items() if k in temporal.get("evidence_chunk_ids", [])}
        body = explain(temporal, ref=have)
        if not body:
            return ""
        return (
            "TEMPORAL ANALYSIS — computed by ChronoLegal from the events extracted from the judgment "
            "(dates and order come from the cited passages; do not recompute or guess dates; if the "
            "analysis says an order or duration cannot be determined, say so):\n" + body
        )

    async def _add_amount_evidence(
        self,
        query: str,
        fused_docs: list[str],
        fused_meta: list[dict],
        reranked: list[tuple[int, float]],
        context_parts: list[str],
        citations: list[dict],
        passages: list[tuple[int, str, dict]],
    ) -> bool:
        """For a monetary question, append up to MAX_AMOUNT_PASSAGES candidate
        passages that state an amount, from judgments already among the top
        passages, as extra cited documents (monetary.py). The top passages
        and the gate are unchanged. Returns True if anything was added."""
        expansion = monetary.expansion_query(query)
        if not expansion:
            return False
        chosen = {i for i, _ in reranked}
        cases = {fused_meta[i].get("case_id") for i in chosen if i < len(fused_meta)}
        have = {c["chunk_id"] for c in citations}
        cand = [
            i for i, doc in enumerate(fused_docs)
            if i not in chosen and i < len(fused_meta) and fused_meta[i].get("case_id") in cases
            and monetary.states_amount(doc)
            and f"{fused_meta[i].get('case_id', '')}__chunk_{fused_meta[i].get('chunk_index', 0)}" not in have
        ]
        if not cand:
            return False
        scored = await self.reranker.rerank(expansion, [fused_docs[i] for i in cand])
        # Phase 2b: a passage stating an order of its own judgment comes before
        # one that only recounts, mentions or discusses an amount (the sort is
        # stable, so the reranker's order holds within each group).
        scored = sorted(scored, key=lambda t: not monetary.states_own_order(fused_docs[cand[t[0]]]))
        added = 0
        for j, _score in scored[: monetary.MAX_AMOUNT_PASSAGES]:
            i = cand[j]
            doc, meta = fused_docs[i], fused_meta[i]
            n = len(citations) + 1
            context_parts.append(document_block(
                n, meta.get("case_id"),
                [f"Case: {meta.get('case_name', 'Unknown')}",
                 f"Court: {meta.get('court', 'N/A')} | Date: {meta.get('date', 'N/A')}",
                 "Selected as: a passage of this judgment that states an amount",
                 *monetary.amount_header(doc)],
                doc,
            ))
            citations.append({
                "rank": n, "case_id": meta.get("case_id", ""), "case_name": meta.get("case_name", "Unknown"),
                "chunk_id": f"{meta.get('case_id', '')}__chunk_{meta.get('chunk_index', 0)}",
                "source_type": source_type(meta.get("case_id")), "page_number": meta.get("page_number"),
                "content": doc[:500], "similarity_score": 0.0, "court": meta.get("court"),
                "date": meta.get("date"), "selected_for": monetary.SELECTED_FOR,
            })
            passages.append((n, doc, meta))
            added += 1
        return added > 0

    async def _verify(self, answer: str, passages: list[tuple[int, str, dict]], temporal: dict | None = None) -> dict | None:
        """Claim-level verification against the passages the answer was
        generated from. Durations the answer computes are re-derived from the
        passages' own dates (``temporal`` only locates the endpoint events);
        the system's computed analysis is never used as evidence itself."""
        if not self.features.verification or not answer.strip():
            return None
        from app.services.verification.verifier import EvidencePassage, verify_answer

        evidence = [
            EvidencePassage(
                doc_number=n, text=doc, case_id=meta.get("case_id", ""), case_name=meta.get("case_name", ""),
                chunk_id=f"{meta.get('case_id', '')}__chunk_{meta.get('chunk_index', 0)}",
                judgment_date=meta.get("date") or "",
            )
            for n, doc, meta in passages
        ]
        try:
            return await asyncio.get_running_loop().run_in_executor(
                None, lambda: verify_answer(answer, evidence, correct=settings.VERIFIER_CORRECT_ANSWER, temporal=temporal)
            )
        except Exception as exc:  # noqa: BLE001 - verification failure must not lose the answer
            logger.warning(f"Claim verification failed: {exc}")
            return None

    async def run(
        self,
        query: str,
        conversation_history: list[Any] | None = None,
        top_k: int | None = None,
        filters: dict[str, Any] | None = None,
        case_name: str | None = None,
    ) -> RAGResult:
        start = time.perf_counter()
        top_k = top_k or settings.TOP_K_RERANKED

        # Check answer cache. The conversation is part of the key: a follow-up
        # ("which judgment laid down these requirements?") means different
        # things in different conversations. Single-turn keys are unchanged.
        cache_key = self._cache_key(
            query, top_k, filters, self.features.key(), history=history_context(conversation_history),
            scope=self.scope.fingerprint if self.scope is not None else "",
        )
        cached = await cache.get(cache_key)
        if cached:
            logger.debug(f"RAG cache hit: {cache_key}")
            return RAGResult(
                answer=cached["answer"],
                citations=[Citation(**c) for c in cached["citations"]],
                rewritten_query=cached.get("rewritten_query"),
                context_used=cached.get("context_used", True),
                sufficient_context=cached.get("sufficient_context", True),
                latency_ms=cached.get("latency_ms", 0),
                temporal=cached.get("temporal"),
                verification=cached.get("verification"),
            )

        # Step 1: Rewrite query (a follow-up is made self-contained from the history)
        searched, rewritten = await self._search_queries(query, case_name, conversation_history)
        logger.debug(f"Query rewritten: '{query}' → '{rewritten}'")

        # Step 2: Retrieve from vector DB (original question + rewrite)
        documents, metadatas = await self._retrieve_candidates(searched, rewritten, filters)

        if not documents:
            return RAGResult(
                answer=(
                    "The uploaded legal corpus does not contain sufficient "
                    "evidence to answer this question."
                ),
                citations=[],
                rewritten_query=rewritten,
                context_used=False,
                sufficient_context=False,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )

        # Step 3: Hybrid fusion (BM25 + dense via RRF) then rerank
        dense_order = list(range(len(documents)))  # ChromaDB already sorted by distance
        fused_order = self._fuse_results(rewritten, documents, dense_order)
        fused_docs = [documents[i] for i in fused_order]
        fused_meta = [metadatas[i] if i < len(metadatas) else {} for i in fused_order]
        fused_docs, fused_meta = self._rerank_pool(fused_docs, fused_meta, filters)

        # Rerank against both the user's question and the rewrite.
        reranked = await self._rerank(searched, rewritten, fused_docs, top_k)

        # Step 4: Build context and citations (index into fused arrays)
        context_parts = []
        pre_citations = []
        passages: list[tuple[int, str, dict]] = []  # full text of every cited document, for verification
        for rank, (orig_idx, score) in enumerate(reranked):
            doc = fused_docs[orig_idx]
            meta = fused_meta[orig_idx] if orig_idx < len(fused_meta) else {}
            passages.append((rank + 1, doc, meta))

            context_parts.append(
                document_block(
                    rank + 1,
                    meta.get("case_id"),
                    [
                        f"Case: {meta.get('case_name', 'Unknown')}",
                        f"Court: {meta.get('court', 'N/A')} | Date: {meta.get('date', 'N/A')}",
                        # Who ordered each amount in the passage (legal/orders.py, Phase 2b).
                        *monetary.amount_header(doc),
                    ],
                    doc,
                )
            )
            pre_citations.append(
                {
                    "rank": rank + 1,
                    "case_id": meta.get("case_id", ""),
                    "case_name": meta.get("case_name", "Unknown"),
                    "chunk_id": f"{meta.get('case_id', '')}__chunk_{meta.get('chunk_index', 0)}",
                    "source_type": source_type(meta.get("case_id")),
                    "page_number": meta.get("page_number"),
                    "content": doc[:500],
                    "similarity_score": round(score, 4),
                    "court": meta.get("court"),
                    "date": meta.get("date"),
                }
            )

        # Step 4b: Temporal reasoning over the judgment's event graph (temporal
        # questions only): adds the events' source passages as documents and
        # a computed analysis block that cites them.
        temporal = await self._temporal_analysis(query, filters, [fused_meta[i] for i, _ in reranked])
        analysis = await self._add_temporal_evidence(temporal, context_parts, pre_citations, passages)

        context = "\n\n---\n\n".join(([analysis] if analysis else []) + context_parts)
        history_text = self._format_history(conversation_history or [])

        # Step 5: Check context quality. Event passages found by the temporal
        # graph are evidence in their own right for a temporal question.
        max_score = max(score for _, score in reranked) if reranked else 0
        if max_score < settings.SIMILARITY_THRESHOLD and not self._temporal_evidence_ok(temporal):
            return RAGResult(
                answer=(
                    "The uploaded legal corpus does not contain sufficient "
                    "evidence to answer this question."
                ),
                citations=[Citation(**c) for c in pre_citations],
                rewritten_query=rewritten,
                context_used=True,
                sufficient_context=False,
                latency_ms=int((time.perf_counter() - start) * 1000),
                temporal=temporal,
            )

        # Step 5b: amount-bearing passages for a monetary question (monetary.py).
        if await self._add_amount_evidence(
            searched, fused_docs, fused_meta, reranked, context_parts, pre_citations, passages
        ):
            context = "\n\n---\n\n".join(([analysis] if analysis else []) + context_parts)

        # Step 6: Generate answer
        user_prompt = LEGAL_QA_USER.format(
            context=context,
            history=history_text,
            question=query,
        )
        answer = await generate_text(user_prompt, system_prompt=LEGAL_QA_SYSTEM)
        answer = self._strip_invalid_citations(answer, len(pre_citations))

        # Step 7: Claim-level verification (and correction) of the answer.
        verification = await self._verify(answer, passages, temporal)
        if verification is not None:
            answer = verification["verified_answer"]

        citations = [Citation(**c) for c in pre_citations]
        latency_ms = int((time.perf_counter() - start) * 1000)

        result = RAGResult(
            answer=answer,
            citations=citations,
            rewritten_query=rewritten,
            context_used=True,
            sufficient_context=True,
            latency_ms=latency_ms,
            temporal=temporal,
            verification=verification,
        )

        # Cache the result for identical (query, top_k, filters, features, history)
        await cache.set(
            cache_key,
            {
                "answer": answer,
                "citations": [c.model_dump() for c in citations],
                "rewritten_query": rewritten,
                "context_used": True,
                "sufficient_context": True,
                "latency_ms": latency_ms,
                "temporal": temporal,
                "verification": verification,
            },
            ttl=_RAG_CACHE_TTL,
        )

        return result

    @staticmethod
    def _temporal_evidence_ok(temporal: dict | None) -> bool:
        return bool(
            temporal and temporal.get("status") in _TEMPORAL_ANSWERED and temporal.get("evidence_chunk_ids")
        )

    async def stream(
        self,
        query: str,
        conversation_history: list[Any] | None = None,
        top_k: int | None = None,
        filters: dict[str, Any] | None = None,
        case_name: str | None = None,
    ) -> AsyncGenerator[StreamChunk, None]:
        _INSUFFICIENT = (
            "The uploaded legal corpus does not contain sufficient "
            "evidence to answer this question."
        )
        top_k = top_k or settings.TOP_K_RERANKED

        # Each status is emitted at the moment that stage actually starts, so
        # the UI's research-progress steps mirror the real pipeline.
        yield StreamChunk(type="status", content="understanding")
        searched, rewritten = await self._search_queries(query, case_name, conversation_history)
        yield StreamChunk(type="status", content="retrieving")
        documents, metadatas = await self._retrieve_candidates(searched, rewritten, filters)

        if not documents:
            yield StreamChunk(type="text", content=_INSUFFICIENT)
            return

        # Hybrid fusion then rerank
        yield StreamChunk(type="status", content="reranking")
        dense_order = list(range(len(documents)))
        fused_order = self._fuse_results(rewritten, documents, dense_order)
        fused_docs = [documents[i] for i in fused_order]
        fused_meta = [metadatas[i] if i < len(metadatas) else {} for i in fused_order]
        fused_docs, fused_meta = self._rerank_pool(fused_docs, fused_meta, filters)

        reranked = await self._rerank(searched, rewritten, fused_docs, top_k)

        # Temporal questions: reason over the judgment's event graph before
        # the gate, since event passages can be the evidence the gate needs.
        temporal = await self._temporal_analysis(query, filters, [fused_meta[i] for i, _ in reranked])

        # Gate: check reranker score before generating or yielding citations
        max_score = max(score for _, score in reranked) if reranked else 0
        if max_score < settings.SIMILARITY_THRESHOLD and not self._temporal_evidence_ok(temporal):
            if temporal is not None:
                yield StreamChunk(type="temporal", temporal=temporal)
            yield StreamChunk(type="text", content=_INSUFFICIENT)
            return

        context_parts = []
        pre_citations: list[dict] = []
        passages: list[tuple[int, str, dict]] = []
        for rank, (orig_idx, score) in enumerate(reranked):
            doc = fused_docs[orig_idx]
            meta = fused_meta[orig_idx] if orig_idx < len(fused_meta) else {}
            passages.append((rank + 1, doc, meta))
            context_parts.append(
                document_block(
                    rank + 1,
                    meta.get("case_id"),
                    [
                        f"Case: {meta.get('case_name', 'Unknown')}",
                        f"Court: {meta.get('court', 'N/A')} | Date: {meta.get('date', 'N/A')}",
                        # Who ordered each amount in the passage (legal/orders.py, Phase 2b).
                        *monetary.amount_header(doc),
                    ],
                    doc,
                )
            )
            pre_citations.append(
                {
                    "rank": rank + 1,
                    "case_id": meta.get("case_id", ""),
                    "case_name": meta.get("case_name", "Unknown"),
                    "chunk_id": f"{meta.get('case_id', '')}__chunk_{meta.get('chunk_index', 0)}",
                    "source_type": source_type(meta.get("case_id")),
                    "page_number": meta.get("page_number"),
                    "content": doc[:500],
                    "similarity_score": round(score, 4),
                    "court": meta.get("court"),
                    "date": meta.get("date"),
                }
            )
        await self._add_amount_evidence(searched, fused_docs, fused_meta, reranked, context_parts, pre_citations, passages)
        analysis = await self._add_temporal_evidence(temporal, context_parts, pre_citations, passages)
        citations_data = [Citation(**c) for c in pre_citations]

        # Yield citations only after the threshold gate passes
        yield StreamChunk(type="citation", citations=citations_data)
        if temporal is not None:
            yield StreamChunk(type="temporal", temporal=temporal)
        yield StreamChunk(type="status", content="generating")

        context = "\n\n---\n\n".join(([analysis] if analysis else []) + context_parts)
        history_text = self._format_history(conversation_history or [])
        user_prompt = LEGAL_QA_USER.format(
            context=context,
            history=history_text,
            question=query,
        )

        full_answer = ""
        async for text_chunk in stream_text(user_prompt, system_prompt=LEGAL_QA_SYSTEM):
            full_answer += text_chunk
            yield StreamChunk(type="text", content=text_chunk)

        # Claim-level verification of the streamed answer. The UI replaces
        # the streamed draft with the verified answer it carries.
        if self.features.verification and full_answer.strip():
            yield StreamChunk(type="status", content="verifying")
            from app.services.ai.citations import normalize_citation_markers

            draft = self._strip_invalid_citations(normalize_citation_markers(full_answer), len(citations_data))
            verification = await self._verify(draft, passages, temporal)
            if verification is not None:
                yield StreamChunk(type="verification", verification=verification)

    async def _case_evidence(
        self, question: str, case_id: str, case_name: str, top_k: int
    ) -> list[tuple[str, dict[str, Any], float]]:
        """The normal retrieval path scoped to one judgment: query rewrite ->
        LegalBERT dense retrieval (case-filtered, question + rewrite) -> BM25
        + RRF fusion -> cross-encoder rerank (better of question/rewrite).
        Returns (passage, metadata, rerank score)."""
        rewritten = await rewrite_query(question, case_name=case_name)
        documents, metadatas = await self._retrieve_candidates(
            question, rewritten, {"case_id": case_id}
        )
        if not documents:
            return []
        fused_order = self._fuse_results(rewritten, documents, list(range(len(documents))))
        fused_docs = [documents[i] for i in fused_order]
        fused_meta = [metadatas[i] if i < len(metadatas) else {} for i in fused_order]
        fused_docs, fused_meta = self._rerank_pool(fused_docs, fused_meta, {"case_id": case_id})
        reranked = await self._rerank(question, rewritten, fused_docs, top_k)
        return [(fused_docs[i], fused_meta[i], score) for i, score in reranked]

    async def compare(
        self,
        case_a: dict[str, str],
        case_b: dict[str, str],
        question: str | None,
    ) -> RAGResult:
        """Grounded comparison of two indexed judgments.

        Each judgment contributes representative passages (title page, facts,
        issue, reasoning, decision, directions — see compare_evidence) plus,
        for a specific question, passages that match it. No relevance gate is
        applied to the whole judgment: a broad question matches no single
        passage, and gating on it refused every broad comparison. The only
        "no evidence" outcome is a judgment with no indexed text."""
        from app.services.ai import compare_evidence as ce

        start = time.perf_counter()

        async def evidence_for(case: dict[str, str]) -> list[ce.Passage]:
            chunks = await ce.load_chunks(self.embedder.collection, case["case_id"])
            passages = await ce.representative_passages(case["case_id"], chunks, self.embedder, self.reranker)
            if question and passages:
                scored = await self._case_evidence(question, case["case_id"], case["case_name"], 8)
                extra = ce.question_passages(scored, {p.chunk_index for p in passages})
                passages = sorted(passages + extra, key=lambda p: p.chunk_index)
            logger.info(
                f"Compare evidence case_id={case['case_id']}: "
                + ", ".join(f"#{p.chunk_index} {p.aspect}" + (f" ({p.score:.3f})" if p.score is not None else "") for p in passages)
            )
            return passages

        evidence = await asyncio.gather(evidence_for(case_a), evidence_for(case_b))
        empty = [c["case_name"] for c, ev in zip((case_a, case_b), evidence) if not ev]
        if empty:
            return RAGResult(
                answer=COMPARE_NO_TEXT.format(names=" and ".join(f"“{n}”" for n in empty)),
                citations=[], sufficient_context=False, context_used=False,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )

        context_parts: list[str] = []
        citations: list[Citation] = []
        doc_case: dict[int, str] = {}
        for label, case, passages in zip(("Case A", "Case B"), (case_a, case_b), evidence):
            for p in passages:
                n = len(citations) + 1
                doc_case[n] = case["case_id"]
                context_parts.append(
                    document_block(n, case["case_id"], [f"{label}: {case['case_name']} — {p.aspect}"], p.text)
                )
                citations.append(
                    Citation(
                        rank=n,
                        case_id=case["case_id"],
                        case_name=case["case_name"],
                        chunk_id=f"{case['case_id']}__chunk_{p.chunk_index}",
                        source_type=source_type(case["case_id"]),
                        page_number=p.meta.get("page_number"),
                        content=p.text[:500],
                        similarity_score=round(p.score, 4) if p.score is not None else 0.0,
                        court=p.meta.get("court"),
                        date=p.meta.get("date"),
                        selected_for=p.aspect,
                    )
                )

        prompt = CASE_COMPARE_USER.format(
            case_a=case_a["case_name"],
            case_b=case_b["case_name"],
            context="\n---\n".join(context_parts),
            question=question or COMPARE_GENERAL_QUESTION,
        )

        def cited_cases(answer: str) -> set[str]:
            nums = {int(n) for grp in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", answer) for n in grp.split(",")}
            return {doc_case[n] for n in nums if n in doc_case}

        def refused(answer: str) -> bool:
            return bool(re.match(r"^\W*(?:i\s+(?:couldn'?t|could\s+not|cannot|can'?t)\s+find|there\s+(?:is|are)\s+not\s+enough)", answer.strip(), re.I))

        def expand_ranges(answer: str) -> str:
            # "[1-8]" / "[6‑8, 14–15]" -> "[1, 2, …, 8]": every cited passage explicit.
            def one(m: re.Match) -> str:
                parts = []
                for piece in re.split(r"\s*,\s*", m.group(1)):
                    r = re.match(r"^(\d+)\s*[-‐-―]\s*(\d+)$", piece)
                    parts += [str(n) for n in range(int(r.group(1)), int(r.group(2)) + 1)] if r and int(r.group(1)) <= int(r.group(2)) <= int(r.group(1)) + 30 else [piece]
                return "[" + ", ".join(parts) + "]"
            return re.sub(r"\[(\d+(?:\s*[-‐-―]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-‐-―]\s*\d+)?)*)\]", one, answer)

        answer = ""
        for attempt in range(2):
            reminder = "" if attempt == 0 else COMPARE_RETRY_REMINDER
            answer = self._strip_invalid_citations(
                expand_ranges((await generate_text(prompt + reminder, system_prompt=CASE_COMPARE_SYSTEM)).strip()), len(citations)
            )
            missing = {case_a["case_id"], case_b["case_id"]} - cited_cases(answer)
            if not refused(answer) and not missing:
                break
            logger.info(
                f"Compare attempt {attempt + 1}: "
                + ("model declined" if refused(answer) else f"no citation from {len(missing)} judgment(s)")
            )

        if refused(answer) or not answer:
            return RAGResult(
                answer=COMPARE_TRY_SPECIFIC, citations=[], sufficient_context=False, context_used=False,
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
        return RAGResult(
            answer=answer,
            citations=citations,
            sufficient_context=True,
            context_used=True,
            latency_ms=int((time.perf_counter() - start) * 1000),
        )

    def _build_chroma_filters(self, filters: dict[str, Any] | None) -> dict | None:
        if not filters:
            return None
        where: dict[str, Any] = {}
        if filters.get("court"):
            where["court"] = {"$eq": filters["court"]}
        if filters.get("case_id"):
            where["case_id"] = {"$eq": filters["case_id"]}
        return where if where else None

    @staticmethod
    def _rerank_pool(
        fused_docs: list[str], fused_meta: list[dict], filters: dict[str, Any] | None
    ) -> tuple[list[str], list[dict]]:
        """The candidates the cross-encoder scores: all of them, except for a
        case-scoped query, where only the top TOP_K_RERANK_SCOPED in fused
        (dense + BM25) order are reranked — scoring a whole judgment took
        seconds. The case filter has already been applied, so every
        candidate belongs to the selected judgment either way."""
        cap = settings.TOP_K_RERANK_SCOPED
        if filters and filters.get("case_id") and cap > 0:
            return fused_docs[:cap], fused_meta[:cap]
        return fused_docs, fused_meta

    @staticmethod
    def _retrieval_n_results(filters: dict[str, Any] | None) -> int:
        """A case_id filter already narrows Chroma's search to one
        judgment's own chunks, so retrieving a wider pre-rerank candidate
        pool there is cheap and lets the cross-encoder see more of that
        judgment's real content instead of an arbitrary top-12 cutoff — for
        judgments up to TOP_K_RETRIEVAL_SCOPED chunks, all of it."""
        if filters and filters.get("case_id"):
            return settings.TOP_K_RETRIEVAL_SCOPED
        return settings.TOP_K_RETRIEVAL

    @staticmethod
    def _strip_invalid_citations(answer: str, num_docs: int) -> str:
        """Remove [N] inline citations where N is outside [1, num_docs].

        Only brackets containing short (<=2 digit) numbers are treated as
        citation markers — real legal citations like "[1994] 3 SCR 1" use
        4-digit years in brackets and must be left untouched, not deleted
        as an "invalid" citation index.
        """

        def _replace(m: re.Match) -> str:
            nums = [n.strip() for n in m.group(1).split(",")]
            if any(n.isdigit() and len(n) > 2 for n in nums):
                return m.group(0)
            valid = [n for n in nums if n.isdigit() and 1 <= int(n) <= num_docs]
            return f"[{','.join(valid)}]" if valid else ""

        return re.sub(r"\[([0-9,\s]+)\]", _replace, answer)

    def _format_history(self, history: list[Any]) -> str:
        if not history:
            return "No prior conversation."
        lines = []
        for msg in history[-6:]:  # Last 3 turns
            role = getattr(msg, "role", "unknown")
            content = getattr(msg, "content", "")[:200]
            lines.append(f"{role.upper()}: {content}")
        return "\n".join(lines)
