"""Stage-by-stage trace of ChronoLegal retrieval for every question of a
dataset, against the read-only COPY of the vector store.

Records, per question: BM25 top-10 (the baseline), dense candidates (each
query), lexical (BM25) candidates added to the pool, the fused pool in RRF
order, the cross-encoder top-10 with scores, and stage timings. With
--reproduce <run_dir> it checks the reranked top-10 equals the saved run's.

Usage: python stage_trace.py <chroma_copy> <questions.json> <tokenizer: whitespace|current> <rewrites.json|-> <out.json> [--reproduce <run_dir>]
"""
import asyncio, csv, json, sys, time
from pathlib import Path

sys.path.insert(0, ".")
chroma, qpath, tok, rw_path, out_path = sys.argv[1:6]
repro = sys.argv[sys.argv.index("--reproduce") + 1] if "--reproduce" in sys.argv else None

from app.core.config import settings  # noqa: E402

settings.CHROMA_PERSIST_DIRECTORY = chroma
from app.core import redis as redis_cache  # noqa: E402

redis_cache._host_unresolvable = True
from app.services.ai import lexical_index  # noqa: E402
from app.services.ai.embedding_service import EmbeddingService, _get_chroma_client  # noqa: E402
from app.services.ai.rag_pipeline import RAGPipeline  # noqa: E402
from app.services.ai.search_service import SearchService  # noqa: E402
from benchmarks.retrieval.dataset import load_dataset  # noqa: E402
from benchmarks.retrieval.runner import corpus_fingerprint  # noqa: E402
from benchmarks.retrieval.systems import BM25System, ReadOnlyCollection, load_corpus, passage_id  # noqa: E402

if tok == "whitespace":
    lexical_index.tokenize = lambda text: text.lower().split()
lexical_index.INDEX_TTL_SECONDS = 1e9


async def main():
    coll = ReadOnlyCollection(_get_chroma_client().get_collection(settings.CHROMA_COLLECTION_NAME))
    corpus = load_corpus(coll)
    fp = corpus_fingerprint(corpus)["sha256"]
    ds = load_dataset(Path(qpath))
    rewrites = json.loads(Path(rw_path).read_text(encoding="utf-8")) if rw_path != "-" else {}
    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = coll
    bm25 = BM25System(rag, corpus)
    lexical_index._get_index(coll)
    saved = {}
    if repro:
        for r in csv.DictReader(open(Path(repro) / "per_question.csv", encoding="utf-8")):
            if r["system"] == "hybrid":
                saved[r["question_id"]] = [x for x in r["ranked_ids"].split("|") if x]
    out = {"fingerprint": fp, "tokenizer": tok, "rewrite": "replay" if rewrites else "off", "questions": []}
    mismatches = []
    for q in ds.questions:
        rewritten = rewrites.get(q.id, q.question)
        queries = [q.question] if rewritten == q.question else [q.question, rewritten]
        t0 = time.perf_counter()
        b = await bm25.retrieve(q, 10)
        t1 = time.perf_counter()
        raws = [await rag.embedder.similarity_search(query=x, n_results=rag._retrieval_n_results(None), where=None) for x in queries]
        t2 = time.perf_counter()
        dense = [[passage_id(m) for m in raw["metadatas"][0]] for raw in raws]
        lex = await lexical_index.lexical_candidates(lambda: coll, queries, settings.HYBRID_BM25_CANDIDATES, None)
        t3 = time.perf_counter()
        # The production pool, built exactly as _retrieve_candidates does.
        docs, metas = await rag._retrieve_candidates(q.question, rewritten, None)
        fused = rag._fuse_results(rewritten, docs, list(range(len(docs))))
        fdocs = [docs[i] for i in fused]
        fmeta = [metas[i] for i in fused]
        t4 = time.perf_counter()
        rr = await rag._rerank(q.question, rewritten, fdocs, 10)
        t5 = time.perf_counter()
        top = [passage_id(fmeta[i]) for i, _ in rr]
        # Scores for every pooled passage (where each relevant one landed).
        full = await rag._rerank(q.question, rewritten, fdocs, len(fdocs))
        rerank_rank = {passage_id(fmeta[i]): (n + 1, round(float(s), 4)) for n, (i, s) in enumerate(full)}
        if repro and saved.get(q.id) != top:
            mismatches.append(q.id)
        out["questions"].append({
            "id": q.id, "question": q.question, "rewritten": rewritten, "relevant": list(q.relevant_passage_ids),
            "bm25_top10": b.ranked_ids[:10], "dense": dense, "lexical": [passage_id(m) for _, m in lex],
            "pool_rrf_order": [passage_id(m) for m in fmeta], "reranked_top10": top,
            "rerank_rank_of_pool": rerank_rank, "rerank_scores_top10": [round(float(s), 4) for _, s in rr],
            "ms": {"bm25": round((t1 - t0) * 1000, 1), "dense": round((t2 - t1) * 1000, 1), "lexical": round((t3 - t2) * 1000, 1),
                   "pool_and_fusion": round((t4 - t3) * 1000, 1), "rerank_top10": round((t5 - t4) * 1000, 1)},
        })
        print(q.id, "ok", flush=True)
    out["reproduction_mismatches"] = mismatches
    out["fingerprint_after"] = corpus_fingerprint(load_corpus(coll))["sha256"]
    Path(out_path).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("reproduced saved run:", (not mismatches) if repro else "n/a", mismatches, "| fingerprint unchanged:", fp == out["fingerprint_after"])


asyncio.run(main())
