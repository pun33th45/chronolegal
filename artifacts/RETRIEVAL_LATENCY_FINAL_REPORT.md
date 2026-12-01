# Retrieval latency — final report

Date: 26 October 2026 · Machine: AMD Zen 3 laptop, 12 logical CPUs, 6 torch threads, mains power, no GPU ·
Corpus: 1,362 passages in 5 judgments (sha256 `b4846be26205…`, unchanged in every run) ·
Datasets: v2 `retrieval_2026-10-12_v2` (30 questions) and v1 `retrieval_2026-10-12` (30) — labels unchanged,
AI-assigned, not human-reviewed.

> **Update (about 21:45, after this report): the reranker now runs in int8.** At the user's request
> another session shipped `RERANKER_INT8=true` (dynamic int8 weights for the reranker's encoder) and
> restarted the backend at about 21:43; see `artifacts/GENERAL_RETRIEVAL_LATENCY_REPORT.md`. Every
> measurement below was made with the fp32 reranker. That session re-checked the shipped path, cap 60
> included, fp32 vs int8 (R@5 / R@10 / MRR@10 / nDCG@10; its numbers, not re-measured here):
>
> | Set | fp32 | int8 | Gate decisions changed |
> |---|---|---|---|
> | v1 case-scoped (29) | 0.670 / 0.791 / 0.808 / 0.747 | 0.663 / 0.794 / 0.820 / 0.750 | 0 |
> | v2 case-scoped (30) | 0.505 / 0.613 / 0.843 / 0.641 | 0.498 / 0.620 / 0.844 / 0.636 | 0 |
> | v1 general (30) | 0.629 / 0.674 / 0.811 / 0.686 | 0.629 / 0.667 / 0.803 / 0.681 | 1 (ak12: 0.649 → 0.558, now refused) |
> | v2 general (30) | 0.476 / 0.604 / 0.844 / 0.626 | 0.471 / 0.601 / 0.829 / 0.611 | 0 |
>
> Its live check on the int8 server: "How much did the court order the State of Bihar to pay Rudul Sah?"
> answered Rs 30,000 (+ Rs 5,000 already paid), citation [1] = passage 47, all citations from Rudul Sah.
> Case-scoped latencies under int8 were not re-measured here; the cap of 60 was chosen with fp32 scores.

## Verdict

**Latency improved, target not fully achieved.**

- Case-scoped retrieval: **2.8 s → 1.0 s median (v2) and 2.4 s → 0.8 s (v1)**, with Recall@5, Recall@10,
  MRR@10 and nDCG@10 all within noise of the previous behaviour on both question sets and no change in
  the evidence gate's decisions. The < 500 ms target is reachable only by reranking fewer passages, and
  below about 40 passages that measurably loses recall on v1, so it was not adopted.
- General hybrid retrieval without rerank: 70 ms median — already under the 100 ms target (unchanged).
- Full ChronoLegal (general): ~250 ms median, unchanged. The < 150 ms target is not reachable on this CPU
  without reranking fewer passages, which earlier measurements showed costs recall. Not adopted.
- In real chat (LLM query rewrite on), retrieval takes ~1.2 s (general) and ~2.5 s (case-scoped) because
  the rewrite costs ~0.6 s and doubles the reranking. That is the largest remaining lever (section 9).

## 1. Root cause — general retrieval

Profiled stage by stage (`latency_final/profile_paths.py`, exact production calls, 30 v2 questions,
after warm-up; `latency_final/profile_baseline.json`):

| Stage | Median | p95 |
|---|---:|---:|
| Query embedding (LegalBERT) | 53 ms | 62 ms |
| Vector search (Chroma) | 7.5 ms | 8.0 ms |
| BM25 candidates (prebuilt index) | 10 ms | 12 ms |
| RRF fusion | 1.3 ms | 1.5 ms |
| Cross-encoder tokenization | 3.5 ms | 5.3 ms |
| **Cross-encoder inference (14 pairs)** | **212 ms** | **339 ms** |
| Total | 285 ms | 420 ms |

The cross-encoder forward pass is 74% of the time, at ~15 ms per question–passage pair. It is
compute-bound: per-pair cost is the same in both paths (14.9 and 14.8 ms). Models load once per process
(cached), the BM25 index is prebuilt and reused, and query vectors are computed once per request, so
there is no repeated work to remove. No database call is made during retrieval; the case and
authorization checks happen in the chat endpoint, before retrieval.

## 2. Root cause — case-scoped retrieval

Same profile, case-scoped path:

| Stage | Median | p95 |
|---|---:|---:|
| Query embedding | 53 ms | 64 ms |
| Vector search (case filter, up to 200) | 19 ms | 26 ms |
| BM25 candidates (case filter) | 11 ms | 14 ms |
| Fusion | 7 ms | 10 ms |
| Cross-encoder tokenization | 42 ms | 52 ms |
| **Cross-encoder inference (186 pairs)** | **2,710 ms** | **3,354 ms** |
| Total | 2,841 ms | 3,504 ms |

**95% of the time is the cross-encoder scoring the whole judgment**: `TOP_K_RETRIEVAL_SCOPED=200` retrieves
every passage of a typical judgment (D.K. Basu 186, R.C. Poudyal capped at 200 of 968), and all of them
were reranked. Nothing was rebuilt per query, there were no repeated model loads and no database reads in
this path. Filtering happens inside the vector store and the lexical index, before candidates reach Python.
Cold start (first query of a fresh process) is ~10 s, almost all reranker loading; the server's startup
warm-up already pays it.

## 3. Experiments (one variable each)

| # | Experiment | Result | Kept? |
|---|---|---|---|
| 1 | Baseline | general 274 ms, scoped 2,647 ms (median, 2 trials) | — |
| 2 | Model/index reuse | already in place (cached models, prebuilt index, query-vector cache); verified, added load locks | locks kept |
| 3 | Reranker pairs sorted by length before batching (scores unchanged) | general 290 ms, scoped 2,636 ms — no gain, though 20% of tokens were padding | no |
| 4 | Batch size 32 / 8 (sorted) | scoped 2,829 / 2,569 ms — within noise | no |
| 5 | Scoped rerank cap (rerank only the top K fused candidates; the 200-passage pool is unchanged) | see below | **K = 60** |
| 6 | Parallel candidate retrieval | already parallel (lexical runs while the query is embedded); the reranker dominates | — |
| 7 | ONNX Runtime export | needs the `onnx` package (not installed); not added the night before a demo | no |

Cap sweep, case-scoped, one trial (`latency_final/sweep_*.json`; uncapped = rerank everything):

| Cap | v1 R@10 | v1 nDCG@10 | v1 median | v2 R@10 | v2 nDCG@10 | v2 median | Paired result vs uncapped |
|---|---:|---:|---:|---:|---:|---:|---|
| uncapped | 0.784 | 0.745 | 2,394 ms | 0.629 | 0.646 | 2,608 ms | — |
| 25 | 0.720 | 0.705 | 367 ms | 0.619 | 0.649 | 449 ms | **v1 clearly worse** (R@10 −0.064 [−0.132, −0.005]) |
| 30 | 0.720 | 0.704 | 431 ms | 0.624 | 0.650 | 546 ms | **v1 clearly worse** |
| 40 | 0.752 | 0.725 | 553 ms | 0.634 | 0.659 | 719 ms | no clear loss; v1 R@10 −0.032 on average |
| 50 | 0.756 | 0.726 | 688 ms | 0.616 | 0.643 | 880 ms | no clear loss |
| **60** | **0.791** | **0.747** | **753 ms** | **0.613** | **0.641** | **979 ms** | **no clear loss; pooled differences within ±0.004; same top 5 for 52 of 59 questions** |
| 80 | 0.791 | 0.747 | 979 ms | 0.629 | 0.647 | 1,292 ms | no clear loss |

No cap changed any evidence-gate decision (answer vs refusal) on either set.

How the cap was chosen, honestly: 25 was first chosen on v2 alone and looked free; the independent v1
check (runs `20261026T133202Z-02f70e` / `20261026T133339Z-40877b`) showed it clearly lost recall, so it
was rejected. 60 was then chosen as the smallest cap with no measurable loss on **both** sets. Both sets
were used to choose it, so no untouched question set remains to confirm it.

Known hard questions (`latency_final/probe.py`):
- D.K. Basu, "What safeguards did the Supreme Court lay down for arrests?" (the question that motivated
  the 200-passage pool): best rerank score 0.765 at every cap, so never refused; requirement passage 127
  stays in the top 5 at every cap.
- Rudul Sah, "How much did the court order the State of Bihar to pay Rudul Sah?": passage 47 (the
  Rs 30,000 order) ranked first at every cap.
- Rudul Sah, "What compensation did the Supreme Court order for Rudul Sah's illegal detention, and why?":
  passages 7 and 47 rank 35th and 27th **even with the whole judgment reranked**, so the cap neither
  causes nor fixes this miss.

## 4–5. Before / after — official runs (3 trials, after warm-up)

| Configuration | Run | R@5 | R@10 | MRR@10 | nDCG@10 | Median | p95 |
|---|---|---:|---:|---:|---:|---:|---:|
| v2 BM25, whole collection | after `…134809Z-39a77e` | 0.420 | 0.486 | 0.776 | 0.524 | 7 ms | 10 ms |
| v2 Dense only | `…133501Z-536e64` | 0.314 | 0.413 | 0.500 | 0.371 | 64 ms | 74 ms |
| v2 Hybrid, no rerank | `…133501Z-536e64` | 0.375 | 0.540 | 0.610 | 0.485 | 73 ms | 86 ms |
| v2 Full ChronoLegal, whole collection — before | `…122738Z-0a7407` | 0.476 | 0.604 | 0.844 | 0.626 | 265 ms | 399 ms |
| v2 Full ChronoLegal, whole collection — after | `…134809Z-39a77e` | 0.476 | 0.604 | 0.844 | 0.626 | 253 ms | 375 ms |
| v2 BM25, one judgment | `…134809Z-39a77e` | 0.450 | 0.533 | 0.733 | 0.539 | 1 ms | 6 ms |
| **v2 ChronoLegal, one judgment — before** | `…122738Z-0a7407` | 0.505 | 0.629 | 0.843 | 0.646 | **2,815 ms** | **3,793 ms** |
| **v2 ChronoLegal, one judgment — after (cap 60)** | `…134809Z-39a77e` | 0.505 | 0.613 | 0.843 | 0.641 | **1,000 ms** | **1,247 ms** |
| v1 Full ChronoLegal, whole collection — before / after | `…133615Z-5603a4` / `…135032Z-f89f39` | 0.629 | 0.674 | 0.811 | 0.686 | 214 / 213 ms | 285 / 283 ms |
| **v1 ChronoLegal, one judgment — before** | `…133615Z-5603a4` (cap off) | 0.679 | 0.784 | 0.808 | 0.745 | **2,427 ms** | **2,774 ms** |
| **v1 ChronoLegal, one judgment — after (cap 60)** | `…135032Z-f89f39` | 0.670 | 0.791 | 0.808 | 0.747 | **794 ms** | **963 ms** |

Run IDs are under `benchmark_results/suites/robustness/` and `…/ablation/` (prefix `20261026T`). All runs:
0 errors and 0 timeouts; corpus fingerprint unchanged; `code_matches_disk: true`.

Case-scoped, after minus before (paired, 95% bootstrap): v2 R@5 +0.000, R@10 −0.015 [−0.043, +0.002],
MRR +0.000, nDCG −0.005 [−0.019, +0.006]; v1 R@5 −0.009 [−0.026, 0], R@10 +0.007 [0, +0.021],
MRR +0.000, nDCG +0.002 [−0.006, +0.011] — **no clear difference on any measure**. ChronoLegal still clearly
beats BM25 in case scope after the change (v2 and v1: Recall@10, MRR@10, nDCG@10). v1 Recall@5
(+10.6 pp) was first reported as a clear win too, but its interval is [0.0, +20.7 pp]: the lower bound was
zero up to floating-point rounding (1.7e-17), so it is not a clear win; the rule now ignores rounding noise.

Ablation note: the v2 ablation after the change (`…133501Z-536e64`) reproduced the before run
(`…122436Z-8dc5aa`) exactly on quality; it was taken while the cap was 25, which only affects case-scoped
questions (none in the ablation).

## 6. Real chat path (LLM rewrite on) — run `20261026T135251Z-3371bc` (v2, 1 trial)

| Path | Median | p95 | Rewrite | Rerank (pairs) | Embedding |
|---|---:|---:|---:|---:|---:|
| General | 1,168 ms | 2,341 ms | 565 ms | 443 ms (38) | 178 ms |
| Case-scoped (cap 60) | 2,520 ms | 4,272 ms | 605 ms | 1,506 ms (117) | 198 ms |

Chat reranks every candidate against both the question and the rewrite, doubling the pairs. On this
set the rewrite also scored lower (case-scoped MRR@10 0.710 vs 0.843 without it; one trial, and LLM
rewrites vary).

End-to-end check through `RAGPipeline.stream` (cap 60, rewrite on, generation on): "How much did the court
order the State of Bihar to pay Rudul Sah?" cited passage 47 first and answered Rs 30,000 (plus the
Rs 5,000 already paid), every citation from Rudul Sah; 1.6 s to citations on a warm second question.
"What compensation … and why?" still answers wrongly that no compensation was awarded (pre-existing miss;
section 3).

