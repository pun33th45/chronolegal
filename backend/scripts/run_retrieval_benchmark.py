"""Benchmark BM25-only retrieval against ChronoLegal's hybrid retrieval pipeline.

READ-ONLY: opens the existing Chroma collection with get_collection (it is
never created, written or deleted) and never connects to the database. The
hybrid run calls the query-rewrite LLM unless --rewrite off / --replay-rewrites.

Run from backend/:

  # 1. list the passages you can label (writes a CSV; no benchmark yet)
  .venv/Scripts/python.exe scripts/run_retrieval_benchmark.py --list-passages passages.csv

  # 2. run the benchmark on your labelled questions
  .venv/Scripts/python.exe scripts/run_retrieval_benchmark.py \
      --dataset benchmarks/retrieval/my_questions.json --out benchmark_results/run1

  # reproducible re-run: reuse the exact query rewrites of a previous run
  .venv/Scripts/python.exe scripts/run_retrieval_benchmark.py \
      --dataset benchmarks/retrieval/my_questions.json --out benchmark_results/run2 \
      --replay-rewrites benchmark_results/run1/rewrites.json

Options:
  --rewrite llm|off     llm (default, as in production) or off (question used as-is)
  --trials N            retrieve each question N times per system (default 3); quality
                        comes from the first, latency statistics from all of them
  --systems bm25,hybrid which configurations to run (default both; end_to_end only)
  --experiment          end_to_end (A, default) | matched_all (B1) | matched_dense (B2):
                        B compares BM25 ranking with hybrid ranking over an identical,
                        label-free candidate pool (all passages, or the production
                        dense pool)
"""

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")


def open_collection(settings):
    import chromadb

    from benchmarks.retrieval.systems import ReadOnlyCollection

    if settings.CHROMA_MODE == "embedded":
        client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIRECTORY)
    else:
        client = chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)
    # get_collection raises if it doesn't exist — it never creates one.
    return ReadOnlyCollection(client.get_collection(settings.CHROMA_COLLECTION_NAME))


def list_passages(corpus, path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["passage_id", "case_id", "case_name", "chunk_index", "page_number", "text"])
        for pid, doc, m in zip(corpus.ids, corpus.documents, corpus.metadatas):
            w.writerow([pid, m.get("case_id"), m.get("case_name"), m.get("chunk_index"), m.get("page_number"), doc])
    print(f"wrote {len(corpus.ids)} passages to {path}")


async def main(a) -> int:
    # The pipeline caches query rewrites and embeddings via app.core.redis.
    # Keep those caches in this process only, so a benchmark run never writes
    # to a shared Redis (and never waits on an unreachable one).
    import app.core.redis as redis_cache

    redis_cache._host_unresolvable = True

    from app.core.config import settings
    from app.services.ai.embedding_service import EmbeddingService
    from app.services.ai.rag_pipeline import RAGPipeline, rewrite_query
    from benchmarks.retrieval.dataset import DatasetError, check_against_corpus, load_dataset
    from benchmarks.retrieval.runner import CUTOFFS, MRR_CUTOFF, aggregate, build_config, run_benchmark, write_outputs
    from benchmarks.retrieval.systems import (CLI_SYSTEMS, EXPERIMENTS, build_systems, load_corpus, make_rewriter,
                                              measurement_conditions, warm_up)

    collection = open_collection(settings)
    corpus = load_corpus(collection)
    if a.list_passages:
        list_passages(corpus, a.list_passages)
        return 0
    if not a.dataset or not a.out:
        print("--dataset and --out are required (or use --list-passages)")
        return 2

    try:
        dataset = load_dataset(a.dataset)
        check_against_corpus(dataset, set(corpus.ids))
    except DatasetError as e:
        print(e)
        return 1

    rag = RAGPipeline()
    rag._embedder = EmbeddingService()
    rag._embedder._collection = collection  # the read-only wrapper, never get_or_create
    # Every timed query computes its own query vector (in every trial).
    rag._embedder.query_cache = False

    replay = None
    if a.replay_rewrites:
        replay = json.loads(Path(a.replay_rewrites).read_text(encoding="utf-8"))
        missing = [q.id for q in dataset.questions if q.id not in replay]
        if missing:
            print(f"--replay-rewrites has no rewrite for: {missing}")
            return 1
    mode = "replay" if replay is not None else a.rewrite
    rewrite, rewrite_mode = make_rewriter(mode, rewrite_query=rewrite_query, replay=replay)
    if mode == "replay":
        rewrite_mode = f"replay:{a.replay_rewrites}"
    elif mode == "llm":
        rewrite_mode = f"llm:{getattr(settings, 'LLM_PROVIDER', '')}"
    chosen = build_systems(rag, corpus, a.experiment, rewrite,
                           tuple(s.strip() for s in a.systems.split(",") if s.strip()), allowed=CLI_SYSTEMS)

    # Load the models and build every index before timing, then run untimed
    # warm-up queries through each system, so question 1 measures steady state.
    warm = {}
    if any(s.name.startswith("hybrid") for s in chosen) or a.experiment != "end_to_end":
        t = time.perf_counter(); await rag.embedder.embed_text("warm up"); warm["embedding_model"] = round((time.perf_counter() - t) * 1000)
        t = time.perf_counter(); await rag.reranker.rerank("warm up", ["warm up"]); warm["reranker"] = round((time.perf_counter() - t) * 1000)
    warm.update(await warm_up(rag, chosen, dataset))

    depth = max(max(CUTOFFS), MRR_CUTOFF)
    results = await run_benchmark(dataset, chosen, trials=a.trials)
    aggs = aggregate(results)
    config = build_config(settings, dataset, corpus, rewrite_mode=rewrite_mode, depth=depth, warmup_ms=warm,
                          measurement=measurement_conditions(rag, trials=a.trials, warmup=warm))
    config["experiment"] = EXPERIMENTS[a.experiment]
    config["systems_run"] = [s.name for s in chosen]
    out = write_outputs(a.out, results, aggs, config)

    print(f"\n{len(dataset.questions)} questions, corpus {len(corpus.ids)} passages -> {out}")
    for row in aggs:
        print(f"  {row['system']:13} Recall@5 {row['recall@5']:.3f}  Recall@10 {row['recall@10']:.3f}  "
              f"MRR@10 {row['mrr@10']:.3f}  nDCG@10 {row.get('ndcg@10', 0):.3f}  latency median {row['latency_ms_median']:.0f} ms")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dataset", help="labelled questions JSON (see benchmarks/retrieval/dataset.example.json)")
    p.add_argument("--out", help="output directory for CSVs and run_config.json")
    p.add_argument("--rewrite", choices=["llm", "off"], default="llm")
    p.add_argument("--replay-rewrites", help="rewrites.json from a previous run (overrides --rewrite)")
    p.add_argument("--systems", default="bm25,hybrid", help="end_to_end only: any of bm25,dense,hybrid")
    p.add_argument("--experiment", choices=["end_to_end", "matched_all", "matched_dense"], default="end_to_end",
                   help="A: end_to_end; B1: matched_all (identical pool = all passages); B2: matched_dense (identical pool = production dense candidates)")
    p.add_argument("--trials", type=int, default=3,
                   help="times each question is retrieved by each system; latency statistics cover every one (default 3)")
    p.add_argument("--list-passages", metavar="CSV", help="write all passage IDs and texts to CSV for labelling, then exit")
    sys.exit(asyncio.run(main(p.parse_args())))
