# ChronoLegal: competition preparation (2026-12-08)

**For:** the presenter, preparing for the IEEE panel.

**Sources:** every number is from
- `FINAL_READINESS_REPORT.md`
- `ANSWER_EVALUATION.md`
- `RETRIEVAL_EVALUATION.md`
- `benchmark_results/heldout_2026-12-08/results/`

Where a number comes from an older report, the line names it.

## 1. The five strongest claims you can defend
| # | Claim (say it like this) | Evidence | Why it holds up |
|---|---|---|---|
| 1 | "We froze a held-out benchmark **before** running anything on it, and kept the earlier 30 questions for development only." | `FREEZE.json` (14:57:57 UTC); the first run is timestamped after it; `DATASET_CARD.md`; `ERRATA.md` | It's a method claim, and the files prove it. It also produced a real finding: a tweak that gained +0.097 on development gained only +0.036 held out. |
| 2 | "Hybrid search with a reranker beats keyword search on unseen questions: Recall@10 +0.081, 95% CI +0.039 to +0.125. The reranker alone adds +0.094." | `results/retrieval/REPORT_TABLES.md` §A; paired bootstrap, 10,000 resamples | Paired comparison on 78 questions; both CIs exclude 0. |
| 3 | "Every citation in the evaluated answers pointed into the right judgment: 38 of 38. 19 of 23 answers cite a passage the annotators had marked as evidence before the system ran." | `results/answers_run1/STATS.md` | Computed automatically from passage ids; no grading judgement involved. |
| 4 | "When it answers, it rarely gets it wrong: 1 incorrect answer in 23. It declined 11 of 12 questions the judgments can't answer." | `STATS.md`, `grades.json` | The failures are disclosed alongside it: 30% unnecessary refusals and 1 fabrication. |
| 5 | "Case detection, still an experiment, added +0.067 Recall@10 [+0.029, +0.109] on unseen questions: 16 questions better, 1 worse." | `REPORT_TABLES.md` §B; `CASE_DETECTION_EXPERIMENT.md` | Held-out, paired, CI excludes 0. **Say it isn't in the live system yet.** |

Also strong, and judges tend to reward it: **"We know exactly why it fails."**
- **Unnecessary refusals:** 6 of the 10 come from the evidence gate, and in 5
  of those the relevant passage had already been retrieved.
- **"Partly supported" marks:** the over-flagging traces to a phrasing
  effect. Removing "The Court held that…" raised entailment from 0 to
  0.87–0.99.

## 2. Claims that need a qualifier every time
| Claim | Say instead / add |
|---|---|
| Any accuracy or "correct" figure | "graded by an AI grader against a rubric written in advance; **not validated by a lawyer**." The annotators and the grader are both Claude, so they may share blind spots. |
| "The benchmark labels" / "gold passages" | "**AI-annotated** labels". Never "human-annotated" or "expert-labelled". |
| "75 of 78" | "at least one relevant passage in the top 10 (Hit@10)". It is **not** recall; Recall@10 is 0.643. |
| "Answers are verified / hallucination-checked" | "Up to 15 factual claims per answer are checked by an NLI model against the retrieved passages (support can come from a passage other than the cited one; passage-level citation correctness was 0.417, `results/answers_run1/summary.json`). 'Does not provide/state' sentences are skipped, partly supported claims are kept with a marker, and in the chat UI an unverified draft streams first. It removes some unsupported claims (hrc-17), but it also over-flags correct answers (14/16 marked 'partly supported'), once removed a correct answer (hdk-04), and missed all 3 attribution errors." |
| "No hallucinations" | Don't say it. 1 fabrication in 12 unanswerable questions (hrc-16); 1 wrong case name (hdk-03). |
| Temporal reasoning accuracy | The older reports (`docs/demo-sprint/RESEARCH_EVIDENCE.md`) show relation accuracy of 28/33 on development but **1/6 held out**, and event-extraction F1 of 0.935 vs **0.308**. Those held-out sets are tiny (6 items; Hussainara only, `benchmark_results/research_2026-12-01_final/RESULTS.md`). They have **not been re-evaluated** since the rule-1.3 extractor or the case graph, so **no improvement may be claimed**. Quote both columns or neither. |
| Verifier "85% accuracy" (39 claims) | "on 39 claims written by our own team" (`ENDORSER_BRIEFING.md`). |
| "1,080 tests pass" | That was run on 2026-12-05 (`PROJECT_REPORT.md`). Superseded: the 2026-12-09 audit run gave **1,201 backend passed, 58 skipped** and **389 frontend passed** (`FINAL_PRE_RELEASE_AUDIT.md`). CI on `main` was red at that time (black step), so say "pass locally", not "CI green". |
| Case detection results | It's an experiment on an unmerged branch, not the deployed system. |
| Latency (2.6 s median per answer) | Measured on one laptop, with a free-tier hosted LLM. |
| Generality | Six Indian Supreme Court judgments, 1,486 passages (the evaluated corpus, `FREEZE.json`). The live demo index now has 5 judgments, 1,362 passages, so the held-out figures describe the evaluated corpus, not the running system. Nothing beyond that is measured. |
| User study | A protocol only; **no participants yet**. |

