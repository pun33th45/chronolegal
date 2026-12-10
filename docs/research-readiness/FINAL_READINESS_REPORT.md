# ChronoLegal: final research and competition readiness report (2026-12-08)

**For:** the project team, the IEEE nomination and the competition panel.
**Status:** every number below comes from a file under
`benchmark_results/heldout_2026-12-08/` or a report linked here. Nothing is
estimated. Benchmark labels were written by **AI annotators (Claude)**; no
lawyer or other human expert has validated them. The answer grader was also
Claude (same model family; see §6).

**Update 2026-12-10 (pre-release audit, `FINAL_PRE_RELEASE_AUDIT.md`):**
- **Evaluated corpus ≠ live index.** These results were measured on 1,486
  passages over 6 judgments (`heldout_2026-12-08/FREEZE.json`). The live
  index now holds 1,362 passages over 5 judgments; one judgment was removed
  after the evaluation, so the 78-question set no longer validates against
  the running system (audit P1-5). The numbers describe the evaluated
  corpus, not the live demo.
- **Not in Git.** `benchmark_results/heldout_2026-12-08/` and
  `benchmark_results/suites/` are untracked; they are held locally pending
  a commit decision (audit P1-22).
- **Streaming path not evaluated.** Dataset B used the non-streaming
  pipeline; the chat UI streams an unverified draft first (audit P1-12).

Detail reports:
- [RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md): retrieval, 78 questions
- [ANSWER_EVALUATION.md](ANSWER_EVALUATION.md): answers, 45 questions
- [CASE_DETECTION_EXPERIMENT.md](CASE_DETECTION_EXPERIMENT.md): the case-detection experiment
- [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md): running the demo
- [CI_ANALYSIS.md](CI_ANALYSIS.md): CI failures
- [USER_STUDY_PROTOCOL.md](USER_STUDY_PROTOCOL.md): user study (not yet run)

## 1. Two datasets, kept separate
| | **A. Retrieval evaluation** | **B. Answer evaluation** |
|---|---|---|
| Questions | **78** answerable held-out questions | **45**: 33 answerable (a stratified sample of A) + 12 unanswerable |
| What runs | Retrieval only (no LLM, no query rewrite) | The full production pipeline: rewrite → retrieval → gate → LLM → NLI verifier |
| Scope | **Whole library** (1,486 passages, no case filter) | **Whole library, no case filter** (as in chat) |
| Passages ranked | Top 10 of the reranked pool (about 15 candidates) | Top 5 passed to the LLM |
| Measured by | Automatic metrics against labelled relevant passages | Graded by one AI grader against a rubric written beforehand, plus automatic citation tracing |
| Results | `results/retrieval/`, `REPORT_TABLES.md` | `results/answers_run1/` |

- **Why they can't be combined:** both search the whole library, but they
  differ in query rewriting (off vs on), depth (top 10 vs top 5), what is
  measured (labelled passages vs graded answers) and the questions (78 vs a
  45-question subset that includes 12 unanswerable). Numbers from A and
  B must not be added or compared as if one system were measured twice.
- **What the held-out set is:**
  - 90 questions over the six judgments (78 answerable, 12 unanswerable);
  - written by AI annotators (Claude, one per judgment) who read only the
    judgment text and never saw or ran ChronoLegal;
  - frozen on 2026-12-08 at 14:57:57 UTC (`FREEZE.json`), before any system
    ran on it;
  - one data-entry error, duplicate passage ids, found after the freeze and
    disclosed in `ERRATA.md`. It doesn't change any metric.
- **Development set:** the earlier 30 questions. They remain a development
  set only.

## 2. Retrieval: dataset A (78 questions)
| System | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Hit@10 | Median ms |
|---|---|---|---|---|---|---|
| BM25 | 0.449 | 0.562 | 0.714 | 0.535 | 71/78 | 8 |
| Dense (LegalBERT) | 0.250 | 0.317 | 0.434 | 0.294 | 47/78 | 99 |
| Hybrid, no rerank | 0.460 | 0.549 | 0.688 | 0.521 | 69/78 | 114 |
| **Production (hybrid + rerank)** | **0.582** | **0.643** | **0.854** | **0.666** | **75/78** | 350 |

**Definitions:**
- **Recall@10** is the per-question share of labelled relevant passages
  that appear in the top 10, averaged over the 78 questions (macro). Pooled
  over all passages instead, it is 184 of 322 = 0.571.
