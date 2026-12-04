# Evaluation Report — Temporal & Evidence-Grounded ChronoLegal

Final results: `benchmark_results/research_2026-12-01_final/` (`RESULTS.md`, JSON per evaluation, charts),
The retrieval, temporal and verification results come from commit `5cc1d22`. The end-to-end ablation (§5) is from
commit `3df5b01`, run on 2026-12-02. Each file records its commit in `provenance`.
Earlier runs are kept unchanged in `benchmark_results/research_2026-12-01/` for comparison.

> **Provenance caveat (found 2026-12-02).** The `git_dirty` flag, and the `+dirty` suffix on the ablation commit,
> are unreliable when the scripts run from `backend/`, which is the documented way. The scripts check the
> repo-root-relative paths `backend/app` and `backend/benchmarks`. From `backend/` these resolve to
> `backend/backend/...`, so git reports nothing and the flag is always `false`. A "clean tree" recorded in
> `provenance` is therefore not evidence of a clean tree. For the 2026-12-02 ablation the tree was **not** clean.
> It had uncommitted DATABASE_SSL changes in `backend/app/core/{config,database}.py`. Those only add an optional
> database-TLS setting, the run never connects to PostgreSQL, and the default leaves the engine unchanged, so
> they do not affect the measured pipeline. The bug in `_code_commit` / `_provenance` is not yet fixed.

## 0. Status of every result

| Result | Gold labels | Status |
|---|---|---|
| Retrieval baselines | AI-assigned relevance labels (earlier project work) | **Preliminary** — not human-validated |
| Event extraction / relations / temporal QA, development set (3 judgments) | AI-drafted; the system was developed and fixed on these documents | **Preliminary, optimistic** |
| Event extraction / temporal QA, **held-out** (Hussainara Khatoon) | AI-drafted *before* the extractor's output on it was seen | **Preliminary** — the most honest generalisation estimate available, but tiny (6 events, 6 questions) |
| Synthetic judgments | By construction | Logic/consistency test only, not an accuracy estimate |
| Claim verification (39 claims) | AI-written perturbations | **Preliminary** |
| End-to-end ablation (18 questions) | AI-drafted expected facts | **Preliminary**: final run complete, 18/18 (2026-12-02, §5) |

**No result in this report is human-validated.** `reviewed_by` is null in every gold file.

A human-review package for all 166 labels (with the supporting passage text and correct / incorrect /
uncertain columns) is in `benchmark_results/human_review_2026-12-01/`; see its README. Results stay
preliminary until a reviewer completes it and `review-import` records the verdicts.

## 1. Label audit and data leakage

`python scripts/run_research_eval.py audit` checks every label against the judgment text. It checks
that quotes exist in the stated passage, that dates are stated, that QA answers follow from the gold events,
that day counts are arithmetically correct, that supported claims' facts are present and perturbed facts absent,
and that expected facts occur in the judgment.

