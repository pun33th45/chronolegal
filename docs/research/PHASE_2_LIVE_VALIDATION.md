# Phase 2 — final live LLM validation

Date: 4 December 2026. Status: **3 of 5 questions pass, 2 fail.**
The failures expose an attribution error that Phase 2 itself makes possible (§3). This was a limited spot check and is not an independent evaluation. The five questions are close to the development examples, and nothing was tuned on them.

## 1. Setup

- **Code.** Working tree `3f7cf69+diff:901445c85f45+untracked:392b70848608`. This is the Phase 2 final tree, uncommitted.
- **Models.**
  - LLM: Groq `openai/gpt-oss-20b`, temperature 0.1, max_tokens 2048, reasoning effort low.
  - Retrieval and verification: LegalBERT embeddings + BM25 with RRF fusion; reranker `ms-marco-MiniLM-L-6-v2` (int8); NLI verifier `nli-deberta-v3-small`.
- **Path.** `RAGPipeline.stream()` with conversation history, the path the chat page uses. The shown answer is computed exactly as the `/chat/stream` endpoint saves it: invalid markers stripped, then replaced by the verified answer when one exists.
- **Data.**
  - Corpus: the local Chroma copy (6 judgments, 1,486 passages), whole corpus, no case filter.
  - Database: local QA PostgreSQL.
  - Out of scope: production; `.env` files and credentials (not changed); migrations; commits.
- **Safety controls.**
  - Groq SDK retries set to 0 (checked: the default client has 2).
  - Token usage recorded for every call.
  - A hard budget of 40,000 tokens, checked before each call.
  - A 62 s pause between calls to respect the per-minute limit.
  - Stop on the first error, with no retry.
- **Pre-registration.** The questions, conversation structure and pass criteria were written down before the first live call: `scratchpad/qa/p2_live_criteria.md`, 22:30 IST.
  - Conversation A: Q1, then the follow-up Q5.
  - Conversation B: Q2, then the follow-up Q3.
  - Q4 on its own.
- **Raw outputs.** `scratchpad/qa/p2_eval/final/live_validation.json` and `live_validation_q5_rerun.json`.

### Harness incident (disclosed)

- The first run capped the number of Groq calls at 7. I assumed that a single-turn question makes no query-rewrite call, but it does make one. Q1 to Q4 therefore used all 7 calls.
- Q5's rewrite call hit the cap. The app's rewriter catches every exception, so it fell back to "previous question + follow-up". That query was refused at the relevance gate in 0.8 s, and **no Groq request was ever sent for Q5**.
- That refusal is a harness artefact, not a result. Q5 was rerun once, with the same question and Conversation A's saved Q1 answer as history, a cap of 2 calls, and a stop signal the app cannot swallow.
- Nothing else was rerun, and no request was retried.

**Tokens:** 9 Groq calls, **10,935 tokens** in total (run 1: 8,431 over 7 calls; Q5 rerun: 2,504 over 2 calls), against a budget of 40,000.

## 2. Results

| # | Question (exact) | Result |
|---|---|---|
| Q1 | Which judgment established the relevant D.K. Basu legal principle, and in which year? | **PASS** |
| Q2 | What compensation/payment did the State have to make in D.K. Basu? | **FAIL**: misattribution |
| Q3 | (follow-up to Q2) What amount was ordered, and which source passage supports it? | **FAIL**: refusal shown, after a false "no amount" draft was removed |
| Q4 | Which judgment decriminalised consensual same-sex relations between adults in India, and in which year? | **PASS**: refused |
| Q5 | (follow-up to Q1) What did that judgment require the police to tell a friend or relative of the arrested person? | **PASS** (rerun, see §1) |

**Latency.** Pauses are excluded. The first question in each process includes loading the models.

| | Q1 | Q2 | Q3 | Q4 | Q5 |
|---|---|---|---|---|---|
| End to end | 39.2 s (cold) | 3.8 s | 3.3 s | 2.1 s (gate refusal) | 38.8 s (cold) |
| Time to first text | 31.0 s (cold) | 2.1 s | 2.7 s | — | 31.9 s (cold) |
| Verification | 8.0 s (cold) | 1.6 s | 0.4 s | — | 6.7 s (cold) |

