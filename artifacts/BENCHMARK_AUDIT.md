# ChronoLegal benchmark audit — 13 October 2026

Scope: the retrieval benchmark behind `/benchmarks`, its metric code, the latest
run, every weak question, an answer/citation-quality experiment, and controlled
retrieval experiments. Every number below comes from a saved run file and was
recomputed independently; nothing is estimated.

Status key used throughout: **Existing** = result that was already on disk
before this audit; **New** = measured during this audit; **Unverified** =
stated but not measured (none are reported as results).

---

## 1. The run the dashboard showed

| | Value |
|---|---|
| Run | `20261012T165022Z-f1aa0f` (16:50 UTC, started from the app) — **Existing** |
| Dataset | `chronolegal-retrieval-2026-10-12` **v1** — the *old* question set (sha256 `a37c1845…`), not the team's new questions |
| Questions / labels | 30 questions, 100 labelled relevant passages |
| Corpus | 1,311 passages, 4 judgments, fingerprint `9ceda622…`, unchanged during the run |
| Completion | all 30 questions completed in both systems (60/60 rows, no duplicates) |
| Code | the backend process started 20:43 local; `lexical_index.py` changed 21:56 and `runner.py` 21:31, so this run used the **pre-change** code (old whitespace tokenizer; the run config lacks `HYBRID_BM25_CANDIDATES` because the loaded runner predates it) |

| v1, run f1aa0f | Recall@5 | Recall@10 | MRR@10 | Hits@10 | Median | p95 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 0.4750 | 0.5461 | 0.6178 | 23/30 | 83.8 ms | 97.9 ms |
| ChronoLegal | 0.5828 | 0.6267 | 0.8111 | 26/30 | 432.5 ms | 754.7 ms |

Per question (Recall@10, then reciprocal rank): ChronoLegal better 12, BM25 better 0, tie 14 (7 of them both perfect), both missed 4.

**Verification:** an independent re-implementation (`benchmark_audit/tools/verify_run.py`) recomputed every per-question
metric from the saved relevant/ranked IDs, every aggregate, the outcome counts, and compared them with
`per_question.csv`, `aggregate_metrics.csv` and the live API that feeds the dashboard. All agree; the only
differences are display rounding (medians stored to 2 dp; percentage-point differences taken from 4-dp
aggregates, so they can differ from the exact value by ≤0.1 pp, e.g. 6.8 vs 6.75). A stage-by-stage re-run on a
read-only copy of the store reproduced the saved top-10 for all 30 questions exactly.

## 2. Metric audit — corrections

