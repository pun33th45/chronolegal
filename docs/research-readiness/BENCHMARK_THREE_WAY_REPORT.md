# Three-way benchmark: BM25 vs Semantic Search vs ChronoLegal

Date: 2026-12-09. Status: built and tested locally, then rebuilt into Docker on 127.0.0.1:8180. **Update 2026-12-10:** committed and pushed to `main` in `1ee3bf1` (2026-12-09); not deployed beyond the laptop Docker stack. The Quick preset is a 6-question demonstration sample, not a statistical test.

## 1. Files changed

### Backend
| File | Change |
|---|---|
| `backend/app/services/benchmark_runs.py` | Added the `quick` and `extended` presets, `presets_info()` and question-subset validation. Retrievals are counted per system as ok or failed. Added a `_Guarded` wrapper, so a failed retrieval is recorded instead of aborting the run. `list_runs()` now caches finished runs and scans the answer-eval files once per call. |
| `backend/app/api/v1/endpoints/benchmarks.py` | `RunRequest.preset`, and up to three systems. `/config` exposes the presets and the three systems. `list_runs`, `get_run` and `run_questions` run in `asyncio.to_thread` so that they don't block the event loop. |
| `backend/benchmarks/retrieval/systems.py` | `APP_SYSTEMS = ("bm25","dense","hybrid")`. `DenseSystem` records `embed_ms` and `vector_search_ms`. |
| `backend/tests/unit/test_benchmark_api.py` | Updated for the new contract: three systems and the presets. |
| `backend/tests/unit/test_benchmark_three_way.py` | New: 11 tests. |

### Frontend
| File | Change |
|---|---|
| `frontend/src/features/benchmarks/api.ts` | Preset types, plus `phase`, `retrievals` and `question_ids` on runs. |
| `frontend/src/features/benchmarks/math.ts` | `dense` is now labelled "Semantic Search". |
| `frontend/src/features/benchmarks/threeWayModel.ts` | New: labels, colours, best-value selection that keeps ties, and the results reading, which is built only from measured values. |
| `frontend/src/features/benchmarks/ThreeWay.tsx` | New: Quick/Extended chooser, method cards, server-driven progress, results table, three charts and a per-question rank table. |
| `frontend/src/pages/BenchmarksPage.tsx` | The three-way card comes first. The two-system cards appear only for two-system runs. Polling every 1 s. |
| `frontend/src/pages/BenchmarksThreeWay.test.tsx` | New: 8 tests. |

### Unchanged
- The frozen datasets, including the 78-question held-out set.
- Gold labels and historical runs.
- `.env` and `.env.neon`.
- The production retrieval configuration.

The only new data is the four check runs under `benchmark_results/runs/` (section 5).

## 2. Architecture

```
UI (Quick default | Extended) ──POST /benchmarks/runs {preset}──► validate_request
   preset → fixed dataset retrieval_2026-10-12, fixed question_ids, systems (bm25, dense, hybrid),
            trials=1, rewrite=off, top-k=10 — the client cannot override them
background task _execute:
   load corpus (cached) → build_systems(allowed=APP_SYSTEMS) → warm_up (not timed)
   → run_benchmark([_Guarded(bm25), _Guarded(dense), _Guarded(hybrid)], same questions)
   → per retrieval: rank list, latency (perf_counter around retrieve()), ok/failed count
   → status.json progress (done/total) after each retrieval → aggregate → CSV/JSON/report
UI polls GET /benchmarks/runs (1 s, off the event loop) → progress bar → results
```

The three systems:

| Label | Implementation |
|---|---|
| BM25 — Keyword Search | The existing `BM25System`. Keyword ranking only. |
| Semantic Search — Dense Retrieval | The existing `DenseSystem`: one query embedding, one vector search, top 10. No BM25, no fusion and no reranker. A test asserts this. |
| ChronoLegal — Hybrid Retrieval + Reranking | The existing `HybridSystem`: BM25 + dense candidates, fused with RRF and reranked by the cross-encoder. This is the production path, with query rewriting off. |

