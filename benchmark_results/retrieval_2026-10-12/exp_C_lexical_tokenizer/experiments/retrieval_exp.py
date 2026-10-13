"""Controlled retrieval experiments for ChronoLegal (read-only).

Runs in-process against a COPY of the vector store (CHROMA_PERSIST_DIRECTORY is
pointed at the copy for this process only) through the benchmark's
ReadOnlyCollection. Each config changes one factor from the production
configuration; settings are overridden in this process only — production
config files are not touched.

Usage: python retrieval_exp.py <chroma_copy_dir> <questions.json> <replay.json> <out.json> [config names...]
"""
import asyncio, json, os, statistics, sys, time
from pathlib import Path

sys.path.insert(0, ".")
chroma_dir, questions_path, replay_path, out_path = sys.argv[1:5]
only = set(sys.argv[5:])

from app.core.config import settings  # noqa: E402

settings.CHROMA_PERSIST_DIRECTORY = chroma_dir  # the copy, never the live store
from app.core import redis as redis_cache  # noqa: E402

redis_cache._host_unresolvable = True  # no cache: every query is really executed

from app.services.ai import lexical_index  # noqa: E402
from app.services.ai.embedding_service import EmbeddingService, _get_chroma_client  # noqa: E402
from app.services.ai.rag_pipeline import RAGPipeline  # noqa: E402
from benchmarks.retrieval.dataset import load_dataset  # noqa: E402
from benchmarks.retrieval.metrics import first_relevant_rank, reciprocal_rank_at_k, recall_at_k  # noqa: E402
from benchmarks.retrieval.runner import corpus_fingerprint  # noqa: E402
from benchmarks.retrieval.systems import (  # noqa: E402
    BM25System, HybridSystem, ReadOnlyCollection, load_corpus, make_rewriter, passage_id,
)

PROD = {"TOP_K_RETRIEVAL": settings.TOP_K_RETRIEVAL, "HYBRID_BM25_CANDIDATES": settings.HYBRID_BM25_CANDIDATES,
        "HYBRID_RRF_K": settings.HYBRID_RRF_K}
DEPTH = 10


def split(questions):
    """Session -30's split, verbatim: deterministic, label-blind, stratified
    by source judgment (alternate questions in id order within each)."""
    by_case = {}
    for q in sorted(questions, key=lambda q: q.id):
        by_case.setdefault(q.id[:2], []).append(q.id)
    tune, hold = set(), set()
    for ids in by_case.values():
        for i, qid in enumerate(ids):
            (tune if i % 2 == 0 else hold).add(qid)
    return tune, hold


# Stage timers around the two candidate sources inside _retrieve_candidates.
STAGE = {"dense_ms": 0.0, "lexical_ms": 0.0}
_orig_lex = lexical_index.lexical_candidates


async def timed_lexical(*a, **k):
    t = time.perf_counter()
    try:
        return await _orig_lex(*a, **k)
    finally:
        STAGE["lexical_ms"] += (time.perf_counter() - t) * 1000


lexical_index.lexical_candidates = timed_lexical
lexical_index.INDEX_TTL_SECONDS = 1e9  # harness only: no mid-run rebuild inside a timed question


import re as _re
from nltk.stem.snowball import SnowballStemmer as _Snowball

_WORD = _re.compile(r"[a-z0-9]+")
_stem = _Snowball("english").stem
TOKENIZERS = {
    "whitespace": lambda t: t.lower().split(),  # production
    "punct": lambda t: _WORD.findall(t.lower()),
    "stem": lambda t: [_stem(w) for w in _WORD.findall(t.lower())],
}
_ProdIndex = lexical_index.LexicalIndex


def lexical_index_class(tokenize):
    class TokIndex(_ProdIndex):
        def __init__(self, ids, documents, metadatas):
            from rank_bm25 import BM25Okapi

            self.ids, self.documents, self.metadatas = ids, documents, metadatas
            self._bm25 = BM25Okapi([tokenize(d) for d in documents]) if documents else None

        def top(self, query, n, where=None):
            if not self._bm25 or n <= 0:
                return []
            scores = self._bm25.get_scores(tokenize(query))
            allowed = range(len(self.ids))
            if where:
                eq = {k: v["$eq"] if isinstance(v, dict) else v for k, v in where.items()}
                allowed = [i for i in allowed if all(self.metadatas[i].get(k) == v for k, v in eq.items())]
            return sorted(allowed, key=lambda i: scores[i], reverse=True)[:n]

    return TokIndex


def use_tokenizer(name, collection):
    lexical_index.LexicalIndex = _ProdIndex if name == "whitespace" else lexical_index_class(TOKENIZERS[name])
    lexical_index.invalidate()
    t = time.perf_counter()
    lexical_index._get_index(collection)  # build outside the timed questions
    return (time.perf_counter() - t) * 1000


