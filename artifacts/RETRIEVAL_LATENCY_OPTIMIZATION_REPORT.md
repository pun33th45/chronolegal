# Retrieval latency optimization — ChronoLegal vs BM25

Date: 26 October 2026 · Dataset: `chronolegal-retrieval-2026-10-12` (30 questions, labels unchanged) · Corpus: 1,362 passages in 5 judgments (sha256 `b4846be2…`, unchanged by every run)

## Summary

| | BM25 baseline | ChronoLegal before | ChronoLegal after |
|---|---:|---:|---:|
| Median retrieval latency | 5.5 ms | 366.9 ms | **256.4 ms** (−30%) |
| p95 retrieval latency | 7.8 ms | 444.4 ms | **330.6 ms** (−26%) |
| Recall@5 | 0.4806 | 0.6289 | **0.6289** (unchanged) |
| Recall@10 | 0.5272 | 0.6739 | **0.6739** (unchanged) |
| MRR@10 | 0.6167 | 0.8111 | **0.8111** (unchanged) |

*Before* and *after* use the same corrected benchmark harness, 3 trials per question, on mains power (runs `before_fair_pool12x12` and `after_pool6x10` in `benchmark_results/latency_2026-10-26/`).

- **The 150 ms target was not reached.** The best result with no quality loss is 256 ms median. A smaller pool measured 203 ms median at a cost of −0.7 pp Recall@5 and Recall@10 (see section 5). At this machine's measured throughput, reaching 150 ms would mean reranking about 6 passages, and the sweep showed that costs about 7 pp Recall@5.
- **ChronoLegal is now about 47× slower than BM25, not 6.2×.** It got faster, but the earlier BM25 figure (70 ms) was mostly BM25 rebuilding its index on every query. Scoring a prebuilt index takes about 5 ms. The fair gap in absolute terms is about 251 ms per question at the median.

## 1. Root cause (measured)

Each stage was timed separately with `time.perf_counter()` (`profiling/profile_stages.py`, warm medians, 3 trials × 30 questions after one cold trial):

| Stage | Median | Share of ChronoLegal total |
|---|---:|---:|
| Query rewrite (off for the retrieval benchmark) | 0 ms | — |
| LegalBERT query embedding | 51.9 ms | 13% |
| Chroma vector search (top 12) | 8.3 ms | 2% |
| BM25 candidates from the prebuilt lexical index | 6.8 ms | 2% |
| RRF fusion | 1.8 ms | <1% |
| Cross-encoder tokenisation | 5.4 ms | 1% |
| **Cross-encoder forward pass (20.3 passages × ~131 tokens)** | **301.5 ms** | **~78%** |
| ChronoLegal total | 387.9 ms | |
| BM25 baseline: tokenise all 1,362 passages + build index + score | 12.1 + 44.6 + 6.1 ms | |

That profile ran on battery; the AC-power runs below agree to within about 5%.

**Root cause: cross-encoder inference, which is compute-bound on this CPU, multiplied by the size of the candidate pool.** It was not repeated work, database access, or the benchmark instrumentation.

- Models are loaded once and reused (`lru_cache`). Query vectors were already cached by text. Each benchmark question is asked once, so that cache never applied.
- Raw fp32 matrix-multiply throughput on this CPU measured 243 GFLOPS. The reranker forward pass runs at about 208 GFLOPS, roughly 85% of that, so inference is already near the hardware limit.
- Alternatives measured on the real candidate pools (`profiling/rr_micro.py`, `jit_micro.py`, `overlap_micro.py`):

| Variant | Rerank ms | Result |
|---|---:|---|
| Current `CrossEncoder.predict`, batch 16 | ~300 | reference |
| One batch of 32 | 295 | no gain |
| Length-sorted batches | 382 | slower |
| 12 or 4 torch threads (default 6) | 362 / 379 | slower |
| TorchScript trace / freeze + optimize | 282 / 305 | within noise |
| Eager attention (default SDPA: 265) | 313 | slower |
| bf16 autocast | 2,722 | no bf16 hardware on Zen 3 |
| Dynamic int8 quantisation | 192 | **rejected**: scores moved by up to 0.31; top-10 order matched on only 6.7% of questions |
| Overlap the LegalBERT embedding with reranking | −5 ms | both compete for the same 6 cores |

- Cost scales with the number of passages reranked: about 15 ms per passage. So the lever is the pool size.