All three systems share:
- the questions, the corpus snapshot (fingerprint checked) and the labels;
- k = 10;
- the embedding and reranker models already loaded in the process, which are `lru_cache` singletons;
- the same timing method.

The query-embedding cache is disabled during runs, so dense and hybrid always embed for real.

## 3. The six Quick questions

All six come from the frozen 30-question set `retrieval_2026-10-12`.

| ID | Type | Relevant passages | Why it is included |
|---|---|---|---|
| ak02 | Short factual, judgment A | 1 | An easy single-answer lookup. All systems should find it. |
| ak07 | Multi-passage, judgment A | 5 | Recall across several passages. |
| ak12 | Hard, judgment A | 2 | A question every system misses, kept in so the sample is not cherry-picked. |
| x01 | Cross-judgment | 6 | Spans both labelled judgments. |
| dk02 | Paraphrased/semantic, judgment D | 5 | Wording differs from the source, which is where dense retrieval should help. |
| dk11 | Procedural, judgment D | 3 | A mid-difficulty question. |

How the six were chosen:
- Stratified by judgment and by question type.
- dk16 and dk17 were excluded because a later-uploaded judgment (Rudul Sah) overlaps them and its passages are unlabelled.

How representative they are: on the earlier full run, these six scored as follows.

| System | Recall@10, six questions | MRR@10, six questions | Recall@10, all 30 | MRR@10, all 30 |
|---|---|---|---|---|
| BM25 | 0.55 | 0.64 | 0.53 | 0.62 |
| ChronoLegal | 0.62 | 0.83 | 0.67 | 0.84 |

The subset narrows ChronoLegal's recall lead rather than inflating it.

## 4. Measured results

All runs were inside the Docker backend with real models. Rankings are deterministic, and the scores were identical across the three Quick runs.

### Quick (6 questions × 3 systems = 18 retrievals; demonstration sample)

| System | Recall@10 | MRR@10 | Hit@10 | Mean latency | Median latency | OK / failed |
|---|---|---|---|---|---|---|
| BM25 — Keyword Search | 0.550 | 0.639 | 5/6 | 6.4 ms | 6.2 ms | 6 / 0 |
| Semantic Search — Dense Retrieval | 0.528 | 0.542 | 5/6 | 126 ms | 125 ms | 6 / 0 |
| ChronoLegal — Hybrid + Reranking | **0.617** | **0.833** | 5/6 | 337 ms | 339 ms | 6 / 0 |

Per question (Recall@10 / rank of the first relevant passage):

| Question | BM25 | Semantic | ChronoLegal |
|---|---|---|---|
| ak02 | 1.00 / #1 | 1.00 / #1 | 1.00 / #1 |
| ak07 | 0.60 / #1 | 0.60 / #1 | 0.80 / #1 |
| ak12 | 0 / none | 0 / none | 0 / none |
| x01 | 0.83 / #1 | 0.50 / #2 | 0.83 / #1 (tie with BM25) |
| dk02 | 0.20 / #3 | 0.40 / #4 | 0.40 / #1 (tie with Semantic on recall) |
| dk11 | 0.67 / #2 | 0.67 / #2 | 0.67 / #1 |

On Recall@10, ChronoLegal is the sole best on 1 of 6 questions and ties on the other 5. Its clearer advantage is rank: it puts a relevant passage first on 5 of 6 questions.

BM25 is about 50× faster than ChronoLegal, and Semantic Search is about 2.7× faster.

### Extended (30 questions × 3 systems = 90 retrievals)

| System | Recall@10 | MRR@10 | Hit@10 | Mean latency | Median latency |
|---|---|---|---|---|---|
| BM25 | 0.527 | 0.617 | 23/30 | 6.6 ms | 6.8 ms |
| Semantic Search | 0.411 | 0.524 | 22/30 | 127 ms | 126 ms |
| ChronoLegal | **0.674** | **0.844** | **26/30** | 346 ms | 331 ms |