class Variant:
    """HybridSystem.retrieve, step for step, plus: rerank on/off, and an
    optional retrieval-query expansion (the reranker always sees the
    user's question and the rewrite, exactly as in production)."""

    def __init__(self, rag, corpus, rewrite, rerank=True, expand=None, cap=None):
        self.rag, self.corpus, self.rewrite, self.rerank, self.expand, self.cap = rag, corpus, rewrite, rerank, expand, cap

    async def retrieve(self, q):
        rag = self.rag
        filters = {"case_id": q.case_id} if q.case_id else None
        STAGE.update(dense_ms=0.0, lexical_ms=0.0)
        t0 = time.perf_counter()
        rewritten = await self.rewrite(q, self.corpus.case_name(q.case_id))
        t1 = time.perf_counter()
        query_for_retrieval = self.expand(q.question) if self.expand else q.question
        rw_for_retrieval = query_for_retrieval if rewritten == q.question else rewritten
        docs, metas = await rag._retrieve_candidates(query_for_retrieval, rw_for_retrieval, filters)
        t2 = time.perf_counter()
        fused = rag._fuse_results(rewritten, docs, list(range(len(docs)))) if docs else []
        pool_ids = [passage_id(metas[i]) for i in fused]
        if self.cap:
            fused = fused[: self.cap]
        fused_docs = [docs[i] for i in fused]
        fused_meta = [metas[i] for i in fused]
        t3 = time.perf_counter()
        if self.rerank and fused_docs:
            rr = await rag._rerank(q.question, rewritten, fused_docs, DEPTH)
            ranked = [passage_id(fused_meta[i]) for i, _ in rr]
        else:
            ranked = [passage_id(m) for m in fused_meta[:DEPTH]]
        t4 = time.perf_counter()
        ms = lambda a, b: round((b - a) * 1000, 2)  # noqa: E731
        return {
            "ranked": ranked, "candidates": [passage_id(m) for m in fused_meta], "pool": pool_ids,
            "latency_ms": ms(t0, t4),
            "stages": {"rewrite_ms": ms(t0, t1), "candidates_ms": ms(t1, t2), "dense_ms": round(STAGE["dense_ms"], 2),
                       "lexical_ms": round(STAGE["lexical_ms"], 2), "fusion_ms": ms(t2, t3), "rerank_ms": ms(t3, t4)},
        }


def configs(replay):
    base = dict(PROD)
    out = []

    def add(name, factor, rewrite="off", rerank=True, expand=None, cap=None, tok="whitespace", **over):
        out.append({"name": name, "factor": factor, "settings": {**base, **over}, "rewrite": rewrite,
                    "rerank": rerank, "expand": expand, "cap": cap, "tok": tok})

    if os.environ.get("EXP_SET") == "round3":
        add("base", "production")
        add("punct", "lexical tokeniser: strip punctuation", tok="punct")
        add("punct_dense18", "punct + dense18", tok="punct", TOP_K_RETRIEVAL=18)
        add("punct_dense24", "punct + dense24", tok="punct", TOP_K_RETRIEVAL=24)
        add("punct_dense36", "punct + dense36", tok="punct", TOP_K_RETRIEVAL=36)
        add("punct_dense36_cap24", "punct + dense36, rerank top 24 fused", tok="punct", TOP_K_RETRIEVAL=36, cap=24)
        return out
    if os.environ.get("EXP_SET") == "round2":
        add("base", "production")
        add("lexpunct", "lexical tokeniser: strip punctuation", tok="punct")
        add("lexstem", "lexical tokeniser: strip punctuation + Snowball stem", tok="stem")
        add("dense18", "dense pool size", TOP_K_RETRIEVAL=18)
        add("dense24", "dense pool size", TOP_K_RETRIEVAL=24)
        add("dense36", "dense pool size", TOP_K_RETRIEVAL=36)
        add("dense36_cap24", "dense36, rerank only the top 24 fused", TOP_K_RETRIEVAL=36, cap=24)
        add("dense36_cap30", "dense36, rerank only the top 30 fused", TOP_K_RETRIEVAL=36, cap=30)
        return out

    add("base", "production (d12+b12, k60, rerank, rewrite off)")
    for d in (18, 24, 36):
        add(f"dense{d}", "dense pool size", TOP_K_RETRIEVAL=d)
    for b in (0, 6, 18, 24):
        add(f"lex{b}", "BM25 candidates", HYBRID_BM25_CANDIDATES=b)
    add("replay", "query rewrite (deterministic replay of saved LLM rewrites)", rewrite="replay")
    add("norerank", "reranking disabled (fused RRF order)", rerank=False)
    for k in (20, 120):
        add(f"rrf{k}_norerank", "RRF k (only observable without reranking)", rerank=False, HYBRID_RRF_K=k)
    add("rrf20", "RRF k with reranking (expected identical ranking)", HYBRID_RRF_K=20)
    add("base_repeat", "production again (latency drift check)")
    return out


