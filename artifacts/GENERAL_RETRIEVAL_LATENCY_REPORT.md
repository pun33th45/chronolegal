# General-search retrieval latency — ChronoLegal vs BM25

Date: 26 October 2026 · Dataset `chronolegal-retrieval-2026-10-12` v1 (30 questions; labels, formulas and evaluation rules unchanged) · Corpus 1,362 passages, sha `b4846be2…` (unchanged in every run) · Machine: Ryzen 5 5600H, CPU only, on mains power for every timed run.

## Summary

| | Screenshot run | Back-to-back fp32 (before) | Back-to-back int8 (after) | Fresh in-app run (after) |
|---|---|---|---|---|
| Run | `runs/20261026T153413Z-13421f` | `general_latency_2026-10-26/fp32_baseline` | `general_latency_2026-10-26/int8_default` | `runs/20261026T161430Z-66f60d` |
| ChronoLegal median · p95 | 267.3 · 371.2 ms | 222.3 · 293.7 ms | **172.2 · 232.6 ms** | **153.5 · 201.0 ms** |
| BM25 median · p95 | 5.7 · 8.0 ms | 4.4 · 6.3 ms | 5.3 · 7.7 ms | 4.5 · 6.3 ms |
| Recall@5 | 0.6289 | 0.6289 | 0.6289 | 0.6289 |
| Recall@10 | 0.6739 | 0.6739 | 0.6672 | 0.6672 |
| MRR@10 | 0.8111 | 0.8111 | 0.8028 | 0.8028 |
| nDCG@10 (experiment script) | 0.6860 | 0.6860 | 0.6809 | — |

- **What changed:** the same cross-encoder (`ms-marco-MiniLM-L-6-v2`) now runs with dynamic int8 weights in its transformer layers (`RERANKER_INT8=true`, new default). The classification head stays fp32. Candidate pool and timing scope are unchanged.
- **The fair before/after is the back-to-back pair:** −23% median, −21% p95. The fresh in-app run is lower again (−43% against the screenshot run), but part of that is run-to-run variance. The screenshot run's embedding p95 was 152 ms against a usual ~55 ms.
- **The cost:** Recall@10 −0.7 pp, MRR@10 −0.008, nDCG@10 −0.005, Recall@5 unchanged. ChronoLegal still beats BM25 on every quality metric.
- **The ~100 ms target was not reached.** The best lossless-or-near-lossless configuration measured is about 155–175 ms. Section 5 explains why and what sub-100 ms would cost.
- No metric, label, timer scope, question, label set or formula was changed. Reranking is still on for every candidate.

## 1. Reproduction and timing scope

- Screenshot = run `20261026T153413Z-13421f` (in-app, 3 trials per question, warm-up, query-vector cache off, AC power).
  - Settings: `TOP_K_RETRIEVAL=6`, `HYBRID_BM25_CANDIDATES=10` (13.7 candidates reranked on average), `TOP_K_RERANK_SCOPED=60` (case-scoped only).
  - Models: `RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2`, LegalBERT (`./.model_cache/legalbert` = `nlpaueb/legal-bert-base-uncased`).
- **Timer scope (checked, unchanged):** each system's latency is one `perf_counter` span over its whole per-query retrieval.
  - BM25: scoring + sort over its prebuilt index.
  - ChronoLegal: query embedding + Chroma search + BM25 candidate lookup (concurrent) + RRF + cross-encoder + ranking.
  - Index and model builds are excluded for **both** (`warmup_ms` in `run_config.json`).
  - Query rewriting is off in this retrieval-only benchmark and recorded as 0 ms. LLM answer generation is never included.

## 2. Confirmed bottleneck (stage medians, ms, 3 trials × 30 questions)

| Stage | Screenshot run | fp32 back-to-back | int8 back-to-back | In-app int8 |
|---|---:|---:|---:|---:|
| Query embedding (LegalBERT, 1 query) | 53.4 | 44.3 | 49.9 | 46.5 |
| Dense vector search (Chroma) | 7.8 | 6.5 | 7.2 | 6.4 |
| BM25 candidates (prebuilt index; runs alongside the two above) | 10.1 | 7.6 | 8.6 | 7.3 |
| Candidate stage, wall | 61.4 | 51.1 | 57.2 | 53.2 |
| RRF fusion | 1.3 | 0.9 | 1.2 | 0.9 |
| **Cross-encoder rerank (13.7 pairs)** | **199.8** | **166.2** | **117.6** | **101.1** |
| Total | 267.3 | 222.3 | 172.2 | 153.5 |

