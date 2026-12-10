# Answer-quality evaluation: held-out subset (2026-12-08)

**For:** the project report and the competition panel.

**Scope:**
- **Measured:** how the complete production system answers questions it was
  never tuned on: correctness, refusals, citations and verification.
- **Dataset:** a 45-question subset of the frozen held-out set. This is
  **not** the 78-question retrieval set; see
  `FINAL_READINESS_REPORT.md` §1 for how the two relate.

## 1. Method
- **Questions:** 45, drawn with a fixed seed (`answer_eval_selection.json`)
  after the set was frozen and before any system ran on it.
  - **Answerable (33):** sampled in proportion to question type: 11 factual,
    7 temporal, 6 operative-order, 5 case-identification, 4 discussed-order.
  - **Unanswerable (12):** all of them, 2 per judgment. Each asks for a
    detail the judgment doesn't state, although its topic is present.
  - **Coverage:** all six judgments.
- **System:** the production pipeline, `RAGPipeline.run`, with production
  settings:
  - LLM query rewrite;
  - hybrid LegalBERT + BM25 retrieval, then cross-encoder rerank;
  - an evidence gate at rerank score 0.6;
  - generation with Groq `openai/gpt-oss-20b`;
  - NLI claim verification (`cross-encoder/nli-deberta-v3-small`), which
    removes unsupported claims.

  Every question was asked over the whole library with no case filter, as a
  user asks in chat by default.
- **Isolation:** the index was a copy of production's (corpus `128b1a73…`).
  Questions were paced 30 s apart under the shared Groq quota. There were no
  errors and all 45 were answered.
- **Grading:**
  - **Rubric:** `benchmark_results/heldout_2026-12-08/ANSWER_GRADING.md`,
    written before any answer was read.
  - **Reference:** each answer was graded against the frozen answer key and
    its quoted evidence.
  - **Grader:** **one AI grader (Claude)**. Not blind (only one system ran),
    and not expert-validated. The grades and a note for each answer are in
    `results/answers_run1/grades.json`.
- **Automatic measures** (`build/score_answers.py`, `build/answer_stats.py`):
  - refusal detection;
  - citation tracing against the labelled passages and the cited passage's
    judgment;
  - the production verifier's own verdicts.
- **Intervals:** Wilson 95% intervals. With 33 and 12 questions they are
  wide, and are reported so the numbers aren't over-read.

## 2. Results
### All 45 questions
| Outcome | Count |
|---|---|
| Correct | 16 |
| Partially correct | 6 |
| Incorrect | 1 |
| Unnecessary refusal (answer is in the judgment) | 10 |
| Correctly declined (unanswerable) | 11 |
| Fabricated (unanswerable answered as fact) | 1 |
| Hedged answer to an unanswerable question | 0 |

### Answerable questions (33)
| Measure | Result |
|---|---|
| Correct | **16/33 = 48%** [33%–65%] |
| Correct or partially correct | **22/33 = 67%** [50%–80%] |
| Incorrect | 1/33 = 3% [1%–15%] |
| Unnecessary refusals | **10/33 = 30%** [17%–47%] |
| Correct among the 23 questions it answered | **16/23 = 70%** [49%–84%]; 1 incorrect |

| Type | n | Correct | Partial | Refused |
|---|---|---|---|---|
| factual | 11 | 5 | 3 | 3 |
| temporal | 7 | 4 | 1 | 2 |
| operative_order | 6 | 1 | 2 | 3 |
| case_identification | 5 | 3 | 0 | 1 (+1 incorrect) |
| discussed_order | 4 | 3 | 0 | 1 |

### Unanswerable questions (12)
| Measure | Result |
|---|---|
| Correctly declined | **11/12 = 92%** [65%–99%] |
| Fabricated | 1/12 = 8% [1%–35%] |

How the 12 were declined:
- **9:** the LLM declined, or the verifier replaced a decline (see §4).
- **2:** stopped by the evidence gate.
- **1:** fabricated.

The best decline restated what the judgment does say: hps-14, "the second
petitioner held various high positions in police, but no name is given".

### Main reading
**When ChronoLegal answers, it's usually right and rarely invents things.**
- **Answered questions:** of 23 answered, 16 were correct, 6 partial and only
  1 wrong.
- **Unanswerable questions:** 1 fabrication in 12.
- **Its main weakness is refusing too often:** it refused 30% of answerable
  questions.

## 3. Citations and evidence
Measured on the 23 answered answerable questions.