async def main():
    client = _get_chroma_client()
    collection = ReadOnlyCollection(client.get_collection(settings.CHROMA_COLLECTION_NAME))
    corpus = load_corpus(collection)
    fp = corpus_fingerprint(corpus)
    print(f"copy: {fp['passages']} passages, sha {fp['sha256'][:16]}", flush=True)
    ds = load_dataset(Path(questions_path))
    replay = json.loads(Path(replay_path).read_text(encoding="utf-8"))
    tune, hold = split(ds.questions)

    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = collection
    orig_search = rag._embedder.similarity_search

    async def timed_search(*a, **k):
        t = time.perf_counter()
        try:
            return await orig_search(*a, **k)
        finally:
            STAGE["dense_ms"] += (time.perf_counter() - t) * 1000

    rag._embedder.similarity_search = timed_search

    # Warm-up: models, lexical index, first queries (not measured).
    t = time.perf_counter()
    lexical_index._get_index(collection)
    print(f"lexical index build: {(time.perf_counter() - t) * 1000:.0f} ms", flush=True)
    warm_rw, _ = make_rewriter("off")
    for q in ds.questions[:3]:
        await Variant(rag, corpus, warm_rw).retrieve(q)

    # Sanity: the Variant with production settings must rank exactly like the
    # benchmark's own HybridSystem.
    ref = HybridSystem(rag, corpus, warm_rw)
    for q in ds.questions[:5]:
        a = (await ref.retrieve(q, DEPTH)).ranked_ids[:DEPTH]
        b = (await Variant(rag, corpus, warm_rw).retrieve(q))["ranked"]
        assert a == b, f"harness differs from HybridSystem on {q.id}"
    print("harness matches HybridSystem on 5 questions", flush=True)

    results = {"fingerprint_before": fp["sha256"], "split": {"tune": sorted(tune), "holdout": sorted(hold)},
               "prod_settings": PROD, "configs": {}}
    bm25 = BM25System(rag, corpus)
    rows = []
    for q in ds.questions:
        r = await bm25.retrieve(q, DEPTH)
        rows.append({"id": q.id, "ranked": r.ranked_ids[:DEPTH], "latency_ms": round(r.latency_ms, 2), "candidates": len(corpus.ids)})
    results["bm25"] = rows
    print("bm25 done", flush=True)

    for c in configs(replay):
        if only and c["name"] not in only:
            continue
        for k, v in c["settings"].items():
            setattr(settings, k, v)
        # Every config measures uncached queries: drop the in-process query
        # embedding cache (Redis is unavailable here, so it is the only cache).
        redis_cache._local_cache.clear()
        build_ms = use_tokenizer(c.get("tok", "whitespace"), collection)
        rw, _ = make_rewriter(c["rewrite"], replay=replay if c["rewrite"] == "replay" else None)
        var = Variant(rag, corpus, rw, rerank=c["rerank"], expand=c["expand"], cap=c.get("cap"))
        rows = []
        for q in ds.questions:
            r = await var.retrieve(q)
            rows.append({"id": q.id, **r})
        results["configs"][c["name"]] = {k: c.get(k) for k in ("factor", "settings", "rewrite", "rerank", "cap", "tok")} | {
            "rows": rows, "index_build_ms": round(build_ms)}
        lat = sorted(x["latency_ms"] for x in rows)
        print(f"{c['name']:<16} median {statistics.median(lat):7.1f} ms  (index build {build_ms:.0f} ms)", flush=True)
    rounds = int(os.environ.get("LATENCY_ROUNDS", "0"))
    chosen = [c for c in configs(replay) if not only or c["name"] in only]
    results["latency_rounds"] = {c["name"]: [] for c in chosen}
    for rnd in range(rounds):
        order = chosen[rnd % len(chosen):] + chosen[: rnd % len(chosen)]  # rotate so no config is always first
        for c in order:
            for k, v in c["settings"].items():
                setattr(settings, k, v)
            use_tokenizer(c.get("tok", "whitespace"), collection)
            redis_cache._local_cache.clear()
            var = Variant(rag, corpus, make_rewriter("off")[0], rerank=c["rerank"], cap=c.get("cap"))
            lats = []
            for q in ds.questions:
                lats.append((await var.retrieve(q))["latency_ms"])
            results["latency_rounds"][c["name"]].append(lats)
        print(f"latency round {rnd + 1}/{rounds} done", flush=True)
    use_tokenizer("whitespace", collection)
    for k, v in PROD.items():
        setattr(settings, k, v)

    results["fingerprint_after"] = corpus_fingerprint(load_corpus(collection))["sha256"]
    results["relevant"] = {q.id: list(q.relevant_passage_ids) for q in ds.questions}
    Path(out_path).write_text(json.dumps(results), encoding="utf-8")
    print("fingerprint unchanged:", results["fingerprint_before"] == results["fingerprint_after"])


asyncio.run(main())