- **Tokenisation is not the cost.** Measured separately this morning at 5.4 ms against ~300 ms for the forward pass (`latency_2026-10-26/profiling`), and confirmed by the other session (3.5 ms).
- Ranking and serialisation are inside "rerank" and are sub-millisecond.
- **Repeated work: none found.**
  - Models load once (load locks).
  - The query is embedded once per query (cache off only for measurement).
  - The BM25 lexical index is prebuilt and reused (rebuilt only when the store's count changes).
  - No duplicate passages are reranked (candidates are de-duplicated by case and chunk).
  - One Chroma query per query; no database calls on the retrieval path.
- BM25 candidates already run in parallel with embedding and search.
- **The cross-encoder is compute-bound.** At fp32 it reaches ~85% of this CPU's measured matrix-multiply throughput.

## 3. Candidate-pool experiment (general search)

End-to-end measurement of the real path (`experiments/exp_general.py`, 3 trials, same questions and labels). "Top N" = rerank the first N candidates in RRF order; the rest follow in RRF order. The current pool is at most 16 candidates (13.7 on average), so "20" is the same as "all".

| Rerank pool | R@5 | R@10 | MRR@10 | nDCG@10 | Median · p95 |
|---|---:|---:|---:|---:|---:|
| all (current, fp32) | 0.6289 | 0.6739 | 0.8111 | 0.6860 | 248.6 · 332.2 |
| top 15 | 0.6289 | 0.6739 | 0.8111 | 0.6860 | 246.6 · 322.2 |
| top 10 | 0.5833 | 0.6150 | 0.8111 | 0.6440 | 196.6 · 231.8 |
| top 5 | 0.4633 | 0.6150 | 0.7687 | 0.6000 | 134.2 · 154.0 |

- **Not adopted.** Top 10 loses 4.6 pp R@5; top 5 falls to BM25's Recall@5 (0.48).
- The pool size itself was already tuned this morning: 6 dense + 10 BM25, identical quality to 12 + 12 (`latency_2026-10-26/`).
- Shrinking further at the source (6 + 6) measured −0.7 pp R@5/R@10 for ~50 ms.

## 4. Other variants measured (same harness)

| Variant | R@5 | R@10 | MRR@10 | nDCG@10 | Median · p95 | Decision |
|---|---:|---:|---:|---:|---:|---|
| int8 reranker, encoder only (**shipped**) | 0.6289 | 0.6672 | 0.8028 | 0.6809 | 181.8–187.0 · 241.7–243.3 | **adopted** (your choice) |
| int8 reranker, all Linear layers | 0.6289 | 0.6672 | 0.8028 | 0.6809 | 185.6 · 244.3 | no extra gain |
| int8 query embedding (LegalBERT) | 0.6206 | 0.6589 | 0.7778 | 0.6673 | 271.0 · 337.6 | **rejected**: slower and worse |
| int8 embedding + int8 reranker | 0.6206 | 0.6589 | 0.8000 | 0.6735 | 211.5 · 255.7 | rejected |
| int8 reranker + top 10 | 0.5833 | 0.6150 | 0.8111 | 0.6442 | 156.7 · 184.0 | rejected (quality) |

**Smaller rerankers** (downloaded for this experiment with your approval into the session scratchpad, not the app; **not adopted**). Same 13.7 candidates:

| Reranker | R@5 | R@10 | MRR@10 | nDCG@10 | Median · p95 |
|---|---:|---:|---:|---:|---:|
| MiniLM-L-6 int8 (shipped) | 0.6289 | 0.6672 | 0.8028 | 0.6809 | 198.6 · 249.0 (same run) |
| MiniLM-L-4 fp32 | 0.6222 | 0.6739 | 0.8056 | 0.6790 | 193.4 · 244.3 |
| MiniLM-L-4 int8 | 0.6167 | 0.6739 | 0.8111 | 0.6788 | 155.2 · 190.2 |
| MiniLM-L-2 fp32 | 0.6250 | 0.6906 | 0.7778 | 0.6727 | 135.2 · 166.4 |
| MiniLM-L-2 int8 | 0.6194 | 0.6906 | 0.7778 | 0.6698 | 112.6 · 142.4 |

The latencies in this table come from one run with all variants interleaved; that run's machine state put the shipped variant at 198.6 ms.

**Effect of int8 on scores and the evidence gate** (`experiments/int8_scoped_results.txt`). The reranker score drives the chat's 0.6 answer/refuse gate. int8 moves scores by a median of 0.125 (maximum 0.29) on the general pools.

| Set | fp32 R@5 / R@10 / MRR / nDCG | int8 | Gate decisions changed |
|---|---|---|---|
| v1 general (30) | 0.6289 / 0.6739 / 0.8111 / 0.6860 | 0.6289 / 0.6672 / 0.8028 / 0.6809 | 1 (ak12: 0.649 → 0.558, answered → refused) |
| v1 case-scoped (29) | 0.6701 / 0.7908 / 0.8084 / 0.7467 | 0.6632 / 0.7937 / 0.8204 / 0.7502 | 0 |
| v2 general (30) | 0.4760 / 0.6044 / 0.8439 / 0.6263 | 0.4711 / 0.6013 / 0.8292 / 0.6113 | 0 |
| v2 case-scoped (30) | 0.5045 / 0.6133 / 0.8431 / 0.6405 | 0.4981 / 0.6198 / 0.8442 / 0.6364 | 0 |

Case-scoped rows use the shipped `TOP_K_RERANK_SCOPED=60` path and the other session's `scoped_dataset()`.

**Live check** on the restarted int8 server:
- Question: "How much did the court order the State of Bihar to pay Rudul Sah?"
- Answer: Rs 30,000 plus the Rs 5,000 already paid. Citation 1 = chunk 47 (the order); all citations are from Rudul Sah.

## 5. Why 100 ms was not reached, and what it would take

- **Candidate floor.** Generating candidates costs ~50–60 ms on its own: one LegalBERT query embedding (~45–55 ms) plus search. Even with no reranking at all, ChronoLegal would take ~60 ms.
- **Reranker.** With the full 13.7-pair pool, the fastest same-model reranker measured is int8 at ~100–125 ms.
- **What sub-100 ms would need**, each a real trade:
  - a smaller reranker: L-2 int8 measured 112.6 ms median, MRR −0.033 vs fp32 L-6;
  - plus a cut to the rerank pool, which loses Recall@5 quickly (section 3);
  - or a different query encoder or a GPU.
  None of these was adopted.
- **ONNX Runtime.** `onnxruntime` is installed, but exporting the model needs the `onnx` package, which is not installed. Given the ~85% matrix-multiply efficiency, expect a modest gain at most.

## 6. Query rewriting (separate experiment, retrieval only)

Saved LLM rewrites were replayed (`retrieval_2026-10-12/exp_A2_end_to_end_llm_rewrite/rewrites.json`), so **no Groq calls** were made and no LLM time is included. All three runs are fp32 L-6, before the int8 change.

| Query used | Run (`general_latency_2026-10-26/…`) | R@5 | R@10 | MRR@10 | Median · p95 | Pairs reranked |
|---|---|---:|---:|---:|---:|---:|
| original only (benchmark) | `baseline_rewrite_off` | 0.6289 | 0.6739 | 0.8111 | 220.4 · 305.4 ms | 13.7 |
| original + rewrite (chat behaviour) | `rewrite_replay_original_plus_rewrite` | 0.6283 | 0.6933 | 0.8150 | 526.0 · 826.3 ms | 38.9 |
| rewrite only | `rewrite_only` (scratch dataset, question text = rewrite, labels unchanged) | 0.5378 | 0.6028 | 0.7194 | 238.4 · 333.4 ms | 13.8 |

- Original + rewrite buys about +2 pp Recall@10 for 2.4× the retrieval time, plus the LLM call itself (~0.6 s).
- Rewrite only is clearly worse.
- **Production chat was not changed** (as instructed).

## 7. Files changed

| File | Change |
|---|---|
| `backend/app/core/config.py` | New `RERANKER_INT8: bool = True` (documented trade-off; `false` = fp32 baseline). |
| `backend/app/services/ai/reranker.py` | `quantize_encoder()`: dynamic int8 for the encoder's Linear layers, applied at load when the setting is on (inside the existing load lock). Falls back unquantized, with a warning, for a non-torch model. |
| `backend/benchmarks/retrieval/runner.py` | `RERANKER_INT8` recorded in every run's settings. |
| `backend/benchmarks/retrieval/systems.py` | **Bug fix** (introduced with this morning's warm-up): replay-rewrite runs crashed (`KeyError: 'warmup-0'`), and LLM-rewrite runs spent 3 Groq calls on warm-up. Warm-up questions now skip the rewriter. |
| `backend/tests/unit/test_reranker_int8.py` (new, 3 tests); `test_retrieval_latency.py` (+1 test) | int8 quantises the encoder, not the head; the setting selects int8 or fp32; replay and LLM rewriters handle warm-up without an LLM call. |

The other session's `_rerank_pool`, `TOP_K_RERANK_SCOPED`, load locks and their tests are unchanged and pass.

## 8. Tests run

- Backend `pytest tests/unit` (dummy `DATABASE_URL`; never the live database): **591 passed, 18 skipped, 0 failed**. The skips are backup shell-script tests ("bash not available").
- Frontend `npx vitest run`: **175/175**.
- Focused: `test_reranker_int8.py` + `test_model_load_once.py` 6 passed; `test_retrieval_latency.py` + `test_retrieval_benchmark.py` 41 passed.
- Not run: the root-level legacy suite, and DB-backed API/integration tests.

## 9. Remaining bottlenecks

1. **Cross-encoder rerank, ~100–120 ms (int8)**: still ~65–70% of the total.
2. **LegalBERT query embedding, ~45–55 ms**: the floor for any dense retrieval with this model on this CPU.
3. **In real chat**, the LLM rewrite (~0.6 s) and reranking against both question and rewrite (~39 pairs) dominate. Retrieval-only numbers don't describe chat latency.
4. Run-to-run variance on this laptop is ±15–25% between runs. Compare runs taken back to back.

**State:** the `:8000` backend was restarted at about 21:43 local, with your approval, to load `RERANKER_INT8=true`. `/benchmarks` now shows run `20261026T161430Z-66f60d`. To roll back, set `RERANKER_INT8=false` in `backend/.env` and restart. Nothing was committed, pushed or deployed.