| Measure | Result |
|---|---|
| Answers with at least one inline citation [n] | 20/23 |
| Cited passages that belong to the question's own judgment | **38/38** |
| Answers citing at least one passage labelled relevant | **19/23 = 83%** [63%–93%] |
| Questions whose evidence (top 5) contained a labelled relevant passage | 30/33 (all answerable, including refusals) |

**Citations are traceable:** every citation pointed into the right judgment,
and most answers cite a passage that an annotator marked as evidence
independently, before the system ran. The annotators were AI (Claude), not
humans.

## 4. The verifier compared with the grades
Counts are of draft claims, before correction.

| Answers graded | Claims SUPPORTED | PARTIALLY_SUPPORTED | UNSUPPORTED | Claims removed |
|---|---|---|---|---|
| correct (16 answers) | 15 | 19 | 7 | 7 |
| partial (6) | 10 | 9 | 8 | 8 |
| incorrect (1) | 3 | 1 | 1 | 1 |
| fabricated (1) | 0 | 2 | 0 | 0 |

- **It over-flags correct answers:** 14 of the 16 correct answers reached
  the user carrying "*(only partly supported by the cited passages)*" marks.
- **Measured on its own, it looks harsh:** its unsupported-claim rate on
  drafts is 23% of 74 claims, and its citation correctness is 0.42 (mean).
  The grades show the answers are much better than that.
- **It doesn't catch the real errors:**
  - the incorrect answer's wrong case name was marked SUPPORTED;
  - the fabrication was only marked "partly supported" and kept.
