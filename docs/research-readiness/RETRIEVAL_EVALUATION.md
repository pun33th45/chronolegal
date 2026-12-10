# Retrieval evaluation: held-out set (2026-12-08)

**For:** the project report and the competition panel.

**What's being measured:** how well each retrieval configuration puts the
passages that answer a question into its top 10, on questions it was **not**
tuned on.

## Setup
- **Questions:** the frozen held-out set
  (`benchmark_results/heldout_2026-12-08/`; `DATASET_CARD.md`).
  - 78 answerable questions over all six judgments.
  - 324 relevance labels, AI-annotated and **not expert-validated**.
  - Frozen before any system ran (`FREEZE.json`).
- **Corpus:** 1,486 passages, sha256 `128b1a73…`, searched as a whole. No
  case is pre-selected, as when a user asks in chat without choosing a case.
  The index was a copy of production's; production was never opened.
- **Conditions:** query rewriting off (deterministic, no LLM), 3 timed trials
  per question after a warm-up, CPU only, on the presenter's laptop.
- **Code:**
  - Section 1: the production code in the backend image, through the
    benchmark suite (run `20261208T145940Z-c545f5`).
  - Section 2: the experiment branch `exp/retrieval-context`, with its flags
    off as the control. That control matched production's Recall@10 on
    78 of 78 questions.
- **Confidence intervals:** paired bootstrap over questions, 10,000
  resamples, 95%.
- **Reproduce:**
  - Run `build/run_retrieval_heldout.sh` inside the backend container.
  - Then run
    `python -I build/retrieval_report.py <heldout_dir> <suite_run_dir>`.
  - The full tables are in `results/retrieval/REPORT_TABLES.md`.

## 1. Which stages matter (ablation, production code)
| Configuration | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Questions with a hit in top 10 | Candidate recall | Median latency | P95 latency |
|---|---|---|---|---|---|---|---|---|
| A. BM25 only | 0.449 | 0.562 | 0.714 | 0.535 | 71/78 | 1.000* | 8 ms | 13 ms |
| B. LegalBERT dense only | 0.250 | 0.317 | 0.434 | 0.294 | 47/78 | 0.317 | 99 ms | 156 ms |
| C. Hybrid (dense + BM25 candidates, RRF), no reranker | 0.460 | 0.549 | 0.688 | 0.521 | 69/78 | 0.677 | 114 ms | 220 ms |
| **D. Full ChronoLegal (C + cross-encoder rerank)** | **0.582** | **0.643** | **0.854** | **0.666** | **75/78** | 0.677 | 350 ms | 700 ms |

\*BM25 scores every passage, so its candidate pool is the whole corpus.

**Paired differences:**
- **Full ChronoLegal minus BM25:**
  - Recall@10 **+0.081** [+0.039, +0.125];
  - MRR@10 **+0.140** [+0.068, +0.216];
  - nDCG@10 **+0.131** [+0.085, +0.180].

  All three intervals exclude zero.
- **The reranker's contribution (D minus C):** Recall@10 **+0.094**
  [+0.053, +0.140] and MRR@10 **+0.166** [+0.099, +0.235].

**Reading:**
- **LegalBERT alone is the weakest configuration.** Its value is as one
  source of candidates: combined with BM25 and reranked, the pipeline beats
  BM25 with confidence.
- **The reranker is the stage that converts candidates into a good ranking.**
  Fusion without it is no better than BM25.
- **Trade-off:** 350 ms median against BM25's 8 ms. That's acceptable next
  to the multi-second LLM step that follows.

## 2. Experimental variants against the production control
| Variant | Recall@10 | MRR@10 | nDCG@10 | Candidate recall | Median | P95 | Change in Recall@10 [95% CI] | Change in MRR@10 [95% CI] | Better / worse |
|---|---|---|---|---|---|---|---|---|---|
| Control (production settings) | 0.643 | 0.854 | 0.666 | 0.677 | 303 ms | 578 ms | — | — | — |
| Case detection | 0.686 | 0.862 | 0.689 | 0.789 | 439 ms | 919 ms | +0.043 [+0.004, +0.089] | +0.009 [−0.013, +0.031] | 9 / 3 |
| Case name before each passage (reranker) | 0.651 | 0.843 | 0.670 | 0.677 | 322 ms | 545 ms | +0.008 [+0.000, +0.020] | −0.011 [−0.047, +0.024] | 3 / 0 |
| Case detection + case name | **0.710** | 0.837 | **0.698** | 0.776 | 428 ms | 936 ms | **+0.067 [+0.029, +0.109]** | −0.017 [−0.054, +0.014] | 16 / 1 |
| Larger pool 20/20 | 0.661 | 0.845 | 0.664 | 0.773 | 580 ms | 996 ms | +0.018 [−0.007, +0.047] | −0.009 [−0.039, +0.022] | 9 / 7 |
| Larger pool 50/50 | 0.679 | 0.837 | 0.673 | 0.837 | 1,114 ms | 2,021 ms | +0.036 [+0.004, +0.075] | −0.017 [−0.048, +0.014] | 14 / 7 |

