# Evaluation Report — Temporal & Evidence-Grounded ChronoLegal

All results were produced on 2026-12-01 by `backend/scripts/run_research_eval.py` and the
retrieval benchmark CLI. Raw outputs, per-question rows, tables and charts are in
`benchmark_results/research_2026-12-01/` (`RESULTS.md`, `charts/*.svg`).

> **Read before citing these numbers.** Every gold annotation (events, relations, temporal QA,
> claims, end-to-end expected facts, and the earlier retrieval labels) was prepared by an AI
> assistant and **has not been reviewed by a human**. The sets are small (20 temporal questions,
> 39 claims, 18 end-to-end questions over 3 judgments). Several fixes were made after looking
> at failures on these same sets; pre-fix numbers are reported next to post-fix numbers. Treat
> the results as a pilot study, not validated findings.

## 1. Retrieval baselines (30 questions, whole corpus, 2 timed trials)

| System | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Median latency |
|---|---|---|---|---|---|
| BM25 | 0.414 | 0.457 | 0.740 | 0.503 | 13 ms |
| Dense (LegalBERT only) | 0.314 | 0.396 | 0.496 | 0.365 | 89 ms |
| Hybrid (BM25 + LegalBERT + RRF + cross-encoder) | **0.478** | **0.587** | **0.769** | **0.589** | 627 ms |

Query rewrites were replayed from the earlier recorded run, so no LLM was called. The research
modules do not change retrieval; this is the shared baseline for every configuration below.

## 2. Event extraction and temporal relations (Module A)

| Set | Run | Extraction P | R | F1 (lenient) | F1 (strict) | Relation acc. | Relation macro-F1 |
|---|---|---|---|---|---|---|---|
| Real, 3 judgments, 38 gold events / 33 pairs | run 1 (before fixes) | 0.865 | 0.842 | 0.853 | 0.827 | 0.818 | 0.861 |
| Real | final (after fixes) | 0.923 | 0.947 | **0.935** | 0.909 | **0.849** | 0.853 |
| Synthetic, 40 docs, seed 7 (development) | run 1 | 1.000 | 0.729 | 0.843 | 0.843 | 0.581 | 0.676 |
| Synthetic, 40 docs, **seed 2027 (held out)** | final | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

* *Lenient* matching accepts a date inside the gold date's span; *strict* matching needs an identical date and precision.
* **Fixes made after run 1** (generic rules, found by failure analysis):
  * Sentences that cite a precedent for its holding no longer switch on "cited-case narrative" mode. This was the main synthetic failure.
  * Two triggers are no longer merged when a date separates them.
  * Plural and present-perfect affidavits are recognised, as are "sent to" and relative-clause decisions.
  * Anchor keywords now match from the start of a word only, so "petition" no longer matches "petitioner".
* The real-judgment "final" row is **optimistic**: the fixes were found on these documents.
* The synthetic templates were written by the author of the rules, so the held-out score of 1.0 shows the logic is consistent and robust to the distractors it includes. It does **not** estimate accuracy on real text.
* Remaining real-text errors:
  * A newspaper date ("in the Statesman … dated 17th August, 1986") is typed as a generic event.
  * An elliptical second decision ("… and thereafter by the High Court") is missed.
  * "In response to the notice" resolves to the latest notice event, not to the order that issued the notices.

## 3. Temporal reasoning (Module B), 20 questions on real judgments

| Run | Accuracy | BEFORE (2) | AFTER (4) | BETWEEN (1) | ORDER (4) | GAP (3) | WHEN (5) | SEQUENCE (1) | Set answers P/R/F1 |
|---|---|---|---|---|---|---|---|---|---|
| run 1 | 0.60 | 0.00 | 0.25 | 1.00 | 0.75 | 1.00 | 0.80 | 0.00 | 0.82 / 0.74 / 0.78 |
| final | **0.85** | 0.50 | 0.50 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 | 0.94 / 0.84 / 0.89 |

* All three unanswerable questions were correctly refused (anchor not found) in both runs.
* "UNDETERMINED" order (a year-precise filing against a day-precise order in the same year) was answered correctly; no exact duration is ever computed from an imprecise date.
* Synthetic held-out set: 269 / 270 questions correct.

## 4. Claim-level verification (Module C), 39 claims over real passages

Thresholds were fixed before this set was written; no tuning on it.

| Method | Accuracy (3-way) | Macro-F1 | Unsupported P / R / F1 | Supported F1 | Time per claim |
|---|---|---|---|---|---|
| NLI (`nli-deberta-v3-small`) + key facts | **0.846** | **0.812** | 0.833 / 0.769 / **0.800** | 0.923 | 0.70 s (includes model load) |
| Lexical + key facts (ablation) | 0.641 | 0.544 | 1.000 / 0.231 / 0.375 | 0.857 | 3 ms |

Accuracy by perturbation type (NLI vs lexical):

| Perturbation | NLI | Lexical |
|---|---|---|
| Negation | 4/4 | 0/4 |
| Number | 3/3 | 1/3 |
| Date | 2/3 | 1/3 |
| Entity | 0/2 | 0/2 |
| True + fabricated | 5/6 | 4/6 |