- **Hit@10** counts questions with **at least one** relevant passage in the
  top 10: 75/78. All relevant passages were in the top 10 for 24 of 78.
- **Don't describe 75/78 as recall.**

Paired bootstrap, 10,000 resamples, 95% CI:
- **Production vs BM25:**
  - Recall@10 +0.081 [+0.039, +0.125];
  - MRR +0.140 [+0.068, +0.216];
  - nDCG +0.131 [+0.085, +0.180].
- **The reranker's contribution:**
  - Recall@10 +0.094 [+0.053, +0.140];
  - MRR +0.166 [+0.099, +0.235].
- **The experimental case detection + case name in the reranker input**
  (branch `exp/retrieval-context`, not merged): Recall@10 0.710, +0.067
  [+0.029, +0.109], 16 questions better and 1 worse. MRR is unchanged within
  its CI.
- **Development vs held-out:**
  - Case detection's gain grew on new questions (development +0.035).
  - The larger candidate pool's gain shrank from +0.097 to +0.036, with 3×
    the latency. That shrinkage is tuning optimism, and it is why the
    held-out set exists.
- **Weak spots:**
  - operative-order questions (Recall@10 0.498);
  - the long R.C. Poudyal judgment (0.443);
  - three questions with zero recall (hak-04, hps-11, hrs-02).

## 3. Answers: dataset B (45 questions)
Wilson 95% intervals.

| | Result |
|---|---|
| Answerable: correct | **16/33 = 48%** [33–65%] |
| Answerable: correct or partially correct | **22/33 = 67%** [50–80%] |
| Answerable: incorrect | **1/33 = 3%** [1–15%] |
| Answerable: unnecessary refusal | **10/33 = 30%** [17–47%] |
| Correct among the 23 it answered | **16/23 = 70%** [49–84%] |
| Unanswerable: correctly declined | **11/12 = 92%** [65–99%] |
| Unanswerable: fabricated | **1/12 = 8%** [1–35%] |
| Citations from the question's own judgment | 38/38 |
| Answers citing a labelled relevant passage | 19/23 = 83% [63–93%] |
| Latency, end to end | median 2.6 s, p95 6.6 s |

**What these mean:**
- **Precise, but too cautious.** It is rarely wrong when it answers, and it
  declines almost every question that has no answer. But it also refuses
  30% of questions it could have answered.
- **Most of the refusals come from the evidence gate, not from retrieval.**
  Retrieval found a labelled relevant passage for 5 of the 6 gate refusals
  and 30 of 33 questions overall.
- **The verifier marks correct answers as "partly supported".** 14 of 16
  correct answers carry the mark. A diagnostic traced this to phrasing: the
  NLI model gives zero entailment to "The Court held that X" even when X is
  verbatim in the passage. Removing the framing raised entailment to
  0.87–0.99.
- **All three serious errors are attribution errors:** who decided what,
  and when.
  - hdk-03: the discussed case named as the host judgment;
  - hhk-05: a separate opinion attributed to the Court;
  - hrc-16: a 1974 result reported as 1979.

## 4. Five improvements, ranked
Ranked by impact on the measured failures and by risk of regressions or harm.
None is implemented; per the instructions, application code is unchanged.

| # | Improvement | Evidence | Expected impact | Risk |
|---|---|---|---|---|
| 1 | **Recalibrate the evidence gate.** The threshold is 0.6 on the score of a web-search reranker. Calibrate it on the development and v2 data (never on the held-out set), or replace the hard gate with "let the LLM decide, then verify". | 6 of 10 refusals; the relevant passage was in the evidence for 5. The gate stopped 2 unanswerable questions, and the LLM/verifier declined 9 of the 10 it let through. | **High.** Up to about 5 more correct answers out of 33. | **Medium.** It could let through more fabrications like hrc-16, so check the decline rate on the 12 unanswerable questions as a guardrail. |
| 2 | **Fix the verifier's claim handling.** Strip "The Court held that…" framing before running NLI; resolve references such as "this period" against the previous sentence; don't treat "the judgment doesn't say" as a factual claim; show "partly supported" only when NLI and the fact check disagree. | 14/16 correct answers marked "partly supported"; hdk-04 refused because of the verifier; the framing diagnostic (0 → 0.87/0.99). | **High** for trust and how answers read; recovers hdk-04. | **Low to medium.** Changes NLI inputs only, not retrieval. Re-check that hrc-17's "in 1982" is still removed. |
| 3 | **Add an attribution guard.** A check comparing the case, judge and date in the answer with the metadata of the cited passages. Flag a discussed case named as the host, a separate opinion stated as the Court's holding, or a year that doesn't match the passage. | hdk-03, hhk-05, hrc-16: every serious error. The NLI verifier passed all three. | **Medium to high** on legal harm, though the errors are rare (3 of 45). | **Medium.** New logic; false flags could add to the over-caution. |
| 4 | **Merge case detection + case name as a clean PR,** with soft scoping (boost, not filter) and the 60-passage rerank cap reviewed. | +0.067 Recall@10 [+0.029, +0.109] held out; 16 better, 1 worse; +125 ms median. | **Medium.** Retrieval is already good when the right judgment is searched. | **Low.** Flags default to off; the hdk-12 cap regression is understood. |
| 5 | **Improve operative-order and long-judgment retrieval, and measure query rewriting on the held-out set.** For example, tag "ORDER"/"directions" sections, or chunk by section. Then run the retrieval benchmark with rewriting on vs off. | Operative order: Recall@10 0.498, and 1 of 6 answers correct. R.C. Poudyal: 0.443. On the v2 set rewriting lowered Recall@10 (0.627 → 0.595). | **Medium.** | **Medium.** Re-chunking means rebuilding the index; validate on the development set first. |

