# Phase 2 — Legal answer accuracy and evidence reliability

Status: implemented locally, uncommitted. Date: 4 December 2026.
Scope: judgment attribution, compensation (monetary) questions, and claim verification.
Everything was run locally: the local PostgreSQL QA database and a copy of the local Chroma index.
Production was not accessed. No migrations were run. No `.env` file or credential was changed.
No Groq calls were made; the LLM was stubbed or replayed.

## 1. Known failures and root causes

Each root cause below was established from stored answer drafts (read-only, QA account, public demo judgments) and from retrieval probes. None was established from the LLM alone.

| Failure | Root cause | Stage |
|---|---|---|
| "Which judgment laid down …, and in which year?" refused 2 of 3 times | (a) 9 of 10 stored drafts named the right judgment, D.K. Basu v. State of West Bengal, 18 December 1996. The verifier removed those claims as UNSUPPORTED because the case name and decision date sit in the chunk **metadata**, not in the passage text, and entailment against the bare passage was about 0. The answer then became a refusal. (b) In a single-turn question, the frame words "Which judgment …, and in which year?" lowered the reranker score of the right passages from 0.994 to 0.505, below the 0.6 relevance gate. | Verification; reranking and gate |
| Wrong passages for some phrasings | The same frame effect as (b). For a payment question, the passage that states the order ("the State must pay to the petitioner a further sum of Rs. 30,000") never contains the word "compensation", so neither the dense search nor BM25 retrieves it for "What compensation …". | Retrieval |
| "No compensation ordered" | Across the whole corpus, the order passages of Rudul Sah never entered the 16-candidate pool. With retrieval scoped to the judgment, they were reranked 7th and 25th, so they were not among the 5 passages the LLM sees. The LLM inferred from their absence that no compensation was ordered. The verifier then kept the claim "did not order any compensation" as PARTIALLY_SUPPORTED, because the word-overlap rule can mark a claim partial even when entailment is 0.001. | Retrieval → generation → verification |
| Unsupported-claim recall about 77% | On the 39-claim gold set, the 3 missed unsupported claims are two entity swaps (v08, v25) and one date change (v17). The NLI model scores them as neutral. The verifier had no source of trusted facts to check names and dates against. | Verification (model limit) |
| Held-out temporal extraction 0.31 | Not investigated further and not tuned. The held-out set is spent, and Phase 2 did not change temporal extraction. | — |

## 2. Fixes

1. **Judgment metadata as trusted evidence for attribution** (`verification/attribution.py`, `verifier.py`).
   - A claim that names a retrieved judgment is checked against that judgment's metadata (case name and ISO decision date).
   - A name or date that matches the metadata is no longer counted as "missing from the passage".
   - The NLI premise is also scored with a metadata header ("Judgment: X, decided on D. …"), but only for passages that come from the judgment the claim names.
   - A judgment that is only quoted inside another judgment gets no metadata support. This keeps "established in" apart from "cited in", and a name the metadata does not support is not accepted.
   - A decision date that differs from the metadata is UNSUPPORTED (contradicted). This applies only when the date is stated as the decision date ("delivered on", "decided on", or right after the case name). Other dates, such as "the order dated 30 August 1968", are left alone.
2. **Negative statements need a passage that states them** (`verifier.py`). A claim of the form "did not order / award / contain …" can no longer be marked PARTIALLY_SUPPORTED by word overlap. Without entailment it is UNSUPPORTED, with the reason "unverifiable". Missing evidence is treated as missing, not as proof that the claim is false.
3. **Why a claim is unsupported** (`verifier.py`). Each claim now carries:
   - `unsupported_reason`: `contradicted` (a passage the claim relies on contradicts it, or the date conflicts with the metadata) or `unverifiable` (no evidence either way);
   - `claim_type: "attribution"` and an `attribution` block with source `judgment metadata`, the case and date, and a date check.

   The summary counts both reasons. These are new fields only; existing fields and citations are unchanged.