## 3. Five-minute presentation outline
| Time | Slide | Content |
|---|---|---|
| 0:00–0:30 | **Problem** | Judgments are long; legal questions are about evidence and time: who decided what, when. A fluent model that invents a date is dangerous. |
| 0:30–1:15 | **System** | A diagram from `docs/demo-sprint/diagrams/`: LegalBERT + BM25 → fusion → cross-encoder rerank → evidence gate → LLM with citations → NLI claim check. A timeline engine that extracts dates by rules. |
| 1:15–2:00 | **How we evaluated** | 90 held-out questions over 6 judgments, frozen before use (78 answerable, 12 deliberately unanswerable). Two separate evaluations: retrieval (78) and full answers (45). Paired bootstrap and Wilson CIs. **AI-annotated, AI-graded, not lawyer-validated.** Say this sentence out loud. |
| 2:00–2:45 | **Retrieval results** | The table from FINAL §2. Hybrid + rerank 0.643 Recall@10 vs BM25 0.562, +0.081 [+0.039, +0.125]; MRR 0.854; Hit@10 75/78. |
| 2:45–3:30 | **Answer results** | 16/23 answered correct, 1 wrong; 11/12 unanswerable declined; 38/38 citations in the right judgment. The honest weakness: 30% unnecessary refusals. |
| 3:30–4:15 | **What we learned** | (a) The development gain of +0.097 shrank to +0.036 held out: why held-out matters. (b) Case detection +0.067 generalised. (c) The refusal and verifier failures traced to specific causes. |
| 4:15–4:45 | **Next** | The five improvements (FINAL §4): gate calibration, verifier phrasing, attribution guard, merging case detection, operative-order retrieval. Then lawyer validation and the user study. |
| 4:45–5:00 | **Close** | "Grounded, citable, and honest about what it doesn't know." |

## 4. Three-minute demo script
Uses only the questions checked live in `DEMO_RUNBOOK.md` §4. Run
`scripts/demo/healthcheck.sh` 20 minutes before, and have the recorded video
ready as a fallback.

| Time | Do | Say |
|---|---|---|
| 0:00–0:15 | Dashboard | "Five Supreme Court judgments are loaded (the live index; the held-out test used six). Everything you'll see is answered from them only." |
| 0:15–1:00 | Chat → New Research → **"What safeguards must the police follow when arresting a person?"** | "Each statement cites a passage of D.K. Basu, 1996. Retrieval combines LegalBERT and keyword search, then a cross-encoder reranks." |
| 1:00–1:30 | Open the sources panel, then source [1] → *View Source* | "Every citation opens the exact passage. In our held-out test, 38 of 38 citations pointed into the right judgment." |
| 1:30–1:55 | Expand *Claim-level evidence check* → *Show original draft* | "An NLI model checks each sentence against its sources. It's deliberately conservative: it often marks correct sentences 'partly supported', which is a known weakness we've traced and plan to fix." |
| 1:55–2:25 | Library → Rudul Sah → Events & Graph; ask **"How long was it between the acquittal and the release?"** | "Dates come from the judgment's own sentences; the interval is computed, not generated." |
| 2:25–2:50 | Ask **"What did the Supreme Court decide in Navtej Singh Johar v. Union of India?"** | "That judgment isn't in the library, so it declines instead of answering from memory. On our 12 unanswerable test questions it declined 11." |
| 2:50–3:00 | Back to the dashboard | "Grounded, citable, and it tells you when it doesn't know." |

**If the "partly supported" mark appears on the first answer,** use the
1:30 line. Don't hide it.

**Notes added 2026-12-10 (pre-release audit):**
- Verification details are now hidden by default; turn on "Show
  verification" before the 1:30 step.