* Found and corrected (logged in each file's `changelog`):
  * **R9**: the quote was abbreviated with "…" (label unchanged).
  * **tq19**: the answer set was too narrow. The judgment says the Special Leave Petition was brought *because* bail was refused, so the later Supreme Court steps also follow. The system scores 0 under both versions.
* Audit after the corrections: **0 mechanical issues**.
* Judgement calls a reviewer must confirm:
  * case-number years used as filing dates (R2, D2, A1, A2);
  * an adjourned-to hearing counted as an event (R16, H6);
  * "Leave granted" treated as an appeal (A4);
  * several newspaper dates collapsed into one month (D4, H4).
* Held-out annotation omission found after scoring: "Writ Petition No. 57 of 1979" is an event under the guidelines but was not annotated. Scores are reported as annotated, with the corrected value alongside.

**Leakage and bias (not removable without new, human-labelled data):**
1. The same AI wrote the system and the gold labels, and had seen extractor output on the development judgments.
2. Extractor and reasoning fixes were made after failure analysis on the development judgments.
3. Derived-claim verification was designed after seeing the ablation failure on question t4.
4. Claim perturbations were written by the verifier's author. Thresholds were fixed beforehand.
5. The synthetic templates were written by the rules' author.
6. The ablation questions overlap the development documents.

Only the Hussainara result is free of leakage 1 and 2.

**Reproducibility:**
* Every output records the git commit, dirty flag, Python and package versions, model ids, LLM temperature and the synthetic seed. The dirty flag is unreliable; see the caveat at the top.
* The ablation records **no LLM seed**. Generation uses temperature 0.1 with no seed sent to Groq, so it is not deterministic.
* Re-running gave **identical** retrieval, temporal and verification metrics; only latency varied.
* The ablation depends on the LLM (temperature 0.1). Two runs of the same configuration differed by one question (0.667 vs 0.722).

## 2. Retrieval baselines (30 questions; final run)

| System | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Median latency |
|---|---|---|---|---|---|
| BM25 | 0.414 | 0.457 | 0.740 | 0.503 | 12 ms |
| Dense (LegalBERT) | 0.314 | 0.396 | 0.496 | 0.365 | 71 ms |
| Hybrid (BM25 + LegalBERT + RRF + cross-encoder) | **0.478** | **0.587** | **0.769** | **0.589** | 471 ms |

### Why these numbers differ from the earlier latency reports

`artifacts/RETRIEVAL_LATENCY_FINAL_REPORT.md` reports hybrid nDCG@10 **0.626** (fp32) / **0.611** (int8) on the
same 30 v2 questions and the same whole-corpus scope. (An earlier version of this section said "60 pooled
questions"; that was wrong.) The setups differ in three ways:

| | Latency report (26 Oct) | This report |
|---|---|---|
| Corpus | 1,362 passages, 5 judgments | 1,486 passages, 6 judgments (Hussainara added) |
| Query rewrite | off | replayed LLM rewrites from the 12 Oct run |
| Reranker | fp32 (0.626) and int8 (0.611) | int8 |

A controlled check, hybrid with rewrites **off** on today's corpus with int8, single trial
(`retrieval_rewrite_off/`), gives R@5 0.468, R@10 0.597, MRR@10 0.821, **nDCG@10 0.610**. That matches the
latency report's int8 figure (0.611), so:
* the added judgment has almost no effect;
* the replayed rewrites account for most of the difference (0.610 → 0.589).

Both sets of numbers are correct for their configurations. The BM25 / dense / hybrid comparison above uses one
configuration throughout.

## 3. Temporal modules (final run)

| Set | Extraction P / R / F1 (lenient) | F1 strict | Relation acc. / macro-F1 | Temporal QA acc. |
|---|---|---|---|---|
| Development, 3 judgments (38 events, 33 pairs, 20 questions) | 0.923 / 0.947 / 0.935 | 0.909 | 0.849 / 0.853 | 0.85 (17/20) |
| Development, run 1 before fixes | 0.865 / 0.842 / 0.853 | 0.827 | 0.818 / 0.861 | 0.60 |
| **Held out, Hussainara (6 events, 6 pairs, 6 questions)** | **0.286 / 0.333 / 0.308** | 0.308 | **0.167** / 0.167 | **0.50 (3/6)** |
| Held out, counting the annotation omission | 0.43 / 0.43 / 0.43 | — | — | — |
| Synthetic, 40 docs, held-out seed 2027 | 1.00 / 1.00 / 1.00 | 1.00 | 1.00 / 1.00 | 0.996 |

**The development scores do not generalise.** The rule-based extractor fails on phrasing that the
development judgments did not contain, in three ways:

* **Unrecognised event phrasing:**
  * "no one has appeared on behalf of the State" is a hearing;
  * "the issues of the Indian Express dated 8th and 9th January" is a publication;
  * "we shall now proceed to hear the writ petition on 19th February" is a hearing.

  These become generic "dated events", which counts as both a false positive and a false negative.
* **A misattributed date:** "we issued notice … two weeks ago, it is unfortunate that on the 5th February, 1979 no one has appeared" gave the notice the 5 Feb date, which belongs to the non-appearance. The extractor never fabricates a date that is not in the text, but it **can attach a stated date to the wrong event**.
* **A missed duplicate:** a restated order more than 400 characters away was not merged.

Temporal reasoning was correct whenever the needed events were extracted correctly:
* held-out WHEN 2/3 (one of them the unanswerable question, correctly refused) and GAP 1/1 (14 days);
* held-out BEFORE 0/1 and ORDER 0/1, both because the events involved were not extracted or were mistyped;
* development ORDER, GAP, WHEN and SEQUENCE all correct.

Its errors come from extraction.

## 4. Claim verification (39 claims over real passages; identical in the final run)

| Method | Accuracy | Macro-F1 | Unsupported P / R / F1 | Supported F1 |
|---|---|---|---|---|
| NLI (`nli-deberta-v3-small`) + key facts | **0.846** | **0.812** | 0.833 / 0.769 / **0.800** | 0.923 |
| Lexical + key facts (ablation) | 0.641 | 0.544 | 1.000 / 0.231 / 0.375 | 0.857 |

Accuracy by perturbation type, NLI vs lexical:

| Perturbation | NLI | Lexical |
|---|---|---|
| Negation | 4/4 | 0/4 |
| Number | 3/3 | 1/3 |
| Date | 2/3 | 1/3 |
| Entity swap | 0/2 | 0/2 |

These are open weaknesses, not fixed:
* **Entity swaps** are not detected.
* **A wrong year** that the NLI model still entails is only downgraded to PARTIAL.

**Derived (computed) claims — new in this pass.** A claim stating a duration is re-checked by
recomputing it from endpoint dates that the passages themselves state:
* a match is SUPPORTED, recorded as `claim_type: "derived"` with the calculation;
* a mismatch is **UNSUPPORTED**.

The earlier approach fed the system's own analysis back to the verifier as evidence, which was circular; it has been removed.

This is unit-tested on the exact sentence that was wrongly removed in the ablation ("3,767 days"), on wrong values and on wrong breakdowns. On a real Rudul Sah answer (real NLI model) it accepted "5,248 days" and still removed a fabricated claim. End to end (§5, final run) it kept the correct "3,767 days" answer to t4 in C5. It does not help when the endpoint dates themselves are removed (t6 in C4).

## 5. End-to-end ablation (18 questions)

**Status: final run complete (18/18), preliminary.** The expected facts are AI-drafted and not human-reviewed.
The questions overlap the development judgments (leakage item 6), and there is one run of a non-deterministic LLM.

### Run record

| | |
|---|---|
| Output | `benchmark_results/research_2026-12-01_final/ablation_eval.json` (+ `ablation_checkpoint.json`, `ablation_run.log`, `RESULTS.md`, `charts/ablation.svg`) |
| Started / finished | 2026-12-02 17:19:32 → 17:31:21 UTC (11 min 49 s, including model loading). One uninterrupted segment, no resume |
| Code | commit `3df5b01`. Uncommitted DATABASE_SSL changes in `backend/app/core` were present, but are not recorded because of the dirty-flag bug (see top) |
| Questions | `qa_benchmark.json` (`chronolegal-qa-ablation-v1`), 18 questions: 5 factual, 6 temporal, 3 multi-event, 4 unanswerable. Rudul Sah 7, Arnesh Kumar 6, D.K. Basu 5. **The held-out Hussainara judgment is not included** |
| LLM | Groq `openai/gpt-oss-20b`, temperature 0.1, no seed |
| Retrieval / verification | LegalBERT (local `./.model_cache/legalbert`) + BM25 + RRF + `cross-encoder/ms-marco-MiniLM-L-6-v2`; verifier `cross-encoder/nli-deberta-v3-small`; extractor `rule-1.2` |
| Environment | Python 3.13.5, torch 2.13.0, transformers 5.15.0, sentence-transformers 5.7.0, chromadb 1.5.9, networkx 3.6.1, rank-bm25 0.2.2 |
| Integrity checks | 18/18 complete, none missing or duplicated; all 5 configurations present for every question; no empty answers; checkpoint rows identical to the final file; no rate-limit retries, errors or tracebacks in the log; run exit code 0 |
| Tokens | **Not recorded.** The script does not log Groq usage. Earlier full runs used about 190k tokens (54 generations) |

### Results (final run)

Configurations:
* **C1:** existing ChronoLegal (hybrid retrieval + LLM).
* **C2:** C1 + graph event passages.
* **C3:** C2 + computed temporal analysis in the prompt.
* **C4:** C1's answer, verified and corrected.
* **C5:** C3's answer, verified and corrected.

| Config | Accuracy | Factual (5) | Temporal (6) | Multi-event (3) | Unanswerable (4) | Multi-event date recall | Citation correctness* | Unsupported claim rate* | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| C1 baseline | 0.667 (12/18) | 0.80 | 0.83 | 0.00 | 0.75 | 0.048 | 0.53 | 0.35 | 2.27 s |
| C2 + graph | 0.722 (13/18) | 0.80 | 0.83 | 0.33 | 0.75 | 0.690 | 0.32 | 0.31 | 2.75 s |
| C3 + reasoning | **0.944 (17/18)** | 0.80 | 1.00 | 1.00 | 1.00 | 1.000 | 0.77 | 0.21 | 2.01 s |
| C4 + verification | 0.556 (10/18) | 0.60 | 0.67 | 0.00 | 0.75 | 0.048 | 0.62 | 0.00 | 3.12 s |
| C5 full | **0.944 (17/18)** | 0.80 | 1.00 | 1.00 | 1.00 | 1.000 | 0.83 | 0.00 | 2.47 s |

\* Measured by the NLI verifier. This is not independent evidence for C4 and C5, because the same component removed
the claims it judged unsupported. Latency for C4/C5 includes verification.

Per question (1 = correct; C1 C2 C3 C4 C5):

| Q | Category | Final run | Run 2 (`c743110`) | Note |
|---|---|---|---|---|
| f1 | factual | 1 1 1 1 1 | 1 1 1 1 1 | |
| f2 | factual | 1 1 1 1 1 | 1 1 1 1 1 | |
| f3 | factual | 1 1 1 1 1 | 1 1 1 1 1 | |
| f4 | factual | 1 1 1 **0** 1 | 1 1 1 1 1 | C4 removed the correct "₹8 lacs, Maruti car" claim (verifier false negative) |
| f5 | factual | 0 0 0 0 0 | 0 0 0 0 0 | Every config names Shri Ashok Kumar Johri's letter; the gold expects the Executive Chairman, Legal Aid Services. The judgment has two letters, so the question may be ambiguous (**flagged for human review; label unchanged**) |
| t1 | temporal | 1 1 1 1 1 | 1 1 1 1 1 | |
| t2 | temporal | 1 1 1 1 1 | 1 1 1 1 1 | |
| t3 | temporal | 1 1 1 1 1 | 1 1 1 1 1 | |
| t4 | temporal | 0 0 1 0 **1** | 0 0 1 0 0 | The derived-claim check kept "3,767 days" in C5. This was the run-2 failure |
| t5 | temporal | 1 1 1 1 1 | 1 1 1 1 1 | |
| t6 | temporal | 1 1 1 **0** 1 | 1 1 1 0 1 | C4 removed the judgment date and with it the computed gap (same as run 2) |
| m1 | multi_event | 0 0 1 0 1 | 0 1 1 0 1 | |
| m2 | multi_event | 0 0 1 0 1 | 0 1 1 0 1 | |
| m3 | multi_event | 0 1 1 0 1 | 0 0 1 0 1 | |
| u1 | unanswerable | **0** 0 1 0 1 | 1 0 1 1 1 | This run C1 answered "Petition allowed" instead of declining; C3 declined correctly |
| u2 | unanswerable | 1 1 1 1 1 | 1 1 1 1 1 | |
| u3 | unanswerable | 1 1 1 1 1 | 1 1 1 1 1 | |
| u4 | unanswerable | 1 1 1 1 1 | 1 1 1 1 1 | |

No question failed to run. The wrong answers above are scored outcomes, not execution failures.

### Comparison with the earlier completed run (run 2, commit `c743110`)

| Config | Run 2 | Final |
|---|---|---|
| C1 baseline | 0.722 | 0.667 |
| C2 + graph | 0.778 | 0.722 |
| C3 + reasoning | 0.944 | 0.944 |
| C4 + verification | 0.667 | 0.556 |
| C5 full | 0.889 | **0.944** |

Between the runs the code changed: citation normalisation, derived-claim verification, and removal of
analysis-as-evidence. The C1 and C2 drafts differ on u1 and m1–m3, which is consistent with the LLM
run-to-run variation already seen (two identical runs differed by one question). The C4 losses on f4 and u1
can't be split between LLM variation and the verifier changes, because there is a single run per version.

### What the final run supports (preliminary)

* **Temporal reasoning is the clearest gain**, the same as in both earlier runs:
  * multi-event questions go from 0/3 to 3/3;
  * temporal questions go from 5/6 to 6/6;
  * overall accuracy goes from 0.667 to 0.944.

  Graph passages alone (C2) help only partly.
* **The derived-claim fix worked on t4**, the case it was designed for. C5 now matches C3 (0.944), where in run 2
  verification cost C5 one question. That fix was designed after seeing t4 (leakage item 3), so this is a
  confirmation on a single question, not an independent test.
* **Verification on the baseline (C4) still hurts accuracy**: 0.667 → 0.556. It removed correct content in f4 and t6.
  It does raise verifier-measured citation correctness, and brings the unsupported-claim rate to 0 by construction.
  On top of temporal reasoning (C5) it costs no accuracy in this run.
* With n = 18 and one run, a difference of one question is 0.056. No difference here is statistically established.

### Remaining caveats

1. All expected facts are AI-drafted and unreviewed. f5 in particular needs a reviewer's decision.
2. The questions come from the development judgments. There is no held-out end-to-end evaluation.
3. One LLM run, with no seed and temperature 0.1. Token usage was not recorded.
4. The scoring is automatic string and date matching, so it can miss correct paraphrases or accept lucky matches.
5. The dirty-flag bug (top of this report) means provenance under-reports uncommitted changes.

## 6. Reproduce

```
cd backend
python scripts/run_research_eval.py audit        --out ../benchmark_results/<run>
python scripts/run_retrieval_benchmark.py --dataset ../benchmark_results/retrieval_2026-10-12_v2/dataset/questions.json \
   --out ../benchmark_results/<run>/retrieval_baselines --systems bm25,dense,hybrid --trials 2 \
   --replay-rewrites ../benchmark_results/retrieval_2026-10-12_v2/exp_A2_end_to_end_llm_rewrite/rewrites.json
python scripts/run_research_eval.py temporal     --out ../benchmark_results/<run> --seed 2027
python scripts/run_research_eval.py verification --out ../benchmark_results/<run>
python scripts/run_research_eval.py ablation     --out ../benchmark_results/<run>   # ~190k Groq tokens; resumable
python scripts/run_research_eval.py report       --out ../benchmark_results/<run>
```

Use a new `<run>` directory for a fresh ablation. If `ablation_checkpoint.json` already exists, the script resumes
from it and does not regenerate the questions saved there. In `research_2026-12-01_final/` the checkpoint holds the
complete final run.