4. **Monetary retrieval** (`ai/monetary.py`, `rag_pipeline.py`).
   - A payment question also searches with payment wording ("order to pay a sum of Rs. …").
   - The results are appended **after** the unchanged base pool, so the order of existing candidates does not change.
   - After the relevance gate, at most 2 passages that state an amount are added. They come only from judgments already in the top passages, are labelled "amount evidence" and are cited like any other document.
5. **Attribution question frames** (`ai/question_frames.py`, `rag_pipeline.py`). For "Which judgment / In which case … and in which year?", the topic alone is also searched and reranked. The rerank score is the maximum over the question and the topic. Other questions are scored exactly as before.
6. **Answer prompt** (`prompt_templates.py`, `LEGAL_QA_SYSTEM`).
   - Attribution and years come from the document headers. "Laid down" is used only for the judgment the document comes from; otherwise the answer says "refers to" or "relies on".
   - Amounts are stated only with a citation and exactly as written.
   - What a court ordered, what it only discussed and what a party asked for are kept apart.
   - The answer never concludes that something was NOT ordered just because the passages do not mention it.

## 3. Files changed

| File | Change |
|---|---|
| `backend/app/services/verification/attribution.py` | new, 145 lines |
| `backend/app/services/verification/verifier.py` | +97 / −13: metadata attribution, the negative-statement rule, `unsupported_reason` |
| `backend/app/services/ai/monetary.py` | new, 49 lines |
| `backend/app/services/ai/question_frames.py` | new, 40 lines |
| `backend/app/services/ai/rag_pipeline.py` | +93 / −17: retrieval expansion, rerank by topic, amount evidence, judgment date passed to the verifier |
| `backend/app/services/ai/prompt_templates.py` | two rule sections (+19 lines) |
| `backend/tests/unit/test_retrieval_latency.py` | one assertion generalised: every concurrent dense call sees the lexical lookup in flight |
| `backend/tests/unit/test_answer_accuracy.py` | new, 33 regression tests |

The Phase 1 and 1B privacy code (`access.py`, chat endpoints, websocket) was **not** changed in Phase 2.

## 4. Regression tests

`backend/tests/unit/test_answer_accuracy.py` has 33 tests. They use a scripted NLI fake, a fake reranker and fake store and search functions, and need no models or network. The observed failures they cover:

- a correct attribution whose name and date appear only in the metadata → SUPPORTED; the same claim without metadata → UNSUPPORTED (unverifiable);
- a judgment cited inside another judgment → no metadata support;
- a wrong decision date → UNSUPPORTED, contradicted; "order dated 30 August 1968" → not a conflict;
- "did not order any compensation for Rudul Sah" against the real order text → contradicted;
- the same claim backed only by word overlap → UNSUPPORTED, unverifiable; a positive claim with the same overlap → still PARTIAL; an embedded negation → still PARTIAL; the lexical baseline is unchanged;
- `contradicted` only when the contradicting passage is one the claim cites; summary counts;
- detection of monetary questions and amounts; expansion results appended after an unchanged pool; no extra search for other questions;
- amount evidence: at most 2 passages, only from top judgments, numbered after the existing documents;
- attribution topic extraction; the rerank score of an attribution question uses its topic; other questions are unchanged;
- the prompt rules are present, and the pipeline passes the judgment date to the verifier.

**Mutation check.** Each fix was switched off in memory (a pytest plugin, no file changes), and the tests guarding it then failed:

| Fix switched off | Failing tests |
|---|---|
| attribution | 3 |
| negative rule | 1 |
| topic rerank | 1 |
| monetary expansion | 5 |

## 5. Test suites

| Suite | Result |
|---|---|
| Unit + API | **1023 passed, 34 skipped** |
| Integration (local PostgreSQL 16 test DB) | **23 passed, 1 skipped** |
| Privacy-related unit tests (`-k "privacy or access or isolation or scope"`) | **96 passed** |

