# Additional benchmark suites — ChronoLegal

Date: 26 October 2026 · Machine: AMD Zen 3 laptop (12 logical CPUs, 6 torch threads, mains power) ·
Corpus: 1,362 passages in 5 judgments (sha256 `b4846be26205…`, unchanged during every run) ·
Code: git `4358775` plus uncommitted work (every run records file hashes; `code_matches_disk: true`).

This report covers the three suites added to the existing benchmark system. Every number below comes from
a run whose ID is given, and every run's files (`results.json`, `run_config.json`, `per_question.csv`,
`aggregate_metrics.csv`, `report.md`) are in `benchmark_results/suites/<suite>/<run id>/`. This is a
research evaluation of retrieval and answer generation; it is not legal advice and makes no claim about
any other product.

## 1. Implemented suites

| Suite | What it compares | Status |
|---|---|---|
| Retrieval ablation | A BM25 only · B dense LegalBERT only · C hybrid candidates + RRF fusion, no rerank · D full ChronoLegal | Implemented and run (v2 and v1) |
| Legal answer quality | Same LLM, prompts and settings answering from BM25's top 5 passages vs ChronoLegal's | Implemented and run (v2), automated judge only; human review pending |
| Efficiency and robustness | Quality and latency by query category, at the two corpus scopes production uses; errors, timeouts, cold start; refusal gate on unsupported questions | Implemented and run (v2) |

All three appear as tabs on `/benchmarks` (Main comparison · Retrieval ablation · Legal answer quality ·
Efficiency & robustness). Each tab has a Run button (administrators only, as for the main benchmark),
live progress and cancel, the result view, a "Where ChronoLegal wins" summary generated from the run,
the full comparison including losses and latency, the run record, and downloads (JSON, CSV, Markdown).
The main comparison is unchanged, and no existing benchmark history was modified.

## 2. Files created or changed

Backend (new):
- `backend/benchmarks/suites/ablation.py` — configurations B and C built from production methods
  (`embedder.similarity_search` + `SearchService._merge_candidates`; `RAGPipeline._retrieve_candidates`
  + `_fuse_results`); A and D are the existing `BM25System` and `HybridSystem`.
- `backend/benchmarks/suites/stats.py` — nDCG@10, paired bootstrap intervals, verdicts, Cohen's κ.
- `backend/benchmarks/suites/categories.py` — rule-based query categories and the unsupported-question checks.
- `backend/benchmarks/suites/answers.py` — production-prompt generation, refusal and citation checks,
  the optional automated judge, the blinded review packet and human-grade import.
- `backend/benchmarks/suites/robustness.py` — error/timeout guard, judgment-level scope, cold start.
- `backend/app/services/benchmark_suites.py` — runs, storage, run lock, reports, "wins".
- `backend/app/api/v1/endpoints/benchmark_suites.py` — `/api/v1/benchmark-suites/...` endpoints.
- `backend/scripts/run_benchmark_suite.py` — runs a suite from the command line through the same service.
- `backend/tests/unit/test_benchmark_suites.py` — 33 isolated tests.

Backend (changed): `backend/app/api/v1/router.py` (registers the new router; one import, one line).

Frontend (new): `frontend/src/features/benchmarkSuites/` — `api.ts`, `common.tsx`, `SuiteSection.tsx`,
`AblationView.tsx`, `AnswerQualityView.tsx`, `RobustnessView.tsx`, `Tabs.tsx`, `Suites.test.tsx`.
Frontend (changed): `frontend/src/pages/BenchmarksPage.tsx` (tab bar; the existing content is the first tab).

Data (new): `benchmark_results/retrieval_2026-10-12_v2/dataset/unsupported_questions.json`,
`benchmark_results/retrieval_2026-10-12_v2/dataset/categories.json`,
`benchmark_results/retrieval_2026-10-12/dataset/categories.json`. No relevance label was added or changed.

## 3. Dataset and relevance-label provenance

