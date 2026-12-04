"""
Semantic search over indexed passages: the query (and an LLM rewrite of it)
is embedded and matched in ChromaDB, then a cross-encoder reranks the
candidates. There is no keyword/BM25 stage — the request's search_type is
recorded but does not change retrieval.

Results are ordered by relevance_score (the reranker's 0-1 score), which is
the score the UI shows; similarity_score (1 - cosine distance from the
vector search) is kept for API compatibility.
"""

import asyncio
import time

from loguru import logger

from app.core.config import settings
from app.core.redis import cache
from app.schemas.search import SearchFilters, SearchResponse, SearchResult
from app.services.ai.embedding_service import EmbeddingService
from app.services.ai.query_rewriter import rewrite_query
from app.services.ai.reranker import Reranker
from app.services.legal.access import Scope, filter_candidates


# Query-rewrite outcomes since this process started. A timeout or failure
# means the search ran on the original query alone. Each timeout is logged
# with the running rate, and a summary line every REWRITE_STATS_LOG_EVERY
# searches, so the rate can be followed over time in the logs.
REWRITE_STATS = {"searches": 0, "timeouts": 0, "errors": 0}
REWRITE_STATS_LOG_EVERY = 100


def _record_rewrite(outcome: str) -> None:
    if outcome != "ok":
        REWRITE_STATS[outcome] += 1
    n, t, e = REWRITE_STATS["searches"], REWRITE_STATS["timeouts"], REWRITE_STATS["errors"]
    summary = f"{t} timeouts ({t / n:.1%}), {e} errors in {n} searches since start"
    if outcome == "timeouts":
        logger.warning(
            f"Query rewrite timed out after {settings.QUERY_REWRITE_TIMEOUT_SECONDS}s; "
            f"searched with the original query only — {summary}"
        )
    if n % REWRITE_STATS_LOG_EVERY == 0:
        logger.info(f"Query rewrite stats: {summary}")


# Rewrites that missed the search's deadline and are finishing in the
# background (strong references, so they are not garbage-collected mid-flight).
_BACKGROUND_REWRITES: set[asyncio.Task] = set()


def _finish_in_background(task: asyncio.Task) -> None:
    """Let a timed-out rewrite complete (rewrite_query caches its own result)
    for at most QUERY_REWRITE_BACKGROUND_SECONDS, then cancel it. The request
    was already sent, so finishing it costs no extra tokens; cancelling it
    (the previous behaviour) threw the answer away and every repeat of a
    query that is slow when cold timed out again."""
    budget = settings.QUERY_REWRITE_BACKGROUND_SECONDS
    if budget <= 0 or task.done():
        task.cancel()
        return
    deadline = asyncio.get_running_loop().call_later(budget, task.cancel)
    _BACKGROUND_REWRITES.add(task)

    def _done(t: asyncio.Task) -> None:
        deadline.cancel()
        _BACKGROUND_REWRITES.discard(t)
        if not t.cancelled() and t.exception() is not None:
            logger.debug(f"Background query rewrite failed: {type(t.exception()).__name__}")

    task.add_done_callback(_done)