## 7. Files changed

- `backend/app/core/config.py` — new `TOP_K_RERANK_SCOPED = 60` (documented; 0 restores reranking the whole pool).
- `backend/app/services/ai/rag_pipeline.py` — `_rerank_pool()`; used in `run()`, `stream()` and `_case_evidence()` (Compare).
- `backend/benchmarks/retrieval/systems.py` — `HybridSystem` uses the same `_rerank_pool()` so the benchmark measures production.
- `backend/benchmarks/retrieval/runner.py` — records `TOP_K_RERANK_SCOPED` in every run's settings.
- `backend/app/services/ai/reranker.py`, `backend/app/services/ai/embedding_service.py` — model loading serialised (one load under concurrent first requests).
- Tests: `backend/tests/unit/test_case_scoped_pool.py` (updated: whole judgment still retrieved; best 60 fused candidates reranked; a passage dense ranks 75th still reaches the reranker through BM25 and is cited; the trade-off — a passage neither ranks highly — pinned; cap 0 restores the old behaviour), new `backend/tests/unit/test_model_load_once.py`.
- Reproducibility: `artifacts/latency_final/` (profiling, experiment and probe scripts with their raw outputs).

Not changed: relevance labels, questions, metrics, `SIMILARITY_THRESHOLD` (0.6), the reranker model, the
general candidate pool, case filtering, authorization, citation handling.

