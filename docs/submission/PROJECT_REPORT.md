# ChronoLegal: verifiable question answering and temporal analysis for Indian court judgments

Project report, 2026-12-10. Code: `main` branch of this repository.

## Abstract

Legal research assistants built on large language models can produce fluent answers that cite the wrong passage, attribute a dissent or a lawyer's argument to the Court, or get the order of events wrong. ChronoLegal is a research prototype that addresses these three failure modes for Supreme Court of India judgments:

- **Hybrid retrieval:** BM25 and LegalBERT dense search, fused by reciprocal rank and reranked by a cross-encoder.
- **Claim verification:** each answer claim is checked against the retrieved passages with a natural-language-inference model, a key-fact check and a speaker check.
- **Rule-based temporal knowledge graph:** events in a judgment are linked to their source sentences, and chronology questions are answered deterministically.

**Results.** On a frozen held-out set of 78 questions over 6 judgments, the hybrid retriever reached Recall@10 0.643 against 0.562 for BM25 (paired difference +0.081, 95% CI +0.039 to +0.125). On 45 held-out answer questions:
- 16 of 33 answerable questions were answered correctly, 6 partly correctly, 1 incorrectly, and 10 refused;
- 11 of 12 unanswerable questions were declined.

The relevance labels and grades are AI-produced and have not been validated by legal experts.

## 1. Problem

A legal answer is useful only if a reader can check it. Three problems make generated answers hard to trust:

1. **Wrong evidence.** The cited passage does not state the claim.
2. **Wrong speaker.** A dissent, a party's submission or an affidavit is reported as the Court's holding.
3. **Wrong chronology.** Dates and the order of events are misread, especially when a judgment restates one event with two different dates.

## 2. Objectives

- Retrieve the passages that answer a question, and show them as citations.
- Check each claim of a generated answer against those passages, and remove or mark what is not supported.
- Decline when the corpus does not contain the answer.
- Extract a timeline of events with their source sentences, and answer chronology questions without a language model.
- Keep each user's uploaded judgments private.
- Evaluate retrieval and answers on a frozen held-out set, and report the limits honestly.

## 3. System overview

Full detail: `ARCHITECTURE.md`.