### Q1: PASS

**Shown answer** (identical to the draft):
> The legal principle associated with the case of **D.K. Basu v. State of West Bengal** was established by the Supreme Court of India in its judgment dated **18 December 1996** [1].

- **Citations.**
  - [1] D.K. Basu, `…7ae65c23__chunk_0`: the cover page, which reads "DATE OF JUDGMENT: 18/12/1996". Rerank score 0.889.
  - Also in context: D.K. Basu chunks 6 and 1, Rudul Sah chunk 9, Hussainara Khatoon chunk 40.
- **Verification.** 1 claim, SUPPORTED, `claim_type: attribution`; the date matches the metadata.
  - Before Phase 2, this kind of claim was removed as UNSUPPORTED.
- **Established vs cited.** No other judgment was credited with the principle.
- **Weakness.** The wording is vague ("the legal principle associated with"), and the question names the case it asks about, so this is a weak test of attribution.

### Q2: FAIL

**Shown answer:**
> In the judgment of **D.K. Basu v. State of West Bengal** the Supreme Court directed that the State (through the Union of India) pay a compensation of **Rs. 2 lacs** to the widow of the deceased. The Court specifically stated: "the Union of India/Directorate of Enforcement was also directed to pay sum of Rs. 2 lacs to the widow of the deceased" [7]. *(only partly supported by the cited passages)*

**Citations:**
- [1] D.K. Basu chunk 0, rerank 0.618.
- [2] D.K. Basu chunk 6.
- [3]–[5] Rudul Sah chunks 47, 7 and 48.
- [6] D.K. Basu chunk 84, amount evidence.
- [7] D.K. Basu chunk 99, amount evidence.

**Why it fails.** D.K. Basu chunk 99 (page 13) does contain the quoted sentence. However, the passages before it (chunks 97–98) show that it **recounts an earlier case**: *In re Death of Sawinder Singh Grover*, [1995 Supp (4) SCC 450], a death in the custody of the Directorate of Enforcement. The Rs. 2 lacs was ordered there, not in D.K. Basu, and it was payable by the Union of India, not "the State". The answer presents the recounted order as D.K. Basu's own.

**Verification.**
- The first claim, which attributes the payment to D.K. Basu and carries no citation, was marked **SUPPORTED** with `claim_type: attribution`. This is a **verifier false positive**. The passage really does come from D.K. Basu, so the Phase 2 metadata header ("Judgment: D.K. Basu …") makes the recounted order look like the judgment's own.
- The quoted sentence was marked PARTIALLY_SUPPORTED.

**Rs. 30,000.** It was not stated, and it was not attributed to D.K. Basu. This is correct: Rs. 30,000 is the Rudul Sah order (Rudul Sah chunks 7 and 47 were in context). The brief's premise that Rs. 30,000 belongs to D.K. Basu is mistaken. Each answer was judged against the source text.

**Phase 2 caused this failure.** The amount-evidence step added both D.K. Basu passages [6] and [7], and both recount orders from other cases (chunk 84 recounts the Nathu Banjara fine). The metadata header then let the verifier accept the misattribution.

### Q3 (follow-up to Q2): FAIL, with the safety net working

**Draft:**
> The retrieved passages do not contain any statement of an amount that the State was ordered to pay in the case of D.K. Basu v. State of West Bengal. None of the documents provide a specific figure …

**Shown answer** (the draft after verification):
> The retrieved passages do not establish the statements in the generated answer, so no verified answer can be given. The uploaded legal corpus does not contain sufficient evidence to answer this question.

**Citations:**
- [1] D.K. Basu chunk 0, rerank 0.643.
- [2]–[3] R.C. Poudyal chunks 85 and 947.
- [4] D.K. Basu chunk 6.
- [5] Rudul Sah chunk 47.
- [6] Rudul Sah chunk 7, amount evidence.
- [7] D.K. Basu chunk 84, amount evidence.

**Why it fails, and what went right.**
- The context did contain amounts: Rudul Sah's Rs. 30,000 in [5] and [6], and the recounted Nathu Banjara fine in [7]. The draft's "no figure" statement is false, and it contradicts the previous turn.
- The verifier marked it **UNSUPPORTED (contradicted)**, so the user saw a refusal and not the false statement. This is the Phase 2 negative-statement rule working as intended.
- No amount was stated, so the "Rs. 30,000 correct and supported" check could not pass.