These include the 15 legacy-chat privacy tests and the SQL privacy integration test.

Note: when my local QA environment script is loaded, two `test_config.py` production tests fail. The script exports a local `http://` `FRONTEND_URL`, and that value reaches the newer "Google sign-in needs https in production" check. Without that script, all 12 config tests pass. This comes from the test environment, not from the code.

## 6. Before / after evaluation

**Code identifiers.** The working tree is identified as HEAD + sha256 of the tracked diff + sha256 of untracked code files, over `backend/app`, `benchmarks`, `scripts` and `tests`.
- Baseline: `5980ad0+diff:04f27c16c625+untracked:eb7714cf6ec6`. This is the tree at the start of Phase 2 and includes the uncommitted Phase 1B privacy filter.
- Final: `3f7cf69+diff:901445c85f45+untracked:392b70848608`. HEAD moved because the repository owner made frontend and docs commits in the meantime.

**Models and configuration.**
- Embeddings: LegalBERT (`./.model_cache/legalbert`).
- Reranker: `cross-encoder/ms-marco-MiniLM-L-6-v2` (int8).
- NLI: `cross-encoder/nli-deberta-v3-small`.
- LLM, as configured: `groq:openai/gpt-oss-20b`, temperature 0.1. It was not called in any evaluation below.
- Retrieval settings: HYBRID_SEARCH on, RRF k 60, BM25 candidates 10, TOP_K_RETRIEVAL 6, TOP_K_RETRIEVAL_SCOPED 200, TOP_K_RERANK_SCOPED 60, TOP_K_RERANKED 5, SIMILARITY_THRESHOLD 0.6.
- Corpus: the local Chroma copy, 1,486 passages from 6 judgments.

### 6.1 Replay of stored answer drafts (development data)

- 110 stored drafts from the QA account, with 412 claims, re-verified offline. The passages were reloaded by chunk id; 26 cited passages could not be reloaded.
- **The fixes were designed on these drafts.** This is development evidence, not a held-out result. Whether a claim is actually correct was judged by me (AI), not by a lawyer.

| | Baseline | Final |
|---|---|---|
| Answers reduced to a refusal by verification | 13 / 110 | 6 / 110 |
| SUPPORTED claims | 280 | 285 |
| PARTIALLY_SUPPORTED claims | 65 | 69 |
| UNSUPPORTED claims | 67 | 58 |

- Refusals that disappeared: 10, all correct D.K. Basu attribution answers ("Which judgment laid down …", "When was that case decided?").
- New refusals: 3. These are the answers whose main claim was "the Court did not order compensation". Those claims are now UNSUPPORTED (contradicted).
- Status changes:
  - 10 UNSUPPORTED → PARTIAL;
  - 2 UNSUPPORTED → SUPPORTED;
  - 3 PARTIAL → SUPPORTED;
  - 3 PARTIAL → UNSUPPORTED (exactly the three false "no compensation" claims).
- No other claim changed status.

### 6.2 Claim-verification gold set (39 claims)

- `run_research_eval.py verification`. The labels are AI-drafted and **not human-validated**.
- Results were identical before and after.

| Method | Accuracy | Macro-F1 | Unsupported detection (precision / recall / F1) |
|---|---|---|---|
| NLI, baseline | 0.846 | 0.812 | 0.833 / 0.769 / 0.800 |
| NLI, final | 0.846 | 0.812 | 0.833 / 0.769 / 0.800 |
| Lexical, both | 0.641 | 0.544 | 1.000 / 0.231 / 0.375 |

- This set has no attribution claims grounded in metadata and no negative-outcome claims of the observed kind, so the new rules have nothing to act on here. They also did not change any other gold claim.
- The 3 misses (v08, v25, v17) remain. They were deliberately not tuned, because 39 claims is too few to tune against without overfitting.

### 6.3 Retrieval benchmark (30 questions, dataset v2)