- At 1:55, the acquittal date conflict (3 June 1968 in the judgment vs the
  affidavit's order of 30.8.68) is not yet surfaced in the UI, and
  affidavit statements were shown as "stated in the judgment"; both are
  being fixed in the current remediation. Don't present the interval as
  settled.
- Avoid "Which court issued the order of release?" / "Who directed the
  release?" and "Which court decided the case?" until the court-attribution
  fix lands (audit P0-2, P1-16).

**If Groq is rate-limited,** wait 60 s once, then switch to the video.

## 5. Likely technical questions, with evidence-based answers
1. **"Who labelled your benchmark? Is it reliable?"** AI annotators (Claude),
   one per judgment. Each read only the judgment text, never ChronoLegal's
   output, following a fixed brief (`ANNOTATION_BRIEF.md`). It is not
   lawyer-validated; that is our top limitation. A lawyer review protocol is
   ready (`USER_STUDY_PROTOCOL.md`).
2. **"The grader is also an LLM. Isn't that circular?"** Partly, yes. The
   rubric was written before any answer was read, and the citation figures
   (38/38, 19/23) are automatic. But correctness grades need a second,
   human grader for an agreement statistic. We say so in the report.
3. **"Recall@10 is 0.643, yet you say 75/78?"** Different metrics. Hit@10 =
   at least one relevant passage in the top 10 (75/78). Recall@10 = the share
   of *all* labelled relevant passages found, averaged per question. Only 24
   of 78 questions had every relevant passage in the top 10. Pooled over
   passages it's 184/322 = 0.571.
4. **"Why does it refuse 30% of answerable questions?"** 6 of the 10 come
   from the evidence gate (best rerank score < 0.6), and in 5 of those the
   relevant passage was already retrieved. The reranker was trained on web
   queries, so it under-scores legal text. Fix: calibrate on development
   data, never on the held-out set.
5. **"Why not just lower the threshold now?"** That would be tuning on the
   test set. On this sample the gate blocked 6 answerable questions and only
   2 unanswerable ones, but a new threshold must be chosen on development
   data and then measured once on held-out.
6. **"How do you know your improvements aren't overfit?"** The
   held-out comparison caught one that was: pool50 gained +0.097 on
   development and only +0.036 held out, at 3× the latency. Case detection
   held up (+0.035 on development, +0.067 held out).
7. **"Does the NLI verifier actually work?"** Mixed, and measured.
   - **Helped:** it removed an invented date (hrc-17).
   - **Hurt:** it removed a correct answer (hdk-04) and over-flags most
     correct ones.
   - **Missed:** the 3 attribution errors (wrong case, a separate opinion
     given as the Court's, the wrong year).
   - **Scope:** at most 15 claims per answer; "does not provide" sentences
     skipped; support from any retrieved passage. A rule that dissents and
     party submissions cannot support "the Court held" claims is being added
     in the current remediation (`P0_P1_REMEDIATION_REPORT.md`); no results
     for it yet.
   - **Cause:** the diagnostic shows it gives zero entailment to
     "The Court held that X" even when X is verbatim. Stripping the framing
     gives 0.87–0.99.
8. **"What's your worst failure?"** hrc-16: asked about a detail the judgment
   doesn't give, it reported the April 1974 Sikkim election result as the
   1979 one. A temporal mis-attribution stated as fact. Planned fix: an
   attribution guard that checks dates, judges and case names against the
   cited passage's metadata.
9. **"Why LegalBERT if dense alone scores 0.317?"** Dense alone is weak here
   (Recall@10 0.317), but fusion plus reranking beats BM25 alone by +0.081.
   The reranker contributes +0.094 over fusion alone.
10. **"Does it scale beyond six judgments?"** Not measured. Retrieval is over
    the whole library (1,486 passages in the evaluated corpus; 1,362 in
    the live index), not filtered by case. A larger
    corpus is future work.
11. **"Is the evaluation reproducible?"** Yes:
    - the dataset hash (`571162940d601275…`) and corpus hash
      (`128b1a739f5a9991…`) are recorded;
    - the scripts are in `benchmark_results/heldout_2026-12-08/build/`;
    - the answer statistics recomputed from the raw files match `STATS.md`
      exactly.

    **Caveat:** the answer run is one non-deterministic LLM run, and the
    Docker image's commit wasn't recorded. The held-out files are not yet
    committed to Git (held locally pending a commit decision), and the live
    index no longer matches the evaluated corpus (one judgment removed), so a
    re-run against the live system will not reproduce the figures.
12. **"Is it production-ready?"** No. The backend runs on a laptop behind a
    tunnel, with a shared free LLM quota. We don't claim production
    readiness.