## 8. Tests

- Focused: `test_case_scoped_pool.py` 14 passed; `test_model_load_once.py` 3 passed (and fails with the
  lock removed); retrieval/chat-scope/RAG tests 61 passed.
- Full safe suites: backend `pytest tests/unit` **587 passed, 18 skipped**; frontend vitest **175/175**;
  `tsc --noEmit` clean. The unsafe root-level suite was not run.
- Existing coverage relied on for the other listed areas: lexical index reuse/invalidation and case-scoped
  BM25 isolation (`test_lexical_candidates.py`), Chroma client lock (`test_embedding_provider_config.py`),
  case-scope enforcement end to end (`test_chat_case_scope.py`).

## 9. Remaining bottlenecks

1. **Cross-encoder inference, ~15 ms per pair, compute-bound on this CPU.** Every remaining reduction
   means fewer pairs or a faster runtime. ONNX Runtime (fp32, same model) is the next quality-preserving
   candidate, but needs the `onnx` package for export and its own score-equality check.
2. **LLM query rewrite in chat**: ~0.6 s per question plus doubled reranking (≈0.75 s more in case scope),
   and lower measured quality on v2. Turning it off for chat — or reranking only the original question —
   is the largest single lever, but it is a behaviour change for vague questions ("what did this case
   hold?") that the labelled sets do not cover. Recommended next step, not done tonight.
3. Answer generation (~11–12 s median in the answer-quality suite) dwarfs retrieval end to end.
4. A known retrieval miss in Rudul Sah for "What compensation … and why?" (independent of the cap).

## 10. Configuration for tomorrow's demo

```
TOP_K_RETRIEVAL=6            HYBRID_BM25_CANDIDATES=10     HYBRID_SEARCH=true   HYBRID_RRF_K=60
TOP_K_RETRIEVAL_SCOPED=200   TOP_K_RERANK_SCOPED=60        TOP_K_RERANKED=5     SIMILARITY_THRESHOLD=0.6
EMBEDDING: local LegalBERT (./.model_cache/legalbert)      RERANKER: cross-encoder/ms-marco-MiniLM-L-6-v2
LLM: groq openai/gpt-oss-20b (rewrite unchanged: on)
RERANKER_INT8=true   (shipped later by the general-latency work; see the update at the top)
```

The server on port 8000 was restarted at 21:00 with this change and passed a live case-scoped check (cap 60
loaded; Rudul Sah answer correct, citation passage 47, all citations from that judgment), and restarted
again at about 21:43 by the other session with int8. For any later restart, run one live
case-scoped check (for example "How much did the court order the State of Bihar to pay Rudul Sah?" should
cite passage 47 and Rs 30,000). Avoid the "What compensation … and why?" phrasing in the demo. To return
to the previous behaviour, set `TOP_K_RERANK_SCOPED=0` in `backend/.env` (reranks the whole judgment again).