| # | Finding | Effect on existing results | Fix | Test |
|---|---|---|---|---|
| 1 | p95 used `round(p·(n−1))`, which equals the nearest-rank p95 for n = 30 but not for every n (n = 13 picked the 12th of 13 values; banker's rounding made it irregular) | none — every saved run has n = 30 | `runner._pct` is now the textbook nearest-rank percentile `ceil(p·n)`; empty input raises | `test_benchmark_audit.py` (n = 1…100, n = 13) |
| 2 | Dashboard outcome classifier treated a **missing** system result as recall 0 (`?? 0`): an incomplete question showed as "missed" or a loss; the conclusion tally then counted it as "equal" | none in saved runs (all complete) | new `incomplete` outcome; never counted as a win, tie or miss; shown only when present | `outcome.test.ts` |
| 3 | "Candidate generation" note printed a missing BM25 candidate recall as "0.0%" | none in saved runs | shows "not recorded" | — (render path) |
| 4 | Runs did not record which code produced them; a server started before a code change silently ran old code (this happened to run f1aa0f) | reproducibility only | `run_config.json → code`: sha256 of 8 retrieval source files, process start, `modified_after_process_start`, `code_matches_disk`; the dashboard warns when false | `test_benchmark_audit.py`, `answerQuality.test.tsx` |
| 5 | CLI runs saved the dataset path relative to the working directory, so a saved run could not find its dataset elsewhere | reproducibility only | absolute path | `test_benchmark_audit.py` |

Verified correct as implemented (now covered by regression tests): Recall@k with several relevant passages;
duplicate IDs count once at their best rank; relevant passages below the cutoff do not count; no relevant passage
retrieved → recall 0, RR 0, rank `None` (not 0); a question without labels is rejected; an empty ranked list scores 0;
a failed query fails the whole run (never silently dropped); aggregates average every question including misses.

## 3. Question-level failure diagnosis

Per question and per labelled passage: in BM25's top 10? in the dense candidates? in the lexical (BM25)
candidates? in the fused pool? in the reranked top 10 (and at which rerank rank)? Classes: candidate generation
(a labelled passage never reached the pool), ranking (pooled but outside the top 10, or first relevant rank > 3),
query rewrite (replaying the saved LLM rewrite changes Recall@10). Full tables:
`artifacts/benchmark_audit/diagnosis_*.md` (+ JSON and stage traces).

**v1 (run f1aa0f, old code):** of 100 labelled passages, 63 reached the pool (41 via dense, 55 via lexical),
62 ended in the top 10, and **none of the 37 that never reached the pool were in BM25's top 10 either**.
21 weak questions: candidate generation 20, ranking 1 (x01: pooled, reranked #11), rewrite-sensitive 5
(replay helps ak04, dk01, dk03, dk09; hurts dk10).

Both-missed questions (no relevant passage in either top 10):

| Q | What happened | Class |
|---|---|---|
| ak10 consequences for officers | answer passage (#48: departmental action + contempt) never pooled; vocabulary differs from the question | candidate generation |
| ak12 final outcome of the appeal | #51 ("we allow this appeal") never pooled and never names the case | candidate generation |
| dk01 how the case reached the Court | #1–#4 never pooled; top hit is #6 (Ashok Johri letter, also part of the case history) | candidate generation; **label review** |
| dk07 Shyamsunder Trivedi outcome | #83–#85 never pooled; ChronoLegal retrieves the case's earlier history (#73) | candidate generation |

**v2 (team questions, current code, `exp_A_end_to_end_no_rewrite`):** of 204 labelled passages, 95 reached the
pool (57 dense, 77 lexical), 88 ended in the top 10. 22 weak questions: candidate generation 21, ranking 9,
rewrite-sensitive 7. BM25 better on 2:

| Q | Evidence | Class |
|---|---|---|
| rc05 (majority on one-person-one-vote) | 13/15 labels never pooled; BM25's top 10 has 3 of them; #602 pooled but reranked outside top 10 | candidate generation + ranking |
| rc09 (Nepali-origin reservation) | 11/14 never pooled; BM25 finds 1; #120 pooled, reranked #16 | candidate generation + ranking |

ak14 (tie): both systems find both labelled passages, first at rank 2 — not a failure. The R.C. Poudyal
questions carry most ranking failures: the same content is restated in the headnote and three opinions, so
many labels compete for ten slots (rc01's Recall@10 cannot exceed 10/27 = 0.37).

**Flagged for human review (labels unchanged):** v1 ak10 #47 (relevant only through the boundary rule);
v1 ak12 #50 (mostly about forwarding copies of the judgment); v1 dk01 — unlabelled #6 may be relevant;
v2 rc01, rc05–rc07, rc09 — labels include restatements across opinions, which caps recall; all v2 labels
are AI-assigned and not yet human-reviewed. Prakash Singh (105 passages) was added after the v1 labels
were written; none of its passages are labelled for v1.

## 4. Answer and citation quality — **New, AI-graded, human review pending**

Protocol (all files in `benchmark_results/retrieval_2026-10-12_v2/answer_eval/`):
* Sample fixed before generation: first three questions of each judgment (ps01–03, rc01–03, ak13–15, dk18–20), 12 questions, 24 answers.
* Evidence: the top 5 passages each system ranked in `exp_A_end_to_end_no_rewrite` (same corpus, same questions).
* Generation: the production path (RAGPipeline.run context format, `LEGAL_QA_SYSTEM`/`LEGAL_QA_USER`, `generate_text`, citation stripping), Groq `openai/gpt-oss-20b`, temperature 0, same settings for both systems. Production's rerank-score abstention gate was recorded, not applied (it would have refused ChronoLegal's ps01).
* Answer key (`answer_keys.json`): key points with verbatim source quotes, written from the labelled passages without seeing any answer.
* Grading (`grades_blind.json`): answers shown as A/B in a fixed random order; the grader never saw `mapping.json`. Correctness against the key; each `[N]` citation checked against passage N; each material claim checked against the answer's own evidence. Abstentions stay in every denominator.
* Results were recomputed from the per-answer records (`summary.json`, `per_question.csv`); the grader's prose totals contained arithmetic slips and were not used.

| 12 questions | From BM25 evidence | From ChronoLegal evidence |
|---|---:|---:|
| Correct | 2 | 2 |
| Partially correct | 2 | 6 |
| Incorrect | 5 | 2 |
| Abstained | 3 | 2 |
| Required key points covered | 20 / 55 (36%) | 23 / 55 (42%) |
| Citations supported | 10 / 22 (45%) | 16 / 30 (53%) |
| Citations unsupported | 6 | 1 |
| Claims supported by own evidence | 26 / 42 (62%) | 34 / 47 (72%) |

Reading: equal on fully correct answers; ChronoLegal's evidence produced fewer wrong answers, fewer unsupported
citations and more faithful claims. **Both are weak**: 2 of 12 fully correct each. Generation is a bottleneck of its
own — both systems abstained on rc03 and dk18 although their evidence held 2–4 labelled passages, and
several answers misattribute judges or invent reasons (examples in `grades_blind.json`). With 12 questions,
differences of one or two answers are within noise; no significance is claimed. The prompts were changed after
generation by another session (hashes in `generations.json`); the results describe the earlier prompts.

## 5. Controlled retrieval experiments

One factor at a time, same corpus/questions/labels/cutoffs, BM25 unchanged, official runner on a read-only
copy of the store (fingerprint `9ceda622…`, unchanged). v1 experiments used a label-blind tuning/held-out split
(16/14); **v2 is an independent question set labelled after the v1 choices were made**, so it is a fresh
held-out test. Latency is single-pass unless stated (±40 % run-to-run).

| v2 (team questions) — **New** | R@5 | R@10 | MRR@10 | Candidate recall | Median | p95 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 0.420 | 0.480 | 0.776 | 1.000 (all 1,311) | 55 ms | 69 ms |
| ChronoLegal, old whitespace tokenizer | 0.481 | 0.573 | 0.846 | 0.619 | 449 ms | 645 ms |
| **ChronoLegal, current code (adopted tokenizer)** | **0.495** | **0.627** | 0.844 | 0.649 | 418 ms | 634 ms |
| ChronoLegal, 18 dense candidates | 0.493 | 0.606 | 0.844 | 0.676 | 583 ms | 783 ms |
| ChronoLegal, LLM query rewrite | 0.483 | 0.595 | 0.798 | 0.682 | 1,490 ms | 2,445 ms |

* **Tokenizer fix (adopted earlier on v1):** v1 +5.2 pp R@10 (tuning +3.2, held-out +7.7, no question worse);
  v2 +5.45 pp R@10 (0.573 → 0.627), MRR unchanged (0.846 → 0.844). Repeated on independent questions → kept.
* **Larger dense pool:** raises candidate recall (0.649 → 0.676) but final R@10 falls (0.627 → 0.606) and
  latency rises 40 %: extra candidates displace labelled passages in reranking. Not adopted (v1 also showed
  no held-out gain at 18 vs 24).
* **Rewritten vs original query:** v1 held-out MRR 0.857 → 0.768, v2 R@10 0.627 → 0.595, MRR 0.844 → 0.798,
  3.6× latency. Rewrite stays off.
* **RRF:** with reranking on, RRF k has no effect (identical top 10 on 30/30 v1 questions); it matters only without reranking.
* **Reranking:** v1 R@10 0.557 → 0.627 and MRR 0.661 → 0.811 (off → on); essential.
* **Latency by stage (v1, production config, 30 uncached questions):** rerank median 348 ms of 448 ms total;
  dense retrieval 76 ms; lexical candidates 8 ms; fusion 2 ms. Reranking cost scales with pool size.

No further retrieval change met the bar (repeatable gain, acceptable latency). The remaining gap is candidate
generation: most missed passages share few words with the question and are also missed by BM25.

## 6. Dashboard changes

* "What was measured": retrieval quality, latency, answer quality and citation quality, each with an honest
  status (`Evaluated` / `Pending evaluation` / `Insufficient data` (< 5 questions) / `Failed`), sample size and protocol.
* Answer and citation quality section: real per-system results with status, sample and limitations when an
  evaluation is linked to the selected run (`answer_quality` in `GET /benchmarks/runs/{id}`, linked only to the exact
  retrieval run it used); otherwise "Pending evaluation" — never a score.
* Side-by-side table and headline: answer/citation rows from measured data or their status; better value from the numbers.
* Conclusion: answer-quality wins **and** losses derived from data; untested items stated per run; never a hardcoded winner.
* Code-version note: warns when a run's server had started before a retrieval file changed.

## 7. Tests and checks

| Check | Result |
|---|---|
| Backend `tests/unit` (network blocked; fixtures inspected — DB fixtures refuse without an explicit test-DB opt-in; benchmark tests use temp dirs and fakes) | 496 passed, 18 skipped |
| New backend tests | `tests/unit/test_benchmark_audit.py` (percentile, metric edge cases, failed query, aggregation, code record, absolute dataset path, answer-quality linking/pending/failed) |
| Frontend vitest | 108 passed (new: `outcome.test.ts`, `answerQuality.test.tsx`; updated wording in two existing tests) |
| Lint / type-check / build | clean |
| Saved artifacts vs dashboard API | agree for run f1aa0f and all four v2 runs (rounding only) |

## 8. Limitations and unverified items

* **Not live yet:** the running backend (started 20:43) predates the new `answer_quality` field and code record;
  the dashboard shows answer quality as "Pending evaluation" until the backend is restarted (not done — out of scope).
  The new frontend works with both.
* The main v2 run (`exp_A_end_to_end_no_rewrite`) was produced just before the code record existed, so it shows
  "code not recorded"; runs after it record their code.
* Small datasets: 30 questions each; answer evaluation 12 questions. No statistical significance is claimed.
* All relevance labels, answer keys and answer grades are AI-produced; human review is pending for all of them.
* Latency figures are single runs on one machine (except the interleaved rounds in experiment C); expect ±40 %.
* v1 labels do not cover Prakash Singh; any relevant Prakash Singh passage counts as a miss for v1.
* Answer-quality results describe the generation prompts before another session's 22:5x change.