**Housekeeping** (low risk, needs approval; see `CI_ANALYSIS.md`):
- run Black and isort, then fix the 3 real flake8 issues (counts as of
  2026-12-09 are in the updated `CI_ANALYSIS.md`; CI was still red then);
- make the Compose build fail when `VITE_API_BASE_URL` is unset;
- the owner confirms the 3 GitGuardian findings are test fixtures, not real
  passwords.

**How to evaluate any fix:**
- Develop it on the 30-question development set and the v2 data.
- Measure it **once** on the frozen held-out set.
- Report it next to these baselines, with no re-labelling.

## 5. Competition readiness
**Ready:**
- a reproducible held-out benchmark with a dataset card, freeze record,
  errata and CIs;
- honest component ablations;
- a working verified-answer pipeline with 100% in-judgment citations (38/38).
  Within the judgment, passage-level draft citation correctness was 0.417
  (`results/answers_run1/summary.json`); the verifier accepts support from
  any retrieved passage, checks at most 15 claims, skips "does not
  provide/state" sentences, and keeps partly supported claims (audit
  P1-6 to P1-8, P1-13);
- a demo health check that passes (READY after the reboot), and a runbook
  with an offline fallback.

**Not ready, and must not be claimed:**
- validation by a lawyer or other expert;
- user-study results (the protocol is written; no participants yet);
- production readiness;
- performance beyond these six Indian Supreme Court judgments.

**Demo risks:**
- the backend runs on a laptop behind a Tailscale Funnel;
- Groq's daily token quota is shared with the live site;
- the `web` container on port 8080 serves an old frontend build. Use the
  Vercel site or the dev-server fallback described in `DEMO_RUNBOOK.md`.
  (Superseded: by the 2026-12-09 audit the Docker stack runs on
  127.0.0.1:8180; see `FINAL_PRE_RELEASE_AUDIT.md`, P1-2.)

## 6. Limitations
- **Annotation:** labels by internal annotators, not legal experts.
  Relevant passages may be incomplete, especially in R.C. Poudyal.
- **Answer grading:** one AI grader, not blind, with no agreement measure.
- **Sample size:** 78 and 45 questions over 6 judgments. Intervals are wide,
  and per-type figures are descriptive only.
- **Single run:** the answer run is one non-deterministic run.
- **Build not recorded:** the image's code commit wasn't recorded. It was
  built from the working tree with 3 uncommitted backend changes.
- **Retrieval measured without rewriting:** dataset A doesn't measure the
  production query rewrite (see improvement 5).

## 7. Reproduce
- **Retrieval:** `benchmark_results/heldout_2026-12-08/build/run_retrieval_heldout.sh`
  then `build/retrieval_report.py`.
- **Ablation suite:**
  `benchmark_results/suites/ablation/20261208T145940Z-c545f5/`.
- **Answers:** see §8 of `ANSWER_EVALUATION.md`.
- **Corpus:** sha `128b1a739f5a9991…`. Every run must report it. The live
  index no longer matches this corpus (one judgment removed), so a re-run
  against it will not reproduce these figures.
- **Availability:** the held-out dataset, results, build scripts and the
  ablation suite are not yet committed to Git; they are on the project
  machine pending a commit decision.