| Part | Method |
|---|---|
| Retrieval | BM25 + `nlpaueb/legal-bert-base-uncased` dense search, reciprocal-rank fusion, reranked with `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Evidence gate | Declines when the best evidence scores below 0.6 |
| Generation | Hosted LLM (`openai/gpt-oss-20b` via Groq); numbered passages; mandatory `[n]` citations |
| Verification | Claim splitting; NLI entailment (`cross-encoder/nli-deberta-v3-small`) on 1–3 sentence windows; key-fact coverage (dates, amounts, names, provisions); speaker check (Court / dissent / party); correction of the answer |
| Temporal | Rule-based event extractor (`rule-1.4`); source attribution; date-conflict detection; case graph (v2); deterministic QA |
| Application | FastAPI, PostgreSQL, ChromaDB, Redis; React + TypeScript frontend; Docker Compose |

## 4. Methodology

### 4.1 Held-out evaluation set

Source: `benchmark_results/heldout_2026-12-08/DATASET_CARD.md`.

- **Corpus snapshot:** 6 Supreme Court of India judgments, 1,486 passages. The snapshot is frozen with a corpus hash.
- **Retrieval set:** 78 answerable questions with 324 graded relevance labels. Grade 2 means the passage states the answer; grade 1 means it states a necessary part.
- **Answer set:** 45 questions (33 answerable, 12 unanswerable), with answer keys and verbatim evidence quotes.
- **Annotation:**
  - One AI annotator (Claude) per judgment wrote the questions and labels, following a written brief.
  - The labels are not expert-validated.
  - Label confidence: 62 questions high, 16 medium, none low.

### 4.2 Retrieval ablation

- Four configurations: BM25, dense, hybrid fusion without the reranker, and the full hybrid with the reranker.
- All four ran with the production code on the frozen snapshot.
- Paired bootstrap 95% confidence intervals were computed over the questions.

### 4.3 Answer evaluation

- One run of the production pipeline (non-streaming) over the 45 questions.
- The answers were graded by an AI grader (Claude) against the frozen keys.
- The rubric was written before any answer was read (`ANSWER_GRADING.md`).
- The grader was not blind: only one system was run.

## 5. Results

All figures are traceable to files in `benchmark_results/heldout_2026-12-08/results/`.

### 5.1 Retrieval

Source: `retrieval/REPORT_TABLES.md`.

| Configuration | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Hit@10 | Median latency |
|---|---|---|---|---|---|---|
| BM25 | 0.449 | 0.562 | 0.714 | 0.535 | 71/78 | 8 ms |
| Dense (LegalBERT) | 0.250 | 0.317 | 0.434 | 0.294 | 47/78 | 99 ms |
| Hybrid fusion | 0.460 | 0.549 | 0.688 | 0.521 | 69/78 | 114 ms |
| **Hybrid + reranker** | **0.582** | **0.643** | **0.854** | **0.666** | **75/78** | 350 ms |

Paired differences:
- Hybrid + reranker against BM25:
  - Recall@10: +0.081 (95% CI +0.039, +0.125);
  - MRR@10: +0.140 (+0.068, +0.216).
- Effect of the reranker on Recall@10: +0.094 (+0.053, +0.140).

Dense retrieval alone is weaker than BM25 on this corpus. The gain comes from combining the two lists and reranking them.

### 5.2 Answers

Source: `answers_run1/summary.json`.

| Answerable (n = 33) | Count |
|---|---|
| Correct | 16 |
| Partly correct | 6 |
| Incorrect | 1 |
| Refused although answerable | 10 (30%) |
| A gold passage was among the evidence | 30/33 |
| Citations pointing to the right judgment (mean share) | 1.0 |
| Draft citation correctness (NLI, mean) | 0.417 |

| Unanswerable (n = 12) | Count |
|---|---|
| Declined | 11 |
| Fabricated an answer | 1 (hrc-16) |

Median latency per answer: 2.6 s over all 45 questions; 2.8 s over the 33 answerable ones. This was measured on one laptop with a free-tier hosted LLM.

### 5.3 Temporal analysis

The temporal engine has **not** been validated on held-out data:
- Development set: relation accuracy 28/33, lenient event F1 0.935.
- Small held-out check (6 relations, one judgment): relation accuracy 1/6, F1 0.308.

No improvement may be claimed. Rudul Sah is in the development set, so the demo questions on it are in-sample.

On the Rudul Sah judgment, the system now:
- says the release was directed by the Law Department of the Government of Bihar, an executive authority, not by a court;
- names the Supreme Court of India as the court that decided the case;
- reports the two dates given for the acquittal as a possible conflict, instead of ordering them.

These are checked by automated tests and on the live system (`docs/research-readiness/P0_P1_REMEDIATION_REPORT.md`, section 9).

### 5.4 Software quality

On 2026-12-10, on the local `main` branch:
- **Backend:** 1,263 unit tests passed, 18 skipped (they need `bash`), 0 failed. 40 API and integration tests need a test database and were not run locally.
- **Frontend:** 397 tests passed; type-check and lint are clean.

## 6. Discussion

- **Retrieval.** Hybrid retrieval with reranking is clearly better than BM25 on this set; the confidence intervals exclude zero.
- **Answers.**
  - Citations always pointed to the right judgment.
  - 30% of answerable questions were refused. In most of the refusals caused by the evidence gate, the correct passage had been retrieved. The gate is conservative and is not yet calibrated.
  - One unanswerable question received a fabricated answer that verification did not remove.
- **Verification.**
  - It catches attribution errors that entailment alone misses: a dissent offered as support for "the Court held" was rejected even at entailment 0.995.
  - The small NLI model also marks many correct paraphrases as only partly supported.

## 7. Limitations

The full list is in `KNOWN_LIMITATIONS.md`. In summary:

- **Data:** small corpus (6 judgments); AI-written labels and AI grading, not validated by legal experts; one run of one system.
- **Live system ≠ evaluated snapshot:** the live system indexes 5 judgments (1,362 passages), not the evaluated snapshot.
- **Unverified result files:** the result files are not yet in the Git repository.
- **Verification gaps:** only the first 15 claims of an answer are verified; a claim may be supported by a passage other than the one it cites; the streamed draft is visible before verification.
- **Temporal:** extraction is rule-based and was not validated on held-out data. Operative orders such as compensation are not extracted as events.
- **No user study:** only the protocol exists.
- **Not legal advice:** ChronoLegal does not give legal advice, does not replace a lawyer, and has not been validated by lawyers.

## 8. Ethics and privacy

- Uploaded judgments are visible only to their uploader.
- Answers state their evidence and decline when it is insufficient.
- The interface tells users to verify answers against official sources.
- Secrets stay out of the repository.

## 9. Future work

- Calibrate the evidence gate on development data, to reduce refusals.
- Require support from the cited passage itself, and re-point citations when another passage supports the claim.
- Verify all claims, and hold the streamed text until verification finishes.
- Extract operative orders.
- Re-evaluate the temporal engine on a larger held-out set.
- Have legal experts review the labels and grades.
- Run the user study.

## References

1. S. Robertson and H. Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond," *Foundations and Trends in Information Retrieval*, 2009.
2. I. Chalkidis et al., "LEGAL-BERT: The Muppets straight out of Law School," *Findings of EMNLP*, 2020.
3. G. V. Cormack, C. L. A. Clarke and S. Büttcher, "Reciprocal Rank Fusion outperforms Condorcet and individual rank learning methods," *SIGIR*, 2009.
4. R. Nogueira and K. Cho, "Passage Re-ranking with BERT," arXiv:1901.04085, 2019.
5. P. He, J. Gao and W. Chen, "DeBERTaV3," *ICLR*, 2023.
6. P. Lewis et al., "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," *NeurIPS*, 2020.
7. *Rudul Sah v. State of Bihar*, (1983) 4 SCC 141, Supreme Court of India.
