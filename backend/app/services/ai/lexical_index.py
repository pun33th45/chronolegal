"""In-process BM25 index over every passage in the vector store, used to add
lexical candidates to the dense candidate pool before RRF and reranking.

Why: dense retrieval alone (LegalBERT top TOP_K_RETRIEVAL) produced the whole
candidate pool, and BM25 only re-ordered those few passages. On the labelled
retrieval benchmark every relevant passage the pipeline missed was missing
from that pool — never lost in ranking — while BM25 over all passages found
many of them. Adding BM25's own top candidates lifts the pool's recall.

The index holds (id, text, metadata) for all passages; it is built lazily
from the collection with read-only `get` calls, in a worker thread, and
rebuilt after any committed upload or delete (filter_cache.on_invalidate),
whenever the store's passage count differs from the index's, or after
INDEX_TTL_SECONDS (for an edit that keeps the count, made by another process).

Tokenisation is lowercase alphanumeric runs (`tokenize`), so a word with
punctuation attached ("custody,", "arrest.", "(Article 22)") still matches
the bare word in a question. Splitting on whitespace alone left those
unmatched; on the labelled retrieval benchmark this change raised the pool's
recall on both the tuning and the held-out half with no question worse
(benchmark_results/retrieval_2026-10-12/exp_C_lexical_tokenizer/). The
BM25 baseline and RAGPipeline._bm25_rank (RRF) keep whitespace tokens.
"""

import asyncio
import re
import threading
import time
from collections.abc import Callable
from typing import Any

from loguru import logger

INDEX_TTL_SECONDS = 600.0
_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric runs: punctuation never sticks to a word."""
    return _WORD.findall(text.lower())

_PAGE = 2000
_MAX_PAGES = 500  # 1,000,000 passages; a hard stop so a bad response can never loop


class LexicalIndex:
    def __init__(self, ids: list[str], documents: list[str], metadatas: list[dict]) -> None:
        from rank_bm25 import BM25Okapi

        self.ids, self.documents, self.metadatas = ids, documents, metadatas
        self._bm25 = BM25Okapi([tokenize(d) for d in documents]) if documents else None

    @classmethod
    def from_collection(cls, collection: Any) -> "LexicalIndex":
        ids, docs, metas, offset = [], [], [], 0
        for _ in range(_MAX_PAGES):
            got = collection.get(include=["documents", "metadatas"], limit=_PAGE, offset=offset)
            page_ids = got.get("ids") if isinstance(got, dict) else None
            if not isinstance(page_ids, list):
                raise TypeError("vector store returned no id list")  # never loop on a bad response
            if not page_ids:
                break
            ids += page_ids
            docs += [d or "" for d in got["documents"]]
            metas += [m or {} for m in got["metadatas"]]
            offset += len(page_ids)
            if len(page_ids) < _PAGE:
                break
        return cls(ids, docs, metas)

    def top(self, query: str, n: int, where: dict[str, Any] | None = None) -> list[int]:
        """Indices of the n best-scoring passages that match `where` (the
        same filters the dense search uses: {"field": {"$eq"|"$in": ...}},
        several fields, or {"$and": [...]})."""
        if not self._bm25 or n <= 0:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        allowed = range(len(self.ids))
        if where:
            where = _with_sets(where)
            allowed = [i for i in allowed if matches(self.metadatas[i], where)]
        ranked = sorted(allowed, key=lambda i: scores[i], reverse=True)
        return ranked[:n]


def matches(meta: dict, where: dict[str, Any]) -> bool:
    """Whether passage metadata satisfies a vector-store style filter.
    Supports $and, $eq, $in and a bare value (equality). An unknown
    operator matches nothing: a filter that cannot be evaluated must not
    widen what a user can see."""
    for key, cond in where.items():
        if key == "$and":
            if not all(matches(meta, c) for c in cond):
                return False
            continue
        value = meta.get(key)
        if isinstance(cond, dict):
            for op, arg in cond.items():
                if op == "$eq":
                    ok = value == arg
                elif op == "$in":
                    ok = value in arg
                else:
                    ok = False
                if not ok:
                    return False
        elif value != cond:
            return False
    return True


def _with_sets(where: dict[str, Any]) -> dict[str, Any]:
    """The same filter with each $in list as a set (constant-time lookups
    when a user can read many judgments)."""
    out: dict[str, Any] = {}
    for key, cond in where.items():
        if key == "$and":
            out[key] = [_with_sets(c) for c in cond]
        elif isinstance(cond, dict):
            out[key] = {op: frozenset(arg) if op == "$in" else arg for op, arg in cond.items()}
        else:
            out[key] = cond
    return out


_lock = threading.Lock()
_cache: dict[str, Any] = {"index": None, "source": None, "built_at": 0.0}


def invalidate() -> None:
    _cache["index"] = None


def _source_key(collection: Any) -> tuple[str, str]:
    # A new Collection object is created per EmbeddingService, so the cache is
    # keyed by the collection itself (name + id), not the Python object.
    return (str(getattr(collection, "name", "")), str(getattr(collection, "id", "")))


def _store_count(collection: Any) -> int | None:
    """Passages in the store now, or None if the store can't say (a fake)."""
    try:
        n = collection.count()
    except Exception:
        return None
    if asyncio.iscoroutine(n):  # an async fake; the real store is synchronous
        n.close()
        return None
    return n if isinstance(n, int) else None