- **Its effect on outcomes:**
  - **Helped:** hrc-17. It removed "in 1982", an unsupported inference about
    a date the judgment doesn't give.
  - **Hurt:** hdk-04. It removed the only claim of a **correct** draft
    (Baigent's case, 1994 NZLR 667), turning it into a refusal.
  - **Neutral:** hak-12 and hdk-15. It replaced correct "the judgment doesn't
    say" drafts with the standard refusal. The outcome was still correct, but
    it treated a statement of absence as a factual claim.

### Why exactly-correct figures are flagged
Diagnostic: `results/answers_run1/nli_framing_diagnostic.json`. The
production NLI model was rerun offline on the labelled passages, with four
variants of each flagged claim.

| Claim (answer graded correct) | Entailment as written | Framing removed | Cause |
|---|---|---|---|
| hak-10 "The Supreme Court noted that Section 41A … was inserted by Section 6 of the CrPC (Amendment) Act, 2008 (Act 5 of 2009)" | 0.000 | **0.866** | Attribution framing ("The Supreme Court noted that …") |
| hak-05 "The Supreme Court held that a notice … must be served … within two weeks …" | 0.000 | **0.986** | Attribution framing |
| hak-05 "The Court further held that this period may be extended by the SP …" | 0.000 | 0.009 | Depends on the previous sentence ("this period") |
| hak-03 "Section 498-A accounted for 6% … and 4.5% … in 2012, as cited by the Supreme Court …" | 0.000 | 0.000 | Adds framing and context ("in 2012", "as cited by") that the passage doesn't state as such |
| hhk-07 "… a delay of one year … is already 'bad enough' … when discussing under-trials in Bihar" | 0.000 | 0.000 | Adds context ("in Bihar") |
| hhk-07 "The judgment states: 'Even a delay of one year … is bad enough'" | 0.011 | 0.163 | A verbatim quote is still not entailed. Unconfirmed explanation: the sentence spans a passage boundary. |

- **Normalising characters made no difference.** Non-breaking hyphens,
  narrow spaces and bold markers were tested.
- **In every case the verifier's own fact check found all the figures**
  (`fact_coverage` 1.0). The NLI model, trained on general-English sentence
  pairs, withholds entailment from claims phrased as reports about a court or
  a judgment, and from claims that depend on context.

## 5. Why answerable questions were refused (10)
Details in `results/answers_run1/refusals.md`.

| Cause | Count | Relevant passage in the evidence? |
|---|---|---|
| **Evidence gate:** best rerank score < 0.6, so the LLM is never called | 6 | **5 of 6.** Rank 1 for hps-13 (score 0.196), hhk-08 (0.362) and hak-08 (0.577); rank 2 for hps-06; rank 5 for hhk-03. The exception is hrc-05 (0.513). |
| **LLM declined after the gate passed** | 3 | In 2 (hps-11, hrs-06) the answer wasn't in the evidence, so declining was correct for that evidence: a retrieval miss. In hdk-08 the relevant passage was rank 1 (score 0.998) and the LLM still declined. |
| **Verifier removed every claim of a correct draft** | 1 | hdk-04 |

The evidence gate is the largest single cause. Its scores on this sample:
- **Answerable:** 6 of 33 scored below 0.6.
- **Unanswerable:** 2 of 12 scored below 0.6.
- **What it achieved:** it blocked 6 answerable questions to stop 2
  unanswerable ones. Of the 10 unanswerable questions that passed it, the
  LLM or the verifier declined 9.

**This is descriptive only.** A new threshold must not be chosen on this set
(see the final report, improvement 1).

The reranker (`ms-marco-MiniLM-L-6-v2`) was trained on web search queries,
and its scores for legal passages that do answer the question can be low.

## 6. The serious errors
| Question | What went wrong | Type |
|---|---|---|
| hrc-16 (unanswerable) | "Sikkim Congress won the October 1979 election, 31 of 32 seats", quoting the passage about the **April 1974** election. | Temporal mis-attribution stated as fact |
| hdk-03 | Named D.K. Basu, the judgment that *discusses* the Sawinder Singh Grover case, as the case that decided it. | Discussed case attributed to the host judgment |
| hhk-05 | Attributed Pathak J.'s separate opinion to "the court". | Separate opinion attributed to the Court (`order_confusion`) |

All three are attribution errors: who said or decided what, and when. They
are the errors that matter most to a lawyer. They are also what the verifier,
which checks whether text is *supported* rather than *whose* it is, doesn't
catch. On operative and discussed orders specifically there was only 1
confusion in the 6 order questions that were answered (of 10; the other 4
were refused): hdk-06, hrs-07 and hdk-07 kept the other
court's order distinct, correctly.

## 7. Limitations
- **Grading:** one AI grader, not blind, not expert-validated. The grader
  and the annotators that wrote the answer key are the same model family
  (Claude), so their blind spots may be correlated. A second
  grader (ideally a law student) would allow an agreement statistic, for
  example Cohen's κ.
- **Sample:** 45 questions in all (33 answerable, 12 unanswerable). The
  intervals are wide; per-type rows (4–11 questions) are descriptive only.
- **Removed claims:** the 16 claims removed from correct or partial answers
  weren't individually judged. Some may have been genuinely unsupported
  extras.
- **One run:** generation isn't deterministic, so a rerun can differ.
- **Run split:** the run was split by a laptop reboot (9 answers, then 36).
  It used the same image, index copy and settings throughout. The image's
  code commit wasn't recorded (`image_code: unknown`); the image was built
  from the working tree including the 3 uncommitted backend changes.
- **Diagnostic sample:** 6 claims from 4 answers. It identifies causes but
  doesn't measure how common each one is.
- **Corpus no longer live (added 2026-12-10):** the index copy held 1,486
  passages over 6 judgments (`FREEZE.json`). The live index now holds 1,362
  passages over 5 judgments, so these results describe the evaluated corpus,
  not the system now running (`FINAL_PRE_RELEASE_AUDIT.md`, P1-5).
- **Path measured (added 2026-12-10):** the run used `RAGPipeline.run`, not
  the streaming path the chat UI uses. In the UI an unverified draft is
  shown while the answer streams and replaced when verification finishes;
  if verification raises an error, the draft is saved with no verification
  record (audit P1-12).
- **Verifier scope (added 2026-12-10):** "removes unsupported claims" in §1
  holds only within these limits: at most 15 claims per answer are checked
  (`MAX_CLAIMS`, `verifier.py:80`); "does not provide/state" sentences are
  skipped (`_NOT_STATED`, `claims.py`); support may come from any retrieved
  passage, not the cited one (draft citation correctness 0.417,
  `results/answers_run1/summary.json`); partly supported claims are kept
  (hrc-16's fabrication passed as 2 such claims, §4); and a lexical fallback
  without negation handling is used if the NLI model fails to load (audit
  P1-6 to P1-9).

## 8. Reproduce
From `benchmark_results/heldout_2026-12-08/`:

1. **Generate answers** inside the backend container (uses the Groq quota):
   ```
   CHROMA_PERSIST_DIRECTORY=<index copy> python -I build/run_answer_eval.py \
       <heldout_dir> <heldout_dir>/answer_eval_selection.json <out_dir> --pause 30
   ```
2. **Score** (no LLM):
   ```
   python -I build/score_answers.py . <out_dir> <out_dir>/grades.json
   python -I build/answer_stats.py . <out_dir>
   python -I build/investigate_refusals.py . <out_dir> <out_dir>/refusals.md
   ```

Grades are produced by a person (or grader) following `ANSWER_GRADING.md`.
