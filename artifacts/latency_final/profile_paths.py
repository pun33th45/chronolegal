"""Stage-level profile of production retrieval, general vs case-scoped.

Runs in its own process from backend/ (read-only vector store, no database).
Each v2 question is run through the exact production stages of
RAGPipeline.stream (rewrite off, as in the benchmarks):
  embed (LegalBERT query vector) -> vector search (Chroma) -> lexical (BM25
  candidates) -> fusion (RRF) -> rerank, with rerank split into
  tokenization and model forward pass (the same calls CrossEncoder.predict
  makes). Cold = first query of a fresh pipeline; then 1 untimed warm pass;
  then TRIALS timed passes.
Usage: python profile_paths.py <out.json> [trials]
"""
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

import torch  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services import benchmark_runs as runs  # noqa: E402
from app.services.ai.embedding_service import EmbeddingService  # noqa: E402
from app.services.ai.rag_pipeline import RAGPipeline  # noqa: E402
from app.services.ai.search_service import SearchService  # noqa: E402
from benchmarks.retrieval.dataset import load_dataset  # noqa: E402
from benchmarks.suites.robustness import judgment_of  # noqa: E402

TRIALS = int(sys.argv[2]) if len(sys.argv) > 2 else 3


def pct(v, p):
    import math
    s = sorted(v)
    return s[min(len(s), max(1, math.ceil(p * len(s)))) - 1]


def summary(v):
    return {"median": round(statistics.median(v), 2), "p95": round(pct(v, 0.95), 2), "mean": round(statistics.fmean(v), 2), "n": len(v)}


async def one(rag, question: str, case_id: str | None) -> dict:
    from app.services.ai.lexical_index import lexical_candidates

    t = {}
    filters = {"case_id": case_id} if case_id else None
    t0 = time.perf_counter()
    where = rag._build_chroma_filters(filters)
    n_results = rag._retrieval_n_results(filters)
    a = time.perf_counter()
    vec = await rag.embedder.embed_text(question)
    b = time.perf_counter()
    t["embed_ms"] = (b - a) * 1000

    def q():
        kw = {"query_embeddings": [vec], "n_results": n_results, "include": ["documents", "metadatas", "distances"]}
        if where:
            kw["where"] = where
        return rag.embedder.collection.query(**kw)
    raw = await asyncio.get_event_loop().run_in_executor(None, q)
    c = time.perf_counter()
    t["vector_search_ms"] = (c - b) * 1000
    docs, metas, _ = SearchService._merge_candidates([raw])
    lex = await lexical_candidates(lambda: rag.embedder.collection, [question], settings.HYBRID_BM25_CANDIDATES, where)
    d = time.perf_counter()
    t["lexical_ms"] = (d - c) * 1000
    key = lambda m: (m.get("case_id"), m.get("chunk_index"))  # noqa: E731
    seen = {key(m) for m in metas}
    for doc, meta in lex:
        if key(meta) not in seen:
            seen.add(key(meta)); docs.append(doc); metas.append(meta)
    fused = rag._fuse_results(question, docs, list(range(len(docs))))
    fdocs = [docs[i] for i in fused]
    e = time.perf_counter()
    t["fusion_ms"] = (e - d) * 1000
    # Rerank, split exactly as CrossEncoder.predict does it (batches of 16).
    model = rag.reranker.model
    pairs = [[question, x] for x in fdocs]
    tok_ms = fwd_ms = 0.0
    lengths, padded = [], 0
    scores = []
    bs = type(rag.reranker).BATCH_SIZE
    with torch.inference_mode():
        for i in range(0, len(pairs), bs):
            batch = pairs[i:i + bs]
            s0 = time.perf_counter()
            feats = model.tokenizer([p[0] for p in batch], [p[1] for p in batch], padding=True, truncation="longest_first",
                                    return_tensors="pt", max_length=512)
            s1 = time.perf_counter()
            out = model.model(**feats).logits
            s2 = time.perf_counter()
            tok_ms += (s1 - s0) * 1000
            fwd_ms += (s2 - s1) * 1000
            am = feats["attention_mask"]
            lengths += am.sum(1).tolist()
            padded += am.numel()
            scores += torch.sigmoid(out).squeeze(-1).tolist()
    f = time.perf_counter()
    t["rerank_tokenize_ms"] = tok_ms
    t["rerank_forward_ms"] = fwd_ms
    t["rerank_ms"] = (f - e) * 1000
    t["total_ms"] = (f - t0) * 1000
    t["pairs"] = len(pairs)
    t["real_tokens"] = sum(lengths)
    t["padded_tokens"] = padded
    t["max_tokens"] = max(lengths) if lengths else 0
    return t


async def main():
    out = Path(sys.argv[1])
    corpus, collection = runs.load_corpus_cached(force=True)
    ds = load_dataset(runs._dataset_path("retrieval_2026-10-12_v2"))
    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = collection
    rag._embedder.query_cache = False
    result = {"settings": {k: getattr(settings, k) for k in ("TOP_K_RETRIEVAL", "TOP_K_RETRIEVAL_SCOPED", "HYBRID_BM25_CANDIDATES", "TOP_K_RERANKED")},
              "torch_threads": torch.get_num_threads(), "trials": TRIALS, "questions": len(ds.questions)}
    from app.services.ai import lexical_index
    lexical_index.invalidate()
    q0 = ds.questions[0]
    c0 = time.perf_counter(); cold_general = await one(rag, q0.question, None); cold_general["wall_ms"] = (time.perf_counter() - c0) * 1000
    cold_scoped = await one(rag, q0.question, judgment_of(q0))
    result["cold"] = {"general": cold_general, "scoped": cold_scoped}
    for q in ds.questions[:3]:  # untimed warm-up
        await one(rag, q.question, None); await one(rag, q.question, judgment_of(q))
    for path in ("general", "scoped"):
        rows = []
        for t in range(TRIALS):
            for q in ds.questions:
                rows.append(await one(rag, q.question, judgment_of(q) if path == "scoped" else None))
        keys = [k for k in rows[0] if k.endswith("_ms")]
        result[path] = {k: summary([r[k] for r in rows]) for k in keys}
        result[path]["pairs"] = summary([r["pairs"] for r in rows])
        result[path]["max_tokens"] = summary([r["max_tokens"] for r in rows])
        result[path]["padding_waste_pct"] = round(100 * (1 - sum(r["real_tokens"] for r in rows) / sum(r["padded_tokens"] for r in rows)), 1)
        result[path]["mean_tokens_per_pair"] = round(sum(r["real_tokens"] for r in rows) / sum(r["pairs"] for r in rows), 1)
        result[path]["forward_ms_per_pair"] = round(statistics.median([r["rerank_forward_ms"] / r["pairs"] for r in rows]), 2)
    out.write_text(json.dumps(result, indent=1))
    print(json.dumps({p: {k: result[p][k] for k in ("total_ms", "embed_ms", "vector_search_ms", "lexical_ms", "fusion_ms", "rerank_tokenize_ms", "rerank_forward_ms", "pairs")} for p in ("general", "scoped")}, indent=1))
    print("padding waste %", result["general"]["padding_waste_pct"], result["scoped"]["padding_waste_pct"],
          "tokens/pair", result["general"]["mean_tokens_per_pair"], result["scoped"]["mean_tokens_per_pair"],
          "fwd ms/pair", result["general"]["forward_ms_per_pair"], result["scoped"]["forward_ms_per_pair"])
    print("cold total ms", round(cold_general["total_ms"]), round(cold_scoped["total_ms"]))


asyncio.run(main())