| Dataset | Questions | Labels | Notes |
|---|---|---|---|
| `retrieval_2026-10-12_v2` (sha256 `8841c8f5…`) — **primary** | 30, written by the ChronoLegal team over 4 judgments | Assigned by Claude (AI assistant) reading every passage, with a verbatim quote per label checked against the passage (`labels_audit.csv`) | **Not reviewed by a person.** Not used for any tuning I know of. |
| `retrieval_2026-10-12` v1 (sha256 `a37c1845…`) — main comparison's set | 30 | Assigned by Claude when the corpus had 2 judgments (238 passages) | **Not reviewed by a person.** Passages of the 3 judgments added later were never checked for relevance to v1 questions. **v1 was used for tuning**: today's pool-size change (`TOP_K_RETRIEVAL` 12→6, `HYBRID_BM25_CANDIDATES` 12→10, by the latency work in `RETRIEVAL_LATENCY_OPTIMIZATION_REPORT.md`) was checked against v1 quality, and the earlier tokenizer change was evaluated on it. v1 results are therefore not an independent test. |
| Unsupported questions (8, `un01`–`un08`) | 8 | No labels (nothing in the corpus answers them) | Written by Claude today; every subject post-dates the newest judgment (2014). Each run checks that none of each question's distinctive terms occurs in the corpus; all 8 passed. Not reviewed by a person. |

Because no label has been reviewed by a person, every result here is provisional.

## 4. Protocol and controls

- **Same everything except the configuration.** All configurations see the same questions, corpus
  snapshot (fingerprint checked before and after each run; a change fails the run), labels and metric
  code. Settings at run time: `TOP_K_RETRIEVAL=6`, `HYBRID_BM25_CANDIDATES=10`, `TOP_K_RETRIEVAL_SCOPED=200`,
  `TOP_K_RERANKED=5`, `SIMILARITY_THRESHOLD=0.6`, LegalBERT (local copy of `nlpaueb/legal-bert-base-uncased`),
  reranker `cross-encoder/ms-marco-MiniLM-L-6-v2`. Query rewriting off (as in the main comparison).
- **Ablation, intentional differences.** B (dense only) asks the vector store for max(10, `TOP_K_RETRIEVAL`)
  = 10 passages so @10 metrics exist; production never shows a dense-only list. C and D use the production
  candidate pool unchanged (mean 13.7–13.8 passages), so their @10 metrics count what the pool holds.
  A is the main comparison's BM25 (whole corpus, whitespace tokens).
- **Latency.** Retrieval only, measured in a separate process from the web server (same machine), after
  untimed warm-up (index builds plus 3 generic queries not in any dataset); 3 trials per question with the
  system order alternated; query-vector cache off; median and nearest-rank p95 over all 90 timed queries
  per system. Cold start is measured separately (first query of a fresh pipeline after clearing the
  lexical index; model weights were already loaded).
- **Uncertainty.** Differences are paired by question; 95% percentile bootstrap intervals (10,000
  resamples, fixed seed). A "clear" win or loss needs the whole interval on one side of zero **and** at
  least 10 paired questions; otherwise the result is "no clear difference" or "too few questions".
  This rule was fixed before any suite run (and tightened before any run, when a unit test showed a
  one-question interval could otherwise count as a win).
- **Categories** were assigned by fixed rules (`categories.py`, rules v1) from the question text and its
  labels only, written to `categories.json` with a hash before any suite run (v2 at 12:24 UTC; the first
  suite run started 12:24:36 UTC), and never edited. Keyword-heavy vs paraphrased is a median split of the
  share of the question's content words found in its labelled passages; "legal principle" is a regex on the
  question; "needs several passages" is 6 or more labelled passages.
- **Corpus sizes.** Production has two scopes, and both were measured with the production code path: the
  question's own judgment (the case-scoped chat path) and the whole collection. Intermediate sizes would
  need a vector-store filter production never uses, so they were not built. With 5 judgments this range is
  too small for scaling conclusions; none are drawn.
- **Nothing was tuned on these results.** No threshold, label, metric or category was changed after a
  suite run.

## 5. Results

### 5.1 Retrieval ablation

**v2 (primary) — run `20261026T122436Z-8dc5aa`**, 30 questions × 3 trials:

| Configuration | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Candidate recall | Pool | Median ms | p95 ms | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A · BM25 only | 0.420 | 0.486 | 0.776 | 0.524 | 1.000 | 1,362 | **7.6** | **12.5** | 0 |
| B · Dense only | 0.314 | 0.413 | 0.500 | 0.371 | 0.413 | 10 | 59.0 | 77.8 | 0 |
| C · Hybrid + fusion, no rerank | 0.375 | 0.540 | 0.610 | 0.485 | 0.609 | 13.8 | 70.3 | 86.5 | 0 |
| D · Full ChronoLegal | **0.476** | **0.604** | **0.844** | **0.626** | 0.609 | 13.8 | 290.1 | 414.7 | 0 |