class SearchService:
    def __init__(self) -> None:
        self._embedder: EmbeddingService | None = None
        self._reranker: Reranker | None = None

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

    async def search(
        self,
        query: str,
        filters: SearchFilters | None = None,
        top_k: int = 10,
        search_type: str = "hybrid",
        scope: Scope | None = None,
    ) -> SearchResponse:
        """`scope`: the judgments this user may read (access.Scope). Every
        API request passes one; None means unrestricted (offline tools)."""
        start = time.perf_counter()

        chroma_where = self._filters_to_chroma(filters)
        if scope is not None:
            if scope.empty:
                return SearchResponse(
                    query=query, rewritten_query=query, results=[], total_results=0,
                    search_type=search_type, latency_ms=int((time.perf_counter() - start) * 1000),
                    filters_applied=filters,
                )
            chroma_where = scope.combine(chroma_where)
        n_results = min(top_k * 3, 50)

        # Retrieve with BOTH the user's own query and the LLM rewrite. The
        # rewrite can pad a short query with invented boilerplate (statutes,
        # case names) that drags the mean-pooled query vector toward the
        # largest judgments, pushing the genuinely matching case out of the
        # candidate pool entirely; the original wording keeps it in.
        # The original query's retrieval runs while the rewrite LLM call is
        # in flight, and a slow rewrite is abandoned after
        # QUERY_REWRITE_TIMEOUT_SECONDS — the search then uses the original
        # query alone.
        original = asyncio.create_task(
            self.embedder.similarity_search(query=query, n_results=n_results, where=chroma_where)
        )
        rewritten = await self._rewrite_or_original(query)
        raws = [await original]
        if rewritten != query:
            raws.append(
                await self.embedder.similarity_search(query=rewritten, n_results=n_results, where=chroma_where)
            )
        documents, metadatas, distances = self._merge_candidates(raws)
        documents, metadatas, distances = filter_candidates(documents, metadatas, scope, distances)
        documents, metadatas, distances = _within_dates(documents, metadatas, distances, filters)

        if not documents:
            return SearchResponse(
                query=query,
                rewritten_query=rewritten,
                results=[],
                total_results=0,
                search_type=search_type,
                latency_ms=int((time.perf_counter() - start) * 1000),
                filters_applied=filters,
            )

        # Rerank against what the user actually asked, not the rewrite.
        reranked = await self.reranker.rerank(query, documents, top_k=top_k)

        results = []
        for rank, (orig_idx, rerank_score) in enumerate(reranked):
            meta = metadatas[orig_idx] if orig_idx < len(metadatas) else {}
            semantic_score = 1 - (
                distances[orig_idx] if orig_idx < len(distances) else 0
            )

            results.append(
                SearchResult(
                    case_id=meta.get("case_id", ""),
                    case_name=meta.get("case_name", "Unknown"),
                    court=meta.get("court"),
                    judges=None,
                    judgment_date=meta.get("date"),
                    acts=None,
                    chunk_content=documents[orig_idx],
                    similarity_score=round(semantic_score, 4),
                    relevance_score=round(float(rerank_score), 4),
                    rank=rank + 1,
                    chunk_id=f"{meta.get('case_id', '')}__chunk_{meta.get('chunk_index', 0)}",
                )
            )

        return SearchResponse(
            query=query,
            rewritten_query=rewritten,
            results=results,
            total_results=len(results),
            search_type=search_type,
            latency_ms=int((time.perf_counter() - start) * 1000),
            filters_applied=filters,
        )

    @staticmethod
    async def _rewrite_or_original(query: str) -> str:
        """The LLM rewrite of `query`, or `query` itself if the rewrite takes
        longer than QUERY_REWRITE_TIMEOUT_SECONDS or fails. Outcomes are
        counted (REWRITE_STATS) and logged with the running rate.

        On timeout the rewrite is not cancelled but left to finish in the
        background (see _finish_in_background), so its result is cached for
        the next identical query; this search still uses the original query."""
        REWRITE_STATS["searches"] += 1
        outcome = "ok"
        task = asyncio.ensure_future(rewrite_query(query))
        try:
            return await asyncio.wait_for(
                asyncio.shield(task), timeout=settings.QUERY_REWRITE_TIMEOUT_SECONDS
            )
        except asyncio.CancelledError:
            task.cancel()  # the search itself was cancelled: don't leave the rewrite running
            raise
        except asyncio.TimeoutError:
            outcome = "timeouts"
            _finish_in_background(task)
        except Exception as e:  # rewrite_query handles its own errors; belt and braces
            outcome = "errors"
            logger.warning(f"Query rewrite failed ({type(e).__name__}); using the original query")
        finally:
            _record_rewrite(outcome)
        return query

    async def get_suggestions(self, prefix: str, limit: int = 5, scope: Scope | None = None) -> list[str]:
        if scope is not None and scope.empty:
            return []
        # Case names are only suggested from judgments the user may read, so
        # the cache is per readable set.
        cache_key = f"suggest:{scope.fingerprint + ':' if scope is not None else ''}{prefix.lower()}"
        cached = await cache.get(cache_key)
        if cached:
            return cached

        raw = await self.embedder.similarity_search(
            query=prefix, n_results=limit * 2, where=scope.where() if scope is not None else None
        )
        metas = raw.get("metadatas", [[]])[0]
        seen = set()
        suggestions = []
        for meta in metas:
            if scope is not None and not scope.allows(meta):
                continue
            name = meta.get("case_name", "")
            if name and name not in seen:
                seen.add(name)
                suggestions.append(name)
            if len(suggestions) >= limit:
                break

        await cache.set(cache_key, suggestions, ttl=300)
        return suggestions

    async def find_similar_cases(
        self, case_id: str, case_name: str, top_k: int = 5, scope: Scope | None = None
    ) -> list[dict]:
        if scope is not None and scope.empty:
            return []
        raw = await self.embedder.similarity_search(
            query=case_name, n_results=top_k + 5, where=scope.where() if scope is not None else None
        )
        metas = raw.get("metadatas", [[]])[0]
        distances = raw.get("distances", [[]])[0]

        seen_cases: set[str] = set()
        results = []
        for meta, dist in zip(metas, distances):
            cid = meta.get("case_id", "")
            if cid == case_id or cid in seen_cases or (scope is not None and not scope.allows(meta)):
                continue
            seen_cases.add(cid)
            results.append(
                {
                    "case_id": cid,
                    "case_name": meta.get("case_name", "Unknown"),
                    "court": meta.get("court"),
                    "similarity_score": round(1 - dist, 4),
                }
            )
            if len(results) >= top_k:
                break

        return results

    @staticmethod
    def _merge_candidates(raws: list[dict]) -> tuple[list[str], list[dict], list[float]]:
        """Union of Chroma query results, de-duplicated by chunk id (keeping
        the closest distance), ordered by distance."""
        best: dict[str, tuple[str, dict, float]] = {}
        for raw in raws:
            ids = raw.get("ids", [[]])[0]
            docs = raw.get("documents", [[]])[0]
            metas = raw.get("metadatas", [[]])[0]
            dists = raw.get("distances", [[]])[0]
            for i, doc in enumerate(docs):
                key = ids[i] if i < len(ids) else doc
                dist = dists[i] if i < len(dists) else 1.0
                if key not in best or dist < best[key][2]:
                    best[key] = (doc, metas[i] if i < len(metas) else {}, dist)
        merged = sorted(best.values(), key=lambda t: t[2])
        return [m[0] for m in merged], [m[1] for m in merged], [m[2] for m in merged]

    def _filters_to_chroma(self, filters: SearchFilters | None) -> dict | None:
        if not filters:
            return None
        conditions = []
        if filters.court:
            conditions.append({"court": {"$eq": filters.court}})
        if not conditions:
            return None
        return {"$and": conditions} if len(conditions) > 1 else conditions[0]


def _within_dates(documents: list, metadatas: list, distances: list, filters: SearchFilters | None):
    """Keep candidates whose judgment date lies in [date_from, date_to].

    The Search page sends Date From / Date To, but Chroma compares only
    numbers and the passage metadata stores the date as an ISO string
    ("1983-08-01"), so these filters were silently ignored. They are applied
    here, to the retrieved candidates, before reranking. With a date filter
    set, a passage without a readable date is left out: it cannot be shown
    to match. Without one, nothing changes."""
    lo = filters.date_from.isoformat() if filters and filters.date_from else None
    hi = filters.date_to.isoformat() if filters and filters.date_to else None
    if not lo and not hi:
        return documents, metadatas, distances
    keep = []
    for i, meta in enumerate(metadatas):
        d = str((meta or {}).get("date") or "")[:10]
        if len(d) != 10 or d[4] != "-" or d[7] != "-":
            continue
        if (lo and d < lo) or (hi and d > hi):
            continue
        keep.append(i)
    return [documents[i] for i in keep], [metadatas[i] for i in keep], [distances[i] for i in keep]