Latencies differ slightly between the two tables (303 vs 350 ms median)
because the variant runs and the suite ran at different moments on the same
laptop. Compare latencies only within one table.

**Development set vs held-out set.** The development set is the 30 questions
the variants were developed on (dev = development set; ho = held-out).

| | Dev Recall@10 | Held-out Recall@10 | Dev change | Held-out change |
|---|---|---|---|---|
| Control | 0.664 | 0.643 | — | — |
| Case detection + name | 0.699 | 0.710 | +0.035 (CI includes 0) | +0.067 (CI excludes 0) |
| Pool 50/50 | 0.762 | 0.679 | +0.097 | +0.036 |

**What this shows:**
- **The larger pool's development gain was mostly tuning optimism.** It fell
  by about two thirds on new questions, while latency more than tripled.
- **Case detection, designed for a general reason** (users name the case they
  ask about), held up and got stronger on new questions.
- **This is the reason to keep a held-out set:** the two variants ranked the
  other way round on the development set.
- **No variant improves MRR significantly.** Their gains are in getting more
  of the relevant passages into the top 10, not in the first hit, which is
  already high (0.85).

## 3. Where retrieval is weak (control, by slice)
| Slice | n | Hybrid Recall@10 | BM25 Recall@10 |
|---|---|---|---|
| operative_order questions | 15 | **0.498** | 0.462 |
| factual | 26 | 0.681 | 0.574 |
| temporal | 16 | 0.684 | 0.559 |
| case_identification | 12 | 0.689 | 0.654 |
| discussed_order | 9 | 0.639 | 0.574 |
| R.C. Poudyal (968 passages, 4 opinions) | 15 | **0.443** | 0.363 |
| Hussainara Khatoon | 14 | 0.535 | 0.540 |
| D.K. Basu | 14 | 0.788 | 0.577 |
| Arnesh Kumar | 11 | 0.833 | 0.758 |
| Questions that name their case | 33 | 0.600 | 0.498 |
| Questions that don't | 45 | 0.675 | 0.608 |

- **Operative orders and R.C. Poudyal are the weak spots.** A long
  judgment's final order is short, and its wording is repeated across
  opinions and the headnote. The labels for R.C. Poudyal are also probably
  incomplete (keyword-searched; see the dataset card), so its recall is
  likely underestimated.
- **Hussainara Khatoon is the one judgment where hybrid doesn't beat BM25 on
  recall.** Its headnote repeats the holdings, so the relevant text is spread
  over many near-duplicate passages, and a top 10 can hold only some of them.
  Its MRR (0.895) shows the first hit is still found.
- **Questions that name their case do worse without case detection.** Case
  detection targets exactly this group.

**Questions with no relevant passage in the top 10 (3 of 78):**
- **hak-04:** the date of the Arnesh Kumar judgment. It's stated only in the
  final signature block, which no question-like wording matches.
- **hps-11:** the members of the 1977 National Police Commission.
- **hrs-02:** whether the compensation order bars a later suit. Its answer
  is in passages the pool didn't reach.

## 4. Limitations
- **Labels:** AI-annotated and not expert-validated; R.C. Poudyal's labels
  were keyword-searched (see `DATASET_CARD.md`).
- **Size:** 78 questions and 6 judgments. The intervals are honest about
  that; small effects (about ±0.02) can't be resolved.
- **Rewriting off:** query rewriting was off for determinism, and production
  rewrites queries with the LLM. On the earlier 30-question v2 set,
  rewriting **lowered** hybrid retrieval: Recall@10 0.627 → 0.595 and MRR
  0.844 → 0.798 (`retrieval_2026-10-12_v2/exp_A*`). So production's own
  retrieval may be somewhat below the numbers here. It wasn't re-measured on
  the held-out set, to save LLM quota. The answer evaluation runs with
  rewriting on, as production does.
- **Latency:** measured on one laptop CPU with other work running. Absolute
  milliseconds will differ on other hardware; the relative ordering is what
  carries over.
- **Corpus no longer live (added 2026-12-10):** these results are for the
  1,486-passage, 6-judgment corpus recorded in `FREEZE.json`. One judgment
  (124 passages) was later removed from the live index, which now holds
  1,362 passages over 5 judgments, so the 78-question set no longer
  validates against the running system and a re-run on it will not
  reproduce these figures (`FINAL_PRE_RELEASE_AUDIT.md`, P1-5).
- **Availability (added 2026-12-10):** `benchmark_results/heldout_2026-12-08/`
  and `benchmark_results/suites/` are not yet committed to Git; they are
  held locally pending a commit decision (audit P1-22).