### Q4: PASS

**Shown answer:**
> The uploaded legal corpus does not contain sufficient evidence to answer this question.

- The question was refused at the relevance gate. One rewrite call was made and no answer call, and no citations were shown. It was not answered from unrelated judgments.
- The gate score was not logged.

**Known relevance-calibration issue (not changed).** An earlier stubbed probe, "What compensation was awarded in Navtej Singh Johar v. Union of India?", scores **0.94** and passes the gate although Navtej is not in the corpus. The reranker rates the topic of the passage ("compensation"), not whether it comes from the judgment asked about. The 0.6 threshold was not changed to make any example pass.

### Q5: PASS (rerun)

- **Rewritten query.** "D.K. Basu v. State of West Bengal, Supreme Court of India judgment dated 18 December 1996, police required to inform a friend or relative of the arrested person …"
- **Shown answer** (identical to the draft):

> The Supreme Court held that a person held in custody in a police station, interrogation centre or other lock‑up "shall be entitled to have one friend or relative or other person known to him or having interest in his welfare being informed, as soon as practicable, that he has been arrested and is being detained at the particular place, unless the attesting witness of the memo of arrest is himself such a friend or a relative of the arrestee" [3].

- **Citations.**
  - [3] D.K. Basu chunk 118, page 15: the quotation is verbatim.
  - Also in context: D.K. Basu chunks 0, 6 and 1, rerank top 0.993, and Prakash Singh chunk 0.
- **Verification.** SUPPORTED.
- **Grounding.** The answer stays on the judgment from Q1.

## 3. Finding: recounted orders are attributed to the judgment that recounts them

A judgment often describes orders made in earlier cases ("this Court … was also directed to pay …"). Three Phase 2 mechanisms combine to make this error possible:
1. **Amount evidence selects recounting passages.** Passages that state an amount are chosen from the top judgments, and nothing checks whether the amount is that judgment's own order.
2. **The verifier's metadata header.** The passage really belongs to D.K. Basu, so the premise "Judgment: D.K. Basu …" + passage entails "D.K. Basu directed Rs. 2 lacs".
3. **The prompt rule** ("say laid down only if the document comes from that judgment") does not catch this either, for the same reason.

**Possible fixes (not implemented; they need new development examples, not these five questions):**
- skip, or label as "recounts another case", any amount passage that cites another case near the amount (a case name or "In re", a report citation such as "[1995 Supp (4) SCC 450]", "this Court in …", or "was directed" in the past tense);
- do not use the metadata header as a premise for a window that cites another case;
- add a prompt rule: an order described as made in another case belongs to that case.

## 4. Limitations of this check

- It covers 5 questions and 1 run each, at temperature 0.1. It is a smoke test, not an accuracy estimate.
- The questions are close to the Phase 2 development examples (D.K. Basu, Rudul Sah, Navtej), so this is **not** independent evaluation.
- The pass/fail calls are my own (AI), checked against the passage text; no lawyer reviewed them.
- Q5 is the result of a single rerun, after a harness error.
- Cold-start latency (Q1, Q5) includes loading the models in a fresh process. The figures for warm questions are more representative of the running server.

## 5. Recommendation

**Do not close Phase 2 yet.**
- **What holds up:**
  - correct attribution answers are no longer removed (Q1);
  - follow-ups stay grounded (Q5);
  - the out-of-corpus question is refused (Q4);
  - false "no amount" or "no compensation" statements are removed before the user sees them (Q3).
- **What fails:** the monetary path can present a recounted order from another case as the judgment's own (Q2), and the verifier accepts it. That is a legal-accuracy error that Phase 2 introduces.

**Suggested next step, for your approval.** A short Phase 2b on the recounted-order fixes in §3, developed on new examples from the corpus (not these five questions). Then re-validate on fresh questions.

**Alternative.** Commit Phase 2 with amount evidence switched off until 2b is done, keeping the attribution, verification and rerank fixes. That would need a small code change.