The semantic check is what catches negations and changed numbers. Known weaknesses:

* **Entity swaps:** "The Superintendent of Police filed…" was not flagged.
* **A wrong year that the NLI model still entails at 0.97:** it was downgraded only to PARTIAL by the date check. A rule that flags a different date in the same role is the obvious next step.

## 5. End-to-end ablation (18 questions × 5 configurations, Groq `openai/gpt-oss-20b`)

The configurations:

* **C1:** existing ChronoLegal.
* **C2:** C1 + event passages from the temporal graph.
* **C3:** C2 + the graph's computed temporal analysis.
* **C4:** C1 + claim verification.
* **C5:** everything.

Every question was case-scoped. C4 and C5 are the verified versions of the C1 and C3 drafts from the same run. Accuracy is scored automatically against expected facts.

**Final run (run 2)**, after letting the verifier use the computed temporal analysis as evidence:

| Config | Accuracy | Factual (5) | Temporal (6) | Multi-event (3) | Unanswerable (4) | Claim support rate* | Unsupported claim rate* | Citation correctness* | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| C1 baseline | 0.722 | 0.80 | 0.83 | 0.00 | 1.00 | 0.368 | 0.211 | 0.438 | 2.5 s |
| C2 + graph | 0.778 | 0.80 | 0.83 | 0.67 | 0.75 | 0.293 | 0.220 | 0.550 | 2.0 s |
| C3 + reasoning | **0.944** | 0.80 | **1.00** | **1.00** | 1.00 | 0.525 | 0.225 | 0.714 | 1.9 s |
| C4 + verification | 0.667 | 0.80 | 0.67 | 0.00 | 1.00 | 0.467 | 0.000 | 0.539 | 3.3 s |
| C5 full | 0.889 | 0.80 | 0.83 | **1.00** | 1.00 | **0.677** | 0.000 | **0.833** | 2.6 s |

\* Measured by the NLI verifier. For C4 and C5 this is the same component that removed the unsupported claims, so **these three columns are not independent evidence for C4 and C5**. The accuracy columns are.

**Run 1**, before that change, with the same answers rescored after a scorer fix (scores as originally computed are also in `ablation_eval_run1.json`):

| C1 | C2 | C3 | C4 | C5 |
|---|---|---|---|---|
| 0.667 | 0.778 | 0.944 | 0.611 | 0.833 |

### Findings

1. **Graph-based temporal reasoning is the clearest gain.**
   * Multi-event questions ("what happened before…", "between…") go from 0/3 with the existing pipeline to 3/3. Date recall rises from 0.05 to 1.0.
   * Temporal accuracy reaches 6/6 in C3. Overall accuracy rises from 0.72 to 0.94 (run 2) and from 0.67 to 0.94 (run 1).
   * Passages alone (C2) help less than passages plus the computed analysis (C3).
2. **Verification improves grounding but can remove correct derived facts.**
   * Citation correctness rises (C3 0.71 → C5 0.83), and the share of remaining claims the verifier itself rates SUPPORTED rises.
   * Accuracy drops by one question in both pairs (C1 → C4, C3 → C5): a computed duration ("3,767 days") or a restated fact was judged unsupported and removed.
   * In run 1 this cost three questions. Treating the deterministic temporal analysis as evidence reduced it to one, but did not remove it. The verifier is conservative by design, and that is a real trade-off.
3. **Unanswerable questions** were refused in 4/4 cases by C1, C3, C4 and C5. C2 answered one ("What happened after the filing of the appeal?") from unrelated event passages. The analysis block in C3 prevents this.
4. **Latency:**
   * The temporal stages add almost nothing: graph reasoning takes milliseconds, and the graph is built once per judgment.
   * C2 and C3 were faster than C1 here. That reflects LLM response-time variance, not a speed-up.
   * Verification adds about 0.7–1 s per answer on CPU.
5. **Run-to-run variation:** the same configuration scored 0.667 and 0.722 across the two runs (LLM non-determinism at temperature 0.1). With 18 questions, a one-question difference (0.056) is within noise.

## 6. Pre-existing issue found

The configured LLM marks citations as `【n】`, not `[n]`, so the app's existing invalid-citation cleanup and citation display do not recognise them. The verifier now reads both forms; normalising the output was left out because it changes baseline behaviour.

## 7. Reproduce

```bash
cd backend
python scripts/run_retrieval_benchmark.py --dataset ../benchmark_results/retrieval_2026-10-12_v2/dataset/questions.json \
  --out ../benchmark_results/<run>/retrieval_baselines --systems bm25,dense,hybrid --trials 2 \
  --replay-rewrites ../benchmark_results/retrieval_2026-10-12_v2/exp_A2_end_to_end_llm_rewrite/rewrites.json
python scripts/run_research_eval.py temporal     --out ../benchmark_results/<run> --seed 2027
python scripts/run_research_eval.py verification --out ../benchmark_results/<run>
python scripts/run_research_eval.py ablation     --out ../benchmark_results/<run>   # ~54 LLM calls, ~15 min
python scripts/run_research_eval.py report       --out ../benchmark_results/<run>
```