Secondary findings:
1. **The BM25 baseline rebuilt its index on every query.** That was about 57 of its ~63 ms.
2. **Runs started from the app had no warm-up.** Question 1 cost 944 ms in run `20261026T113802Z-c9d879`.
3. **The CLI warm-up did not build the lexical index**, so question 1 paid for it (901 ms maximum).
4. **The server's startup warm-up loaded both models but never ran a forward pass**, so the first real query paid about 0.5 s (embedding) + 0.4 s (reranker) + about 0.1 s (index build).

## 2. Files changed

| File | Change and reason |
|---|---|
| `backend/app/core/config.py` | `TOP_K_RETRIEVAL` 12 → 6, `HYBRID_BM25_CANDIDATES` 12 → 10. The rerank pool drops from 20.3 to 13.7 passages on average, with identical quality (section 4). |
| `backend/app/services/ai/rag_pipeline.py` | The BM25 candidate lookup now runs concurrently with the query embedding and vector search; merge order is unchanged (dense first, then new lexical passages). A failed dense search cancels the lookup. Adds opt-in `stage_timings` for the benchmark (`None` in production). |
| `backend/app/services/ai/lexical_index.py` | Freshness check: a store passage count that differs from the index rebuilds it on the next query (`count()` ≈ 0.5 ms). New uploads can't be missing for the 10-minute TTL, including vectors written after the commit hook or by another process. Adds `warm()`. |
| `backend/app/services/ai/embedding_service.py` | The query-vector cache key now includes the embedding provider and model, so a model change can never return old vectors. The key holds no user or scope data, because the vector depends only on the text. Adds `query_cache` (turned off by the benchmark) and opt-in stage timings. The other session's Chroma client lock is untouched. |
| `backend/app/services/ai/reranker.py` | `Reranker.BATCH_SIZE = 16`, so run metadata records the real value. Model, activation and threshold are unchanged. |
| `backend/app/main.py` | Startup warm-up now runs one embedding pass and one reranker pass and builds the lexical index (each step non-fatal). |
| `backend/benchmarks/retrieval/systems.py` | BM25 baseline: one prebuilt `BM25Okapi` per scope; rankings are identical to `_bm25_rank` (tested). Hybrid: per-stage timings (`candidates` = `embed` + `vector_search`, with `lexical` concurrent; plus `fusion`, `rerank`, `rerank_pairs`); stage `dense_ms` renamed `candidates_ms`. New `warm_up()` (index builds plus 3 untimed queries not in the dataset) and `measurement_conditions()` (trials, cache policy, CPU, threads, power, memory). |
| `backend/benchmarks/retrieval/runner.py` | `trials=N`: each question is retrieved N times per system, alternating which system goes first. Latency statistics cover every sample. Quality comes from trial 1, and any ranking change across trials is flagged. New `latency_breakdown.json`. Run config records the candidate pool and BM25 index policy. |
| `backend/scripts/run_retrieval_benchmark.py` | `--trials` (default 3), shared warm-up, query-vector cache off, measurement record. |
| `backend/app/services/benchmark_runs.py`, `app/api/v1/endpoints/benchmarks.py` | In-app runs get the same warm-up, trials (default 3, max 5) and cache policy. `get_run` returns `latency_breakdown` (recomputed from per-question timings for older runs). The report gains latency and stage tables. `timings` skips list values. |
| `frontend/src/features/benchmarks/Latency.tsx`, `latencyStats.ts` (new); `Summary.tsx`, `api.ts`; `pages/BenchmarksPage.tsx`, `BenchmarkPresentationPage.tsx` | New "Speed and relevance" panel: BM25 and ChronoLegal median / p95 / mean, absolute difference in ms, slowdown ratio, quality from the same run, per-stage bars, and the measurement conditions. Everything comes from the selected run. The text explains that BM25 is the lightweight lexical baseline and ChronoLegal adds embedding, vector search and reranking for relevance; it says ChronoLegal is faster only if the run measured that. The existing latency table gains a Difference column. |
| Tests | New `backend/tests/unit/test_retrieval_latency.py` (13 tests) and `frontend/src/features/benchmarks/LatencyPanel.test.tsx` (8 tests). Updated `test_retrieval_benchmark.py`, `test_benchmark_api.py`, `test_case_scoped_pool.py` for the intended behaviour changes above. |

Nothing changed in the dataset, relevance labels, metric formulas, reranker model, `SIMILARITY_THRESHOLD`, RRF method, LegalBERT, or the case-scoped pool (`TOP_K_RETRIEVAL_SCOPED` = 200).

## 3. Before / after stage timings (ChronoLegal, median · p95 ms, 3 trials × 30 questions, AC power)