- Query rewrites were replayed from the stored file, with 1 trial.
- Baseline here means the final code with the new retrieval paths switched off in memory.

| | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Candidate recall | Median latency |
|---|---|---|---|---|---|---|
| Baseline | 0.478 | 0.587 | 0.769 | 0.589 | 0.636 | 492 ms |
| Final | 0.478 | 0.587 | 0.769 | 0.588 | 0.645 | 493 ms |

- The benchmark questions barely touch monetary or attribution phrasing, so this mainly shows that existing retrieval was **not harmed**.
- Latency comes from a single trial.

### 6.4 What the LLM would receive

The real `run()` and `stream()` code ran with the LLM stubbed (`p2_context_probe.py`). The results were identical for run and stream.

- "What compensation did the Supreme Court order for Rudul Sah?":
  - before: the Rs. 30,000 order passage was never in context;
  - after: it is in context for the whole corpus and for the Rudul Sah judgment, with 2 amount-evidence documents.
- These questions also get the order passage now:
  - "How much compensation was awarded to Rudul Sah?";
  - "What did the court order the State to pay him / the petitioner?";
  - "What did the Supreme Court say about compensation for illegal detention?";
  - "Which judgment held that compensation can be awarded under Article 32 …, and when?"
- "Which judgment laid down the requirements police must follow when arresting a person, and in which year?" (single turn): before, it was refused at the gate; after, it passes with D.K. Basu in context.
- "Which judgment decriminalised consensual same-sex relations …?" (not in the corpus): still refused.
- The safeguards control question is unchanged (5 documents, D.K. Basu).

## 7. Remaining limitations

- **The prompt changes are not validated against the live LLM.** To save the Groq quota, no generation was run. The retrieval and verification effects above do not depend on the LLM. Whether the model now states "Rs. 30,000" correctly still needs a small live check.
- **Most corrected attribution claims become PARTIAL, not SUPPORTED.** They show the "(only partly supported)" marker. One correct D.K. Basu draft is still UNSUPPORTED: the best-matching passage was the cover page, with entailment 0.13.
- **The relevance gate is weak.** "What compensation was awarded in Navtej Singh Johar …" (not in the corpus) scores 0.94 and is answered from other judgments. Amount evidence is then drawn from those judgments: 2 passages from judgments the question did not name. The prompt requires the answer to attribute each passage through its header, but this has not been tested live.
- **Follow-up anchoring.** A follow-up question can still drift from the judgment under discussion. This is not addressed in this phase.
- **Unsupported-claim recall stays at 0.769 on the gold set.** Entity swaps and date changes inside a passage's own text remain the NLI model's weak spot. Metadata checking only helps for the judgment's own name and decision date.
- **The held-out temporal score of 0.31 is unchanged and was not re-run.** That set is spent and was not used for tuning.
- **Evidence base.**
  - The replay is development data, with AI correctness judgments.
  - The gold labels are AI-drafted and not human-validated.
  - 26 replay passages could not be reloaded.
  - The corpus has 6 judgments.
  - Latency figures come from single trials.
  - None of this should be presented as a validated accuracy improvement without human review of the labels.
- **New API fields.** Verification results now include `unsupported_reason`, `claim_type` and `attribution`. These are additive. The frontend does not display them yet.

## 8. Reproducing

All scripts are scratch tooling outside the repository. Set `PYTHONPATH=backend` and use the QA environment.

| Step | Command or script |
|---|---|
| Replay | `p2_replay.py <replay_set.json> <out.json>`; compare two runs with `p2_compare.py <a> <b>` |
| Gold set | `scripts/run_research_eval.py verification --out <dir>` |
| Retrieval | `p2_bench.py baseline\|new --dataset benchmark_results/retrieval_2026-10-12_v2/dataset/questions.json --replay-rewrites …/exp_A2_end_to_end_llm_rewrite/rewrites.json --systems hybrid --out <dir>` |
| Context | `p2_context_probe.py` (LLM stubbed) |
