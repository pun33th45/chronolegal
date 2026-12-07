"""Known hard case-scoped questions under each scoped rerank cap (production
stages, rewrite off). Prints the top 5 passages sent to the LLM, the best
rerank score (gate at SIMILARITY_THRESHOLD) and the rank of target passages."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from app.services import benchmark_runs as runs  # noqa: E402
from app.services.ai.embedding_service import EmbeddingService  # noqa: E402
from app.services.ai.rag_pipeline import RAGPipeline  # noqa: E402
from benchmarks.retrieval.systems import passage_id  # noqa: E402

DK = "upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_7ae65c23"
RS = "upload_d3342a2c-a3b4-42c1-92e0-f5c90352da8e_631c2d20"
v2 = {q["id"]: q for q in json.load(open("../benchmark_results/retrieval_2026-10-12_v2/dataset/questions.json", encoding="utf-8"))["questions"]}
dk_targets = sorted({p for k in ("dk19", "dk20", "dk24") for p in v2[k]["relevant_passage_ids"]})
PROBES = [
    ("What safeguards did the Supreme Court lay down for arrests?", DK, dk_targets),
    ("What compensation did the Supreme Court order for Rudul Sah's illegal detention, and why?", RS, [f"{RS}__chunk_7", f"{RS}__chunk_47"]),
    ("How much did the court order the State of Bihar to pay Rudul Sah?", RS, [f"{RS}__chunk_7", f"{RS}__chunk_47"]),
]


async def main():
    _, collection = runs.load_corpus_cached(force=True)
    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = collection
    out = []
    for question, case, targets in PROBES:
        docs, metas = await rag._retrieve_candidates(question, question, {"case_id": case})
        fused = rag._fuse_results(question, docs, list(range(len(docs))))
        fdocs = [docs[i] for i in fused]
        fids = [passage_id(metas[i]) for i in fused]
        full = await rag._rerank(question, question, fdocs, len(fdocs))
        score_of = {i: s for i, s in full}
        for cap in (None, 80, 50, 30, 25, 20):
            n = len(fdocs) if cap is None else min(cap, len(fdocs))
            ranked = sorted(range(n), key=lambda i: score_of[i], reverse=True)  # same scores: rerank is per-pair
            top = [fids[i] for i in ranked]
            out.append({"q": question[:60], "cap": cap or "all", "pool": len(fdocs), "reranked": n,
                        "top5": [t.rsplit("_", 1)[1] for t in top[:5]], "best": round(score_of[ranked[0]], 3),
                        "target_ranks": {t.rsplit("_", 1)[1]: (top.index(t) + 1 if t in top else None) for t in targets},
                        "target_fused_positions": {t.rsplit("_", 1)[1]: (fids.index(t) + 1 if t in fids else None) for t in targets}})
            print(json.dumps(out[-1]))


asyncio.run(main())