| Stage | Before (pool 12+12) | After (pool 6+10) |
|---|---:|---:|
| Query embedding | 52.4 · 59.8 | 50.5 · 57.9 |
| Vector search | 8.1 · 9.4 | 7.5 · 8.9 |
| BM25 candidates (concurrent with the two above) | 8.9 · 12.2 | 9.1 · 12.2 |
| Candidate generation (wall) | 60.3 · 68.9 | 57.8 · 66.2 |
| RRF fusion | 1.5 · 1.9 | 1.0 · 1.5 |
| **Cross-encoder rerank** | **302.2 · 376.2** | **194.9 · 268.5** |
| Passages reranked per question | 20.3 | 13.7 |
| **Total** | **366.9 · 444.4** | **256.4 · 330.6** |
| BM25 baseline total (prebuilt index) | 5.2 · 7.3 | 5.5 · 7.8 |

The BM25 candidate lookup now overlaps the embedding and search instead of following them. Its ~7–9 ms saving is within run-to-run noise here.

## 4. Before / after latency and quality, all runs

| Run (`benchmark_results/…`) | Harness | Pool | R@5 | R@10 | MRR@10 | BM25 median · p95 | ChronoLegal median · p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| `runs/20261026T113802Z-c9d879` (app, the run on the UI) | old, no warm-up, 1 trial | 20.3 | 0.6289 | 0.6739 | 0.8111 | 69.8 · 89.0 | 433.8 · 709.1 |
| `latency_2026-10-26/before_cli_original` | old CLI, 1 trial | 20.3 | 0.6289 | 0.6739 | 0.8111 | 55.2 · 69.5 | 370.7 · 539.5 |
| `latency_2026-10-26/before_fair_pool12x12` | new, 3 trials | 20.3 | 0.6289 | 0.6739 | 0.8111 | 5.2 · 7.3 | 366.9 · 444.4 |
| **`latency_2026-10-26/after_pool6x10`** | new, 3 trials | **13.7** | **0.6289** | **0.6739** | **0.8111** | 5.5 · 7.8 | **256.4 · 330.6** |
| `latency_2026-10-26/option_pool6x6` (not adopted) | new, 3 trials | 10.3 | 0.6222 | 0.6672 | 0.8111 | 5.1 · 7.8 | 202.7 · 261.3 |

The in-app path was also run separately with the new code against the copied store (2 trials; output in the session scratchpad, not committed): hybrid 251.1 ms median, 332.0 ms p95, with identical quality.

The quality reference (R@5 0.6289, R@10 0.6739, MRR@10 0.8111) was checked against `runs/20261026T113802Z-c9d879/aggregate_metrics.csv` before any change, and every run reproduces it except the 6+6 option.

**Per question, 6+10 vs 12+12:**
- No question's Recall@5, Recall@10 or first-relevant rank changed (0 better, 0 worse), and rankings were identical across all trials.
- The exact order of unlabelled passages does shift. Top-5 lists are identical for 21 of 30 questions, top-10 for 5 of 30. So in chat, the 5 passages sent to the LLM can differ for some questions even though the labelled relevant ones are the same. Answer and citation quality were **not** re-evaluated after this change.

**How the pool size was chosen** (`profiling/pool_sweep.py`, `pool_sweep*.json`):
- Each question's full pool was scored once, and smaller pools were replayed from those scores. The replay reproduces the baseline exactly.
- Reranking only the top N of the RRF order lost a lot (R@5 0.55–0.59 for N = 8–14), so that approach was rejected.
- Taking fewer candidates from each source while still reranking all of them held quality. 6 dense + 10 BM25 matched 12+12 on the tuning half (odd question numbers) and the held-out half (even), and was the smallest such setting.
- Caveat: both halves come from the same 30 questions, and the labels were AI-assigned and still await human review (see the dataset description).

## 5. The measured trade-off option (not adopted)

6 dense + 6 BM25 (10.3 passages) gives 202.7 ms median and 261.3 ms p95: 54 ms faster than the adopted setting. It costs −0.7 pp Recall@5 and −0.7 pp Recall@10 (0.6222 / 0.6672), with the same MRR@10. Three questions got worse (x01, dk05, dk12), one better (dk15), and held-out Recall@10 fell 2.4 pp. To use it, set `HYBRID_BM25_CANDIDATES=6` in `backend/.env`. No setting tried reached 150 ms without a larger loss (4+4: 0.5589 / 0.5906).

## 6. Hardware, models and configuration