D minus each configuration (paired, 95% interval):

| vs | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Median latency |
|---|---|---|---|---|---|
| A BM25 | +0.056 [−0.014, +0.124] no clear difference | **+0.119 [+0.055, +0.187] clearly better** | +0.068 [−0.001, +0.155] no clear difference | **+0.103 [+0.040, +0.168] clearly better** | +297 ms [+278, +320] clearly slower |
| B Dense | **+0.162 [+0.058, +0.273]** | **+0.192 [+0.090, +0.302]** | **+0.344 [+0.189, +0.494]** | **+0.255 [+0.153, +0.363]** | +245 ms slower |
| C Fusion | **+0.101 [+0.013, +0.195]** | **+0.064 [+0.023, +0.115]** | **+0.234 [+0.125, +0.345]** | **+0.141 [+0.082, +0.203]** | +236 ms slower |

**v1 (main comparison's set; used for tuning) — run `20261026T122627Z-3a75d6`.** BM25 0.481 / 0.527 / 0.617
(Recall@5 / Recall@10 / MRR@10), full ChronoLegal 0.629 / 0.674 / 0.811 — identical to the main comparison
and the latency report, which confirms the new harness measures the same thing. D vs A: Recall@5 +0.148,
Recall@10 +0.147, MRR@10 +0.194, nDCG@10 +0.192, all clearly better; median latency 245.6 vs 5.7 ms.
D vs C: clearly better on Recall@5, MRR@10 and nDCG@10; Recall@10 +0.059 [−0.004, +0.126] no clear difference.

What the stages contribute (v2):
- **Dense retrieval alone is the weakest configuration** on every quality measure: its 10 passages
  contain only 41% of the labelled passages.
- **Adding BM25 candidates and fusion (C)** raises candidate recall to 61% and Recall@10 to 0.540, but
  its ranking is worse than BM25 alone on MRR@10 (0.610 vs 0.776).
- **The cross-encoder rerank (C → D) is what makes ChronoLegal win**: same candidates, MRR@10 +0.234,
  nDCG@10 +0.141. It also costs most of the time (about 220 ms of D's 290 ms median).
- **BM25 keeps two strengths**: it is about 40× faster, and because it scores the whole corpus its
  candidate recall is 100%. Full ChronoLegal's ceiling is its 61% candidate recall — about 4 in 10
  labelled passages never reach its reranker.

By category (v2, nDCG@10; n in brackets): keyword-heavy [14] A 0.553 · B 0.356 · C 0.487 · D 0.638;
paraphrased [16] A 0.498 · B 0.385 · C 0.483 · D 0.616; legal principle [5] A 0.695 · D 0.699;
needs several passages [12] A 0.319 · B 0.209 · C 0.276 · D 0.381. D leads in every category, by the
most on paraphrased questions (+0.118) and least on legal-principle questions (+0.004, 5 questions).
Per-category differences are not tested separately (small groups).

### 5.2 Efficiency and robustness — run `20261026T122738Z-0a7407` (v2, 30 questions × 3 trials)

| Scope | System | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Median ms | p95 ms | Errors / timeouts |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Whole collection (1,362 passages) | BM25 | 0.420 | 0.486 | 0.776 | 0.524 | 7.1 | 10.6 | 0 / 0 of 90 |
| | ChronoLegal | 0.476 | 0.604 | 0.844 | 0.626 | 264.8 | 399.1 | 0 / 0 of 90 |
| One judgment (case-scoped, ~372 passages) | BM25 | 0.450 | 0.533 | 0.733 | 0.539 | 1.2 | 7.7 | 0 / 0 of 90 |
| | ChronoLegal | 0.505 | 0.629 | 0.843 | 0.646 | **2,815** | **3,793** | 0 / 0 of 90 |

- Whole collection: ChronoLegal clearly better on Recall@10 and nDCG@10; Recall@5 and MRR@10 no clear
  difference; clearly slower (+276 ms).
- One judgment: ChronoLegal clearly better on Recall@10 (+0.096), MRR@10 (+0.110) and nDCG@10 (+0.107);
  Recall@5 no clear difference; **clearly slower by about 2.3 s**. This is the case-scoped chat path, which
  reranks up to `TOP_K_RETRIEVAL_SCOPED=200` passages of the judgment on purpose (an earlier recall fix).
  It is the largest latency cost found and worth a product decision.
- By category (whole collection, Recall@10 BM25 → ChronoLegal): keyword-heavy 0.512 → 0.604, paraphrased
  0.463 → 0.605, legal principle 0.683 → 0.730, several passages 0.260 → 0.296. Both systems are weakest
  on questions whose answer is spread over many passages.
- Cold start: BM25 36 ms; ChronoLegal 9.3 s (mostly building the lexical index).
- Unsupported questions: ChronoLegal's evidence gate refused **6 of 8**. It let through un03 (Section 377,
  best rerank score 0.869) and un05 (adultery, 0.616). Whether the LLM then declines is measured in 5.3.
- End-to-end latency (retrieval + answer) is measured in the answer-quality suite (5.3).

### 5.3 Legal answer quality

**Run `20261026T123345Z-5372f1`** (v2: 30 answerable + 8 unsupported questions; 76 answers, 0 failed).
Generation: Groq `openai/gpt-oss-20b`, temperature 0.1, max 2,048 tokens, production prompts
(`LEGAL_QA_SYSTEM` sha256 `57a4b5a1b3ee042d`), top 5 passages for both systems, no history. ChronoLegal keeps
its production evidence gate; BM25 has none. Automated judge: Groq `openai/gpt-oss-120b`, rubric v1, system
names withheld, answers judged one at a time in a fixed shuffled order, graded against the labelled
passages. **The judge is an LLM, not ground truth, and no person has graded these answers yet.**

| Measure | BM25 evidence | ChronoLegal evidence |
|---|---:|---:|
| Refuses unsupported questions (8) | 8 / 8 | 8 / 8 |
| Refuses answerable questions (30) — lower is better | 5 (17%) | 6 (20%) |
| Invalid citation markers | 0% | 0% |
| Answers with no citation | 0% | 8% (2 of 24) |
| Cited passages that are labelled relevant (lower bound) | 71% | 65% |
| Judge: correct (refusals count as not correct) | 43% (13/30) | 40% (12/30) |
| Judge: correct or partly correct | 70% | 70% |
| Judge: completeness (mean) | 0.58 | 0.65 |
| Judge: citations that support their claim | 78% | 75% |
| Judge: claims supported by the evidence | 82% | 84% |
| End-to-end latency, median / p95 | 11.8 s / 15.9 s | 11.6 s / 14.0 s |

Paired comparisons (ChronoLegal − BM25): correct −0.03 [−0.23, +0.17], completeness +0.07 [−0.07, +0.21],
answers supported questions −0.03 [−0.17, +0.07] — **no clear difference on any answer-quality measure**.
Refusal of unsupported questions: identical (8/8 each; too few questions for a verdict).

What this shows:
- ChronoLegal's clear retrieval advantage (5.1) **did not turn into a measurable answer-quality advantage**
  in this sample. Both systems give the LLM five passages, and BM25's top five are often good enough; the
  differences between the systems are within noise for 30 questions.
- The LLM declined both unsupported questions that ChronoLegal's evidence gate let through (un03, un05),
  so neither system answered an unsupported question.
- ChronoLegal's gate refused 6 answerable questions (ps01, ps08, rc03, rc07, rc08, dk18). BM25's answers
  declined 5 (ps01, ps07, rc03, rc08, dk18), mostly the same questions, so those failures are largely
  shared and come from the questions or the corpus, not the gate alone.
- End-to-end latency is dominated by generation (~11.8 s median for both); the ~0.3 s retrieval difference
  is not visible at this scale.
- Human review: the run has a blinded review packet (`review_packet.csv`) and template; agreement with the
  automated judge will be computed when grades are uploaded. Until then these are AI judgments only.

## 6. Quality versus latency

- ChronoLegal's clear quality wins over BM25 come from the cross-encoder rerank, and the rerank is also
  where its time goes: about 290 ms median against BM25's 8 ms over the whole collection, and about 2.8 s
  against 1 ms within one judgment.
- The cheaper hybrid without rerank (C, 70 ms) is not a good compromise: it is worse than BM25 at ranking
  the first relevant passage (MRR@10 0.610 vs 0.776).
- End to end, generation dominates (about 11.8 s median for both systems), so ChronoLegal's 0.3 s extra
  retrieval is not noticeable in answers; but in this sample its better retrieval did not produce
  measurably better answers either.
- The 2.8 s case-scoped retrieval is a real cost for "Research in Chat" and should be reviewed (for
  example a smaller scoped pool, checked on a held-out question set before adoption).

## Where ChronoLegal wins (clear, measured)

- Retrieval, v2: Recall@10 +0.119 and nDCG@10 +0.103 over BM25 (whole collection, 30 questions);
  within one judgment also MRR@10 +0.110. Over dense-only and hybrid-without-rerank: all four quality
  measures.
- Retrieval, v1 (tuned on; not independent): all four quality measures over BM25.
- Not a win: Recall@5 and MRR@10 on v2 (whole collection), every answer-quality measure, and every
  latency measure (BM25 is far faster).

## 7. Tests

- New: `backend/tests/unit/test_benchmark_suites.py`, 33 tests. They cover nDCG; paired bootstrap
  reproducibility and verdicts (including the 10-question minimum); Cohen's κ; each new retrieval
  configuration against fakes (dense only uses production dense search with ≥10 results and no rerank, and
  respects case scope; hybrid without rerank is candidates + RRF with no reranker call; four configurations
  in A–D order); category rules and their dataset tie; the unsupported-question absent-term check; citation
  checks; judge-output validation; rate-limit retries; production-prompt generation and citation clean-up;
  failures kept in denominators; human-grade validation and agreement; the timeout/error guard;
  judgment-level scoping; path traversal; the one-run-at-a-time lock; interrupted runs; paired comparisons
  (latency loss reported); request validation; result round-trip and the blind key never being downloadable;
  the review packet hiding system identity; report provenance; authorization (start, cancel and grade
  upload need run permission; viewing does not).
- New: `frontend/src/features/benchmarkSuites/Suites.test.tsx`, 5 tests: no numbers before a run exists;
  winners and losses (latency) shown with intervals; failed runs shown as failed with no results; the
  answer-quality judge disclaimer and pending human review; tabs kept in the URL.
- Writing the tests found two real flaws, both fixed before any suite run: a median-split tie put every
  tied question in one category, and a one-question bootstrap interval could count as a "clear" win
  (hence the 10-question minimum).
- Full safe suites after all changes: backend `pytest tests/unit` **577 passed, 18 skipped**; frontend
  vitest **175/175**; `tsc --noEmit` clean; ESLint clean. The unsafe root-level suite was not run. A
  production frontend build of the same tree, run by the other session during its pre-demo verification
  (`VITE_API_URL=http://localhost:8000 npx vite build` into a scratch directory), succeeded in 14.6 s with
  only the existing >500 kB chunk-size warning; `frontend/dist` was not touched.

## 8. Blocked or incomplete

- **Human review**: none yet. Labels, unsupported questions and (if run) automated judgments are all AI
  output. The answer-quality tab has a blinded review packet, a grading template and an upload; agreement
  with the automated judge (Cohen's κ) is computed once grades exist.
- **Corpus scaling**: only two production scopes exist with 5 judgments; no scaling claim is made.
- **Statistical power**: 30 questions per set; several differences remain "no clear difference".
- **v1 tuning**: v1 results are not independent (section 3).
- **Web server**: the runs above were executed in a separate process through the same service code. The
  backend on port 8000 has since been restarted (by the other session, with the user's approval) and serves
  the new API: all four runs are listed, and the v2 ablation returns its two clear wins.

## 9. Manual steps to validate the dashboard

1. Reload the browser page; the backend already serves the new API (no restart needed now).
2. Open `/benchmarks`; the Main comparison tab should look as before.
3. Open **Retrieval ablation**: pick run `20261026T122436Z-8dc5aa` (v2) or `20261026T122627Z-3a75d6` (v1);
   check the four-way table, the "best" marks, the quality-versus-latency chart (and its table toggle),
   the paired comparisons (latency shown as clearly slower), the category table and per-question list.
4. Open **Efficiency & robustness**: run `20261026T122738Z-0a7407`; check both scopes, error counts,
   cold start and the unsupported-question line.
5. Open **Legal answer quality**: check the judge disclaimer, the measures table and the human-review panel.
6. As a non-admin user, confirm there is no Run button. As an admin, start a short ablation (1 trial) and
   watch progress update without blocking the page.
7. Download `results.json` and `report.md` from a run and compare a few numbers with this report.