def _get_index(collection: Any) -> LexicalIndex:
    with _lock:
        fresh = time.monotonic() - _cache["built_at"] < INDEX_TTL_SECONDS
        # A different passage count means vectors were added or removed since the
        # build — e.g. an upload whose vectors landed after its database commit
        # fired invalidate(), or a write by another process. count() is ~0.5 ms
        # on the embedded store, so this is checked on every query and a new
        # upload is never missing from the lexical pool for the TTL.
        count = _store_count(collection)
        if count is not None and _cache["index"] is not None and count != len(_cache["index"].ids):
            fresh = False
        if _cache["index"] is None or _cache["source"] != _source_key(collection) or not fresh:
            t0 = time.perf_counter()
            _cache.update(index=LexicalIndex.from_collection(collection), source=_source_key(collection), built_at=time.monotonic())
            logger.info(
                f"Lexical candidate index built: {len(_cache['index'].ids)} passages "
                f"in {(time.perf_counter() - t0) * 1000:.0f} ms"
            )
        return _cache["index"]


def warm(collection: Any) -> float:
    """Build the index now (if needed) so the first query doesn't pay for it.
    Returns the milliseconds spent."""
    t0 = time.perf_counter()
    _get_index(collection)
    return (time.perf_counter() - t0) * 1000


async def lexical_candidates(
    get_collection: Callable[[], Any], queries: list[str], n: int, where: dict[str, Any] | None
) -> list[tuple[str, dict]]:
    """(document, metadata) of BM25's top-n passages for each query, in BM25
    order, de-duplicated. `get_collection` returns the vector-store collection
    (resolved in the worker thread). Never raises: on any failure the dense
    pool is used alone."""
    if n <= 0:
        return []
    try:
        def work():
            index = _get_index(get_collection())
            seen, out = set(), []
            for q in queries:
                for i in index.top(q, n, where):
                    if index.ids[i] not in seen:
                        seen.add(index.ids[i])
                        out.append((index.documents[i], index.metadatas[i]))
            return out

        return await asyncio.to_thread(work)
    except Exception as exc:  # the lexical pool is an addition, never a point of failure
        logger.warning(f"Lexical candidates unavailable, using dense candidates only: {exc}")
        return []


def _register_invalidation() -> None:
    from app.services.legal import filter_cache

    filter_cache.on_invalidate(invalidate)


_register_invalidation()
