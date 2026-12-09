# Research evidence: what can be quoted, and how (2026-12-04)

**For:** the project team, writing the IEEE description, the final-year
report and the viva.

**Rule:** quote only rows marked **Reproduced**, always with the sample size
and the label status. No existing result file was changed. The reproduction
ran on the isolated local stack and wrote to a scratch folder. Its
provenance, listed below, should be copied into the repo when the Git plan is
approved.

## 1. Status of every result

| Result | Source | Status | Sample size | Quote? |
|---|---|---|---|---|
| Temporal extraction, relations and QA (development) | `research_2026-12-01_final/temporal_eval.json` | **Reproduced 2026-12-04, identical** | 3 judgments; 38 events; 33 relations; 20 questions | Yes, labelled "development (tuned on)" |
| Temporal extraction, relations and QA (held-out) | same | **Reproduced, identical** | 1 judgment; 6 events; 6 relations; 6 questions | Yes, always next to the development row |
| Synthetic temporal test | same (seed 2027) | **Reproduced, identical** | 40 generated documents; 270 questions | Only as "logic test" |
| Claim verification (NLI vs lexical) | `verification_eval.json` | **Reproduced, identical** (latency differs) | 39 claims | Yes |
| Retrieval baselines (BM25 / dense / hybrid) | `retrieval_baselines/` | Preliminary: not re-run since the code changed | 30 questions, 200 relevant passages | Only as "preliminary"; not held-out |
| End-to-end ablation C1–C5 | `ablation_eval.json` | Preliminary: needs the LLM; not re-run on the current code | 18 questions | Only as "preliminary, development set" |
| Demo reliability runs (this sprint) | `scratchpad/qa/demo_reliability*.json` | Informal check, not an evaluation | 3 runs × 11 questions | No; used only to choose demo questions |

**Reproduction provenance:**
- Code: commit `3df5b01` plus uncommitted working-tree changes (14 files
  under `app/`, `benchmarks/`, `scripts/` at the time of the run).
  `git_dirty` in the output files is wrong (a known bug), so this note is the
  record.
- Gold files: SHA-256 hashes recorded in `repro_2026-12-04/gold_sha256.txt`.
- Command:
  `python scripts/run_research_eval.py temporal --seed 2027` and
  `... verification`.
- Index: an identical copy of the production Chroma index (hashes checked
  earlier).

## 2. Numbers to quote (with 95% Wilson intervals from the counts)

| Measure | Development | Held-out |
|---|---|---|
| Event extraction F1 (lenient) | 0.935 (36 TP, 3 FP, 2 FN) | 0.308 (2 TP, 5 FP, 4 FN) |
| Relation accuracy | 28/33 = 0.85 [0.69, 0.93] | 1/6 = 0.17 [0.03, 0.56] |
| Temporal QA accuracy | 17/20 = 0.85 [0.64, 0.95] | 3/6 = 0.50 [0.19, 0.81] |

| Claim verification (39 claims) | Accuracy | Macro-F1 | Unsupported P / R / F1 |
|---|---|---|---|
| NLI | 33/39 = 0.85 [0.70, 0.93] | 0.81 | 0.83 / 0.77 / 0.80 |
| Lexical baseline | 25/39 = 0.64 [0.48, 0.77] | 0.54 | 1.00 / 0.23 / 0.38 |

The intervals are wide because the sets are small. Say so.

## 3. Overlaps and leakage (must be disclosed)

- **Who wrote what:** the same AI-assisted process wrote the system and the
  gold labels, and had seen the extractor's output on the development
  judgments.
- **Where fixes came from:** extractor and reasoning fixes were made after
  failure analysis on the development judgments. Run 1 to the final run
  (F1 0.853 → 0.935) is development tuning, not an improvement on unseen
  data.
- **End-to-end questions duplicate the temporal QA set:** 11 of the 18 are
  the same or nearly the same as temporal QA development questions, and a
  12th is close.
- **Other question overlaps:** end-to-end ↔ claims has 5 near-matches;
  temporal QA ↔ claims has 5.
- **Retrieval v2 was used for tuning:** it was described as held-out but was
  used to choose the rerank cap, so it is now a validation set. Retrieval v1
  was used for tuning from the start.
- **The held-out judgment is now spent:** its failure analysis is published,
  so it can no longer be used to guide extractor fixes. **Do not tune
  anything on it.**
- **Fresh material:** two indexed judgments (Prakash Singh and R.C. Poudyal)
  appear in no temporal, claim or end-to-end dataset. They are candidates for
  a new held-out test after submission, but not for retrieval (they are in
  retrieval v2).

## 4. Labels

- All 166 gold items are **AI-drafted and not yet human-reviewed**. Every
  gold file says `"annotation_status": "DRAFT - NOT HUMAN-VALIDATED"`.
- If the project author reviews them, report it as "reviewed by the project
  author (not independent)", with the counts of confirmed, corrected,
  uncertain and unreviewed items. See `REVIEW_WORKFLOW.md`.

## 5. Optional before submission: re-run the ablation on the current code

- It needs the LLM: about 90 calls and roughly 20–30 minutes with the
  built-in pauses, on the isolated stack.
- It writes a new folder only.
- If it is done, replace §6.2 of `IEEE_SUBMISSION.md` with the new numbers.
  The new numbers must carry the same caveats: development set, overlapping
  questions, automatic scoring.

## 6. Answer accuracy (Phase 2 and 2b, added 2026-12-05)

Full reports:
- `docs/research/PHASE_2_ACCURACY.md`
- `docs/research/PHASE_2_LIVE_VALIDATION.md`
- `docs/research/PHASE_2B_ORDER_ATTRIBUTION.md`

Code: commits `a8d5b3e` (Phase 2) and `f73095e` (Phase 2b).

**Keep the four kinds of evidence apart:**

| Kind | What it is | Result | Quote? |
|---|---|---|---|
| **Offline regression tests** | Unit tests with scripted models, on the committed code | 33 Phase 2 + 57 Phase 2b tests pass. Full backend unit + API: 1080 passed, 34 skipped. Integration: 23 passed, 1 skipped (2026-12-05). | Yes, as "tests pass". This is not an accuracy figure. |
| **Stored-answer replay** | 110 stored answer drafts (412 claims) re-verified offline. **The fixes were designed on these drafts.** | Answers reduced to a refusal: 13 → 6 of 110. The 3 false "no compensation ordered" claims are now removed. Unchanged by Phase 2b. | Only as "development replay", with AI correctness judgments |
| **Live-model spot checks** | Groq `gpt-oss-20b`, one run per question, with questions and criteria written down before the run | Phase 2: 3 of 5 pass (Q2 misattributed a recounted order). Phase 2b: 5 pass, 2 partial, 0 fail, out of 7. | Only as "small live spot check (n = 5, n = 7)". The 7-question run used the code **before** the final follow-ups and is kept as a fixed record. It was not rerun. |
| **Human-reviewed results** | — | **None.** No lawyer or person has reviewed any of these answers or labels. | Never describe them as human-validated |

The 39-claim gold set gave identical results before and after Phase 2 and 2b: accuracy 0.846, unsupported-claim recall 0.769. **Do not quote an accuracy improvement.**

**Known limitations to state alongside any of the above:**
- **F3:** correct statements that an amount was *not* ordered can be removed by the NLI step.
- **F4:** "the wife alleged X" can be stated as fact, and an invented purpose was not caught.