- **Machine:** AMD Ryzen 5 5600H (6 cores / 12 threads), 15.3 GB RAM, Windows 11 (10.0.26200), on mains power for every before/after run. The first profile ran on battery and is labelled as such. CPU only (`torch 2.13.0+cpu`, Intel MKL / oneDNN), 6 torch threads.
- **Models (unchanged):**
  - Embedding: LegalBERT from `./.model_cache/legalbert`, the `nlpaueb/legal-bert-base-uncased` weights, mean-pooled and L2-normalised, max length 512.
  - Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2`, max length 512, sigmoid activation, batch 16.
  - Vector store: Chroma 1.5.9, embedded, cosine.
- **Libraries:** rank-bm25 0.2.2, sentence-transformers 5.7.0, transformers 5.15.0, numpy 2.5.2, Python 3.13.5.
- **Settings:** `HYBRID_SEARCH=true`, `HYBRID_RRF_K=60`, `TOP_K_RERANKED=5` (the benchmark ranks 10 for @10 metrics), `SIMILARITY_THRESHOLD=0.6`.
- **Benchmark protocol:**
  - Query rewrite off, so latency is retrieval only with no LLM call in either system.
  - Untimed warm-up first: model loads, one embedding and one rerank pass, the lexical index build (~95 ms), the BM25 index build (~36 ms), and 3 queries not in the dataset through both systems.
  - 3 trials per question, with the systems alternating which goes first each trial. Latency statistics cover all 90 samples per system.
  - Query-vector cache off, so every timed query computes its own embedding. No result cache in either system.
  - The vector store is read-only during runs, via a copy of `backend/chroma_data` (the live store was never opened by a second process). No question was excluded or failed.
  - Every run records this in `run_config.json` → `measurement` and `warmup_ms`.

## 7. Tests run

- Backend focused suites (benchmark, API, audit, start errors, lexical candidates, case-scoped pool, chat rewrite drift, compare): 137 passed.
- New `tests/unit/test_retrieval_latency.py`: 13 passed. It covers:
  - cache key by model with no scope data, and cache on vs off
  - index reuse, rebuild on upload or delete, and `warm`
  - dense-first order with deduplication, and the lexical lookup running concurrently
  - case scope holding for dense and lexical candidates, with the scoped pool size unchanged
  - configured pool sizes, and a dense failure cancelling the lexical task
  - trials, alternation and statistics; warm-up queries are never measured
- Full safe backend suite: `DATABASE_URL=<dummy> pytest tests/unit` → 568 passed, 18 skipped, 2 failed. Both failures are in `tests/unit/test_benchmark_suites.py`, an uncommitted file another session was writing at the time; they concern that suite's report wording, not this change. The root-level legacy suite and DB-backed tests were **not** run.
- Frontend: `vitest run` → 167 passed (23 files). `tsc --noEmit` clean. ESLint clean on the changed files.

## 8. Remaining bottlenecks and next steps

1. **The cross-encoder is still 76% of retrieval time** (195 ms). Options, each needing its own measured experiment against this dataset:
   - (a) fp32 ONNX Runtime. `onnxruntime` is already installed, but exporting needs the `onnx` package, which isn't. Since PyTorch already reaches about 85% of this CPU's matrix-multiply throughput, expect at most a modest gain.
   - (b) A smaller cross-encoder, such as MiniLM-L-4 or L-2. That needs a model download and a quality check.
   - (c) Truncating passages for reranking. This changes scores.
2. **LegalBERT query embedding (~50 ms) is now the floor**, together with vector search and fusion (~60 ms total). Query vectors are already cached for repeated questions.
3. **Chat with the LLM rewrite on reranks twice**, once against the question and once against the rewrite: about 2 × 13.7 passages. That path, and the rewrite's own ~0.6 s LLM call, is outside this retrieval-only benchmark. An end-to-end measurement would need to be labelled and run consistently for both systems.
4. **The reranker takes ~9 s to load at startup**, mostly Hugging Face Hub checks. Setting `HF_HUB_OFFLINE=1` or a local model path would remove that. This affects startup only.
5. The in-process cache fallback (`app/core/redis.py`) has a TTL but no size bound.
6. **The running backend still uses the old settings and code.** It must be restarted to pick up `TOP_K_RETRIEVAL=6`, `HYBRID_BM25_CANDIDATES=10`, the warm-up and the new benchmark harness. The run on the Benchmarks page (`20261026T113802Z-c9d879`) predates these changes; a new in-app run after a restart will show the new panel with stage timings.
7. Re-run the answer and citation evaluation, since the LLM context set changed for some questions, and have a human review the relevance labels.