- On Recall@10, ChronoLegal is the sole best on 7 questions and ties on 23.
- The BM25 and ChronoLegal figures match the earlier full two-system run.
- No retrieval failed.

## 5. Runtime

Times are from start to finish of the run, measured in the container.

| Run | Time |
|---|---|
| **Quick, warm server** (the normal case: the server loads its models at startup) | **4.5 s** (warm-up 1.35 s) |
| Quick, cold process (including model load) | 9.8 s |
| Quick with the old blocking, uncached poll | 9.2 s, with ChronoLegal's mean latency inflated to 733 ms |
| Extended | 16.4 s |
| Old in-app run (30 questions × 2 systems × 3 trials) | 90–114 s |

### Root cause of the old 90–100 s
- **Volume of work:** 180 timed retrievals plus warm-up.
- **Event-loop stalls:** the page polled `GET /benchmarks/runs` every 1.5 s, and `list_runs()` ran synchronously on the event loop. It took about 2.4 s each time because `answer_quality()` re-globbed every eval summary for each run over the slow Windows bind mount.
- **The effect:** these stalls froze the benchmark thread. About half the questions got one roughly 2.5 s outlier, which explains a hybrid mean of 906 ms against a median of 319 ms.

### After the fix
- `list_runs()` runs in a worker thread and caches finished runs. With 39 runs it takes 1.2 s on the first call and about 0.35 s after that; the remaining cost is the bind-mount `stat`s.
- The remaining Quick bottleneck is genuine compute: the ChronoLegal cross-encoder rerank (about 150 ms per query) and query embedding (about 110 ms).

## 6. Tests performed

### Backend
`pytest tests/unit`: **1201 passed, 18 skipped**. This includes 11 new three-way tests covering:
- presets fix the questions, systems, trials and k;
- Extended uses all 30 questions;
- unknown presets and systems are rejected;
- the dataset file hash is unchanged;
- the held-out set is not a preset;
- metrics match values computed by hand;
- latency is measured the same way for every system;
- the dense baseline makes one vector search with no fusion and no rerank;
- a guarded failure is counted;
- the full `_execute` path updates the progress and retrieval counts;
- the list cache works;
- the endpoint does not block the event loop.

### Frontend
`vitest`: **389 passed** (54 files). `tsc --noEmit` and `eslint` are clean. The 8 new tests cover:
- Quick is the default and Start sends `{preset:"quick"}`;
- the labels are shown;
- progress comes from the server;
- the best values are bold, including a case where BM25 wins;
- ties are reported as ties;
- failures are flagged;
- misses are shown in the per-question table.

### Docker
- The image was rebuilt and all launcher checks passed.
- Quick and Extended both ran end-to-end in the container with real models.
- The corpus fingerprint was unchanged after the runs.

### HTTP
- `/benchmarks/config` returns 401 without a token.
- A non-admin user gets 403 on `/benchmarks/config` and on starting a run.

## 7. Limitations

- **Small sample.** Quick is a 6-question demonstration sample. There is no significance testing, and the UI says so. Even Extended (30 questions) is too small for strong claims.
- **One trial per system.** Latency figures are single-sample per question.
- **Query rewriting is off.** Production ChronoLegal uses LLM query rewriting, which these runs exclude. That keeps them fast, free and comparable.
- **Label coverage.** The labels (created by Claude, not by lawyers) cover 2 judgments, but the index now holds 5 judgments (1362 passages). Relevant passages in unlabelled judgments count as misses for every system.
- **Signed-in click-through not done.** No admin has clicked through the page in a browser yet. The test account is not an admin and benchmarks are admin-only. The API and UI were verified with tests, and the runs went through the same service code.
- **Four check runs were added** to `benchmark_results/runs/`: `20261209T154700Z-d47560`, `20261209T154718Z-51da19`, `20261209T154723Z-21bf44` and `20261209T154733Z-2ce2ab`. They can be deleted if not wanted.
- **Dark-mode contrast.** BM25's blue bar (#3a5ba0) gets a contrast warning in dark mode. Value labels and the table carry the numbers, so the bar colour isn't needed to read them.
