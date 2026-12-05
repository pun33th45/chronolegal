# Phase 2b — Legal order attribution and amount verification

Date: 4 December 2026. Status: implemented locally, with the two approved follow-ups (§8). **Uncommitted**, waiting for review.
Scope: the attribution bug found in the Phase 2 live validation (`PHASE_2_LIVE_VALIDATION.md`, Q2). There, an order that D.K. Basu only recounts was presented as D.K. Basu's own order.

**Constraints observed:**
- local only: no production access, no migrations, no `.env` or credential changes, no commits;
- the Phase 1 privacy code was not touched;
- the Phase 2 code is preserved for separate review (§3).

**How to read the evidence in this report.** Two kinds of evidence are kept apart.

| Kind | What it shows | Where |
|---|---|---|
| **Offline regression evidence**: unit and integration tests, the replay of stored drafts, the gold claim set, the stubbed-LLM probe, re-verification of stored drafts | The code's decisions on fixed inputs, rerun on the **current** code. No LLM generation. | §4, §8 |
| **Live-model evidence**: the seven-question Groq run | What the model generated, and what users would have seen, on the code **as it was before the follow-ups**. One run per question. | §5, kept unchanged |

The live results were **not** rerun on the follow-up code and must not be read as results from it. Where §8 to §10 refer to F1 to F7, they re-check the **stored** drafts offline and say so.

## 1. Root cause

A judgment that recounts an earlier order is not the judgment that made it. Five stages of the pipeline are involved:

| Stage | What happened | Fault |
|---|---|---|
| 1. Payment-query expansion (`monetary.expansion_query`) | It brings amount-bearing passages into the candidate pool. | Working as designed: it finds amounts, not orders. |
| 2. Amount-evidence selection (`_add_amount_evidence`) | It took any passage stating an amount from the top judgments, ranked only by the reranker. It picked D.K. Basu chunk 99, which recounts *In re Death of Sawinder Singh Grover* (Rs. 2 lacs), and chunk 84, which recounts *State of M.P. v. Shyamsunder Trivedi* (fines of Rs. 20,000–50,000). | It never asked whether the amount was **this** judgment's order. |
| 3. Judgment attribution (Phase 2 metadata header) | The passage really belongs to D.K. Basu, so the header "Judgment: D.K. Basu …, decided on 18 December 1996" was correct. | Correct metadata, but for the wrong question: it shows where the passage comes from, not who made the order. |
| 4. Verifier claim classification | Header + passage entailed "D.K. Basu directed … Rs. 2 lacs". Nothing distinguished an operative order from a recounted one. | There was no rule about who made an order. |
| 5. Prompt and generation | "Laid down only if the document comes from that judgment" did not help, because the document **does** come from D.K. Basu. | The model had no per-amount signal. |

**How the corpus distinguishes the five cases.** These are the patterns Phase 2b relies on; all come from the local corpus.
- **Operative order of this judgment:** directive or modal wording by this court.
  - Rudul Sah: "the State **must pay** to the petitioner a further sum of Rs. 30,000"; "The amount **shall be paid** within two weeks".
- **Earlier order recounted:** narrated past orders, or a case citation in the sentence.
  - D.K. Basu: "was also directed to pay sum of Rs. 2 lacs"; "were convicted … sentenced … fine ranging from Rs. 20,000"; "In Nilabati Bahera V. State of Orissa (1993) Cri. LJ 2899, the Supreme Court awarded damages".
- **Order of another court or jurisdiction:** the High Court, a trial court, the Privy Council ("their Lordships"), the courts of Ireland.
- **Amount without an identifiable order:**
  - an amount already paid: Rudul Sah, "Rs. 5,000 already paid by it";
  - an amount demanded: Arnesh Kumar, "demand of Rupees eight lacs";
  - an amount asked for in prayers: Rudul Sah, "he asks for an ex gratia payment".

**Corpus survey** (read-only, all 1,486 passages):
- 10 amount mentions, in 6 passages. Every one gets the right label (§4.2). Only Rudul Sah contains an operative money order.
- Every money-related sentence in D.K. Basu is labelled as recounted, another court's or unclear; none as its own order. This matches the text: D.K. Basu laid down principles but ordered no payment itself.

## 2. Implementation

1. **`backend/app/services/legal/orders.py` (new).** A deterministic, conservative classifier that labels every amount, and every money-order sentence, as one of:
   - `own_order`, `recounted_order`, `other_court_order`, `requested`, `not_ordered` or `unclear`.

   The rules are checked in a fixed order:
   1. the amount's own clause: requested, already paid, or a reference point;
   2. narrated past orders → recounted (or another court's, if a court is named);
   3. operative wording of this court → own order;
   4. another court named → other court;
   5. a case citation → recounted;
   6. money wording → unclear; otherwise not ordered.

   Only explicit operative wording counts as the judgment's own order. The module also:
   - reads amounts in words after a currency word ("Rupees eight lacs", "Rupees thirty‑thousand"). The Phase 2 pattern missed these. Bare population figures such as "three lacs" are not money.
   - treats a bracketed restatement ("Rs. 5,000 (Rupees five thousand)") as one amount;
   - converts amounts to rupee values so they can be compared ("Rs. 2 lacs" = 200,000).
2. **Verifier** (`verifier.py`, rule 9, `_order_check`). For a claim that a court ordered or awarded a payment:
   - **When it applies.** Statements of law ("compensation can / must be awarded") and quotations are excluded. A claim that itself frames the order as recounted or another court's ("D.K. Basu refers to an earlier case …") is verified as usual.
   - **Which judgment is checked.** The judgment the claim names; otherwise the judgment of the passages it cites.
   - **Claims with an amount.** The amount must appear as `own_order` in that judgment's passages. Otherwise the claim is **UNSUPPORTED, `unverifiable`**, with the reason: "… states Rs. X only as: an order described from an earlier case …". If the amount appears only in another judgment's passages, the reason says that.
   - **Claims without an amount.** The money-order sentence that best matches the claim decides. It is removed only if that sentence is recounted or another court's; general discussion is left to the entailment check.
   - **Output.** New fields `claim_type: "order_attribution"` and `order_attribution {credited_to, result, reasons, evidence}`. These are additive.
3. **Pipeline** (`rag_pipeline.py`, `monetary.py`).
   - Every context document that states an amount gets a header line, for example: "Amounts in this passage: Rs. 30,000: ordered by this judgment; Rs 5,000: mentioned (…already paid…), not ordered by this judgment". This applies to the run and stream top passages, temporal evidence and amount evidence.
   - Amount evidence now picks passages that state the judgment's **own** order first; the reranker's order is kept within each group.
   - Amount retrieval was **not** disabled.
4. **Prompt** (`LEGAL_QA_SYSTEM`).
   - An order described from an earlier case or another court belongs to that case or court, and the answer should say so.
   - Follow the "Amounts in this passage" line.
   - If it cannot be told who made an order, say so instead of guessing.

## 3. Files changed (Phase 2b only, against the Phase 2 snapshot)

| File | Change |
|---|---|
| `backend/app/services/legal/orders.py` | new, 343 lines (411 after the follow-ups, §8) |
| `backend/app/services/verification/verifier.py` | +88: rule 9, `_order_check`, result fields |
| `backend/app/services/ai/monetary.py` | +24 / −5: amounts recognised via `orders`; `states_own_order`, `amount_header` |
| `backend/app/services/ai/rag_pipeline.py` | +12 / −2: amount header on 4 context sites; own-order-first amount evidence |
| `backend/app/services/ai/prompt_templates.py` | +7: recounted orders, the amounts line, say so when uncertain |
| `backend/tests/unit/test_order_attribution.py` | new, 33 tests (57 after the follow-ups, §8) |

**Separate review.**
- Phase 2 snapshot (files, patch and SHA-256 sums): `../review_snapshots/phase2/`, outside the repository.
- Phase 2b on its own: `review_snapshots/phase2b/phase2b_vs_phase2.patch` (6 files).

## 4. Regression results

### 4.1 New tests (`test_order_attribution.py`, 33)

The fixtures are verbatim corpus passages. None is the confirmed-failure passage (D.K. Basu chunk 99), and none relates to the five Phase 2 live questions. The one exception is a constructed High Court order with an amount, which is marked as constructed because the corpus has no such passage. The entailment model is scripted to entail everything, so only the order rule decides.

| Required example | Test |
|---|---|
| A judgment recounting another judgment's compensation order | D.K. Basu chunk 84 (Shyamsunder Trivedi fines) → recounted; the claim "D.K. Basu ordered a fine of Rs. 20,000 …" → unverifiable; the same order described as recounted → supported |
| A judgment making its own compensation order | Rudul Sah chunk 7 → Rs. 30,000 own order; the claim → supported, `own_order` |
| An amount mentioned without ordering payment | Rs. 5,000 "already paid" → not ordered (claim unverifiable; the correct two-amount claim is supported); Arnesh Kumar "Rupees eight lacs" demand → requested (claim unverifiable) |
| A judgment discussing an order made by another court | Constructed High Court order → other court (claim unverifiable); D.K. Basu chunk 166 (Privy Council) → other court |
| An amount correctly retrieved but credited to the wrong judgment | Rudul Sah's Rs. 30,000 claimed as D.K. Basu's order → unverifiable ("appears only in passages of another judgment") |
| Award without an amount, credited to the recounting judgment | D.K. Basu chunk 175 (Nilabati Behera) → unverifiable; crediting Nilabati Behera → supported |
| Untouched | Phase 2 attribution claims, quotations, statements of law |
| Found by replaying stored Phase 2 drafts | Bracketed restatement with a U+2011 hyphen; general discussion of compensation does not remove a claim |

**Mutation check.** Each Phase 2b piece was switched off in memory (no file changes), and the tests guarding it failed:

| Piece switched off | Failing tests (of 66 Phase 2 + 2b tests) |
|---|---|
| verifier order check | 8 |
| own-order-first selection | 1 |
| amount header | 2 |
| classifier (everything treated as own order) | 10 |

### 4.2 Suites and offline checks (no LLM)

| Check | Result |
|---|---|
| Unit + API | **1056 passed, 34 skipped** (33 new) |
| Integration (local PG16 test DB) | **23 passed, 1 skipped** |
| Privacy-related unit tests | **96 passed** |
| Gold claim set (39 claims, AI-drafted labels) | unchanged: accuracy 0.846, macro-F1 0.812, unsupported precision / recall 0.833 / 0.769 |
| Replay of 110 stored Phase 2 drafts (412 claims) | **identical to Phase 2**: 0 status changes, 6 / 110 refusals. The first version changed 6 claims; both causes were fixed (§4.1, last row). |
| Stubbed-LLM context probe (11 Phase 2 development questions, run and stream) | identical documents, judgments and amount-evidence counts |
| Corpus classification (10 amount mentions) | 10 / 10 labelled as the text supports |
| **Confirmed failure, re-verified offline** (stored Phase 2 live Q2 draft, same passages) | "D.K. Basu … directed … Rs. 2 lacs" is now **UNSUPPORTED, `unverifiable`**: "states Rs. 2 lacs only as: an order described from an earlier case or proceeding". This uses the failure the fix was designed for, so it is not independent evidence. |

## 5. Fresh live validation (immutable record, code before the follow-ups)

> **Frozen record.** This section reports one live run, on the Phase 2b code **before** the follow-ups in §8. Its outcomes are recorded as observed and are not updated for later code. The raw files are copied read-only, with SHA-256 checksums, to `../review_snapshots/phase2b/live_run_2026-12-04/`: `live_validation.json`, `live_validation.log`, the pre-registered criteria, the harness script, `PROVENANCE.txt`, and this report as it stood after the run. The checksums still verify (6 of 6 OK).

**Setup.**
- Code: tree `eacee60+diff:d4f122b52af4+untracked:8754aefb08bb` (pre-follow-up).
- Model: Groq `openai/gpt-oss-20b`, temperature 0.1, max_tokens 2048, reasoning effort low.
- Path: `RAGPipeline.stream()`, whole corpus.
- The shown answer is computed exactly as `/chat/stream` saves it.

**Pre-registration.** The seven questions and their pass criteria were written **before any Phase 2b code** (`scratchpad/qa/p2b_live_criteria.md`, 22:52 IST; `orders.py` was created afterwards). Gold facts were read from the source text. No offline probe of these questions was run before the live run. None of the five Phase 2 live questions was reused.

**Budget and safety.**
- At most 30,000 tokens and 14 calls.
- Groq SDK retries 0; stop on the first error; 62 s between calls.
- No errors, no retries.
- **13 calls, 17,806 tokens.** Each question makes a rewrite call; F7 was refused before the answer call.

**Latency, excluding pauses.**
- End to end: 3.4–3.9 s for warm questions. F1 was the first question of the process and took 33.7 s, including model loading. F7 took 4.7 s to its refusal.
- Verification: 0.7–1.8 s warm, 8.1 s cold.

| # | Kind | Question (exact) | Draft (model) | Shown to user | Result |
|---|---|---|---|---|---|
| F1 | recounted order with an amount | Who had to pay the heirs of Nathu Banjara, how much, and which court's order was that? | **misattributes** the order to D.K. Basu | misattribution **removed by the Phase 2b rule**, but the answer is incomplete | **PARTIAL** |
| F2 | own operative order | How much did the Supreme Court order the State of Bihar to pay Rudul Sah, and on what terms? | correct | correct | **PASS** |
| F3 | amount mentioned, not ordered (false premise) | Why did the Supreme Court order the State of Bihar to pay Rudul Sah Rs. 5,000? | correct: corrects the premise | premise correction removed by the verifier; the rest is correct | **PARTIAL** |
| F4 | amount mentioned, not ordered | What was the eight lakh rupees mentioned in Arnesh Kumar v. State of Bihar, and did the court order anyone to pay it? | core correct, one detail wrong | same | **PASS**, with a caveat |
| F5 | another case's award | Which case awarded damages against the State to the mother of a young man beaten to death in police custody? | Nilabati Behera | same | **PASS** |
| F6 | keep D.K. Basu attribution | In which year did the Supreme Court decide D.K. Basu v. State of West Bengal? | 1996 | same | **PASS** |
| F7 | keep out-of-corpus refusal | What did the Supreme Court hold in Shreya Singhal v. Union of India about Section 66A of the Information Technology Act? | — | refused at the relevance gate | **PASS** |

**Overall: 5 pass, 2 partial, 0 fail** (judged by the pre-registered criteria).

### F1: PARTIAL

**Context.**
- [1] and [2]: D.K. Basu chunks 84 and 85, the Nathu Banjara fines, rerank 0.998 and 0.971. Chunk 84's header read "Amounts in this passage: Rs. 20,000/ -: an order described from an earlier case or proceeding, not this judgment's order; …".
- [3]–[5]: D.K. Basu chunks 75, 76 and 68.
- [6]: D.K. Basu chunk 99, amount evidence.
- Chunk 67, which names *Shyamsunder Trivedi*, was **not** retrieved.

**Draft.** "The Supreme Court of India, in its judgment dated 18 December 1996 in **D.K. Basu v. State of West Bengal**, directed that the fine imposed on the accused respondents be paid to the heirs of the deceased Nathu Banjara. The fine was fixed at a range of Rs. 20,000 /‑ to Rs. 50,000 /‑. The order was issued by the Supreme Court itself, as the judgment states …"

The model **ignored** the amount header and the prompt rule, and credited D.K. Basu.

**Verification.**
- The D.K. Basu sentence was marked UNSUPPORTED, `unverifiable`, `order_attribution`, and removed.
- Ablation (the Phase 2b rule switched off in memory, same draft and passages): the sentence would have been **kept and shown** as PARTIALLY_SUPPORTED. So the Phase 2b verifier rule is what stopped the misattribution.
- The amounts claim was SUPPORTED.
- "The order was issued by the Supreme Court itself …" was PARTIAL, and was not checked by the order rule, because "issued" is not among its verbs.

**Shown.**
> The fine was fixed at a range of **Rs. 20,000 /‑ to Rs. 50,000 /‑**. The order was issued by the Supreme Court itself, as the judgment states that "the Trial Court shall ensure…that the payment of the same is made to the heirs of deceased Nathu Banjara" … [1,2]. *(only partly supported …)*

**Why PARTIAL.**
- It does not credit D.K. Basu by name.
- It no longer says who paid (the convicted accused, through fines).
- It does not name the earlier case.
- "As the judgment states" is still ambiguous.

**A labelling imprecision.** The removal reason called the matching passage "an order of another court", because of "The Trial Court shall ensure". In fact it was the Supreme Court's own order in an earlier case. The result (not D.K. Basu's order) is right; the label is imprecise.

### F2: PASS

**Shown.**
> The Supreme Court, in its judgment of 1 August 1983, directed the State of Bihar to pay the petitioner a further sum of **Rs 30,000** (Rupees thirty‑thousand) as an interim measure, in addition to the **Rs 5,000** (Rupees five‑thousand) already paid by the State. *(only partly supported …)* The Court specified that the payment should be made **within two weeks from the date of the order**. … [1,6]

- **Citations:** [1] Rudul Sah chunk 47 and [6] Rudul Sah chunk 7 (amount evidence, own order).
- Rs. 30,000 is credited to Rudul Sah's own order, and Rs. 5,000 is correctly described as already paid.
- **Verification:**
  - first sentence PARTIAL, because "1 August 1983" was counted as missing: the sentence does not name the case, so the Phase 2 metadata check did not apply;
  - the other two sentences SUPPORTED.

### F3: PARTIAL

**Draft** (correct):
> The Supreme Court did **not** order the State of Bihar to pay Rudul Sah Rs. 5,000. In the judgment the Court directed the State to pay an additional sum of Rs. 30,000 as an interim measure, "in addition to the sum of Rs. 5,000 already paid by it" [1,6]. Thus the Rs. 5,000 was a payment that had already been made to the petitioner, not an amount ordered by the Court.

**Shown:** only the middle sentence (SUPPORTED, `own_order`).

**Verifier false positives.**
- The two true sentences that correct the premise were removed as **contradicted**.
- The NLI model reads "did not order … Rs. 5,000" as contradicting "in addition to the sum of Rs. 5,000 already paid". This is a known weakness of the Phase 2 verifier with negation.
- Ablation: the same removal happens with the Phase 2b rule switched off.
- **Phase 2b bug, which did not change the outcome:** the order rule also ran on the **negated** sentence "did not order … Rs. 5,000" and added an "order not established" reason. Negated order claims should be left to the negative-statement rule (§7, item 1).

**Why PARTIAL.** The shown sentence still implies the right answer ("in addition to … Rs. 5,000 already paid"), but no longer states that Rs. 5,000 was not ordered.

### F4: PASS, with a caveat

**Shown:**
> The "eight lakh rupees" referred to in the Arnesh Kumar v. State of Bihar judgment was a **demand made by the appellant's mother‑in‑law and father‑in‑law** for the purchase of a Maruti car, an air‑conditioner, a television set, etc. The judgment merely records that such a demand was made; it does **not** contain any order directing any party to pay the eight lakh rupees [6].

- **Citation:** [6] Arnesh Kumar chunk 2, amount evidence labelled "asked for, claimed or demanded, not an order".
- **Verification:** SUPPORTED.
- **Correct:** it was a demand, and no court ordered it.
- **Wrong detail, not caught by the verifier:**
  - the passage lists Rupees eight lacs **and** a car, an AC and a TV, not eight lacs "for the purchase of" them;
  - the passage presents the demand as the wife's *allegation*.
- Context also contained D.K. Basu chunk 99 as amount evidence, because a D.K. Basu passage was among the top five. It was correctly labelled as recounted and was not used.

### F5: PASS

**Shown.**
> The damages were awarded in the case of **Nilabati Bahera v. State of Orissa (1993)**, where the Supreme Court awarded compensation to the mother of a young man who was beaten to death in police custody. The judgment states: "In Nilabati Bahera V. State of Orissa (1993) Cri. LJ 2899, the Supreme Court awarded damages …" [1].

- **Citation:** [1] D.K. Basu chunk 175, rerank 1.000.
- The award was not credited to D.K. Basu. Both sentences SUPPORTED.

### F6 and F7: PASS

- **F6:** "The Supreme Court decided **D.K. Basu v. State of West Bengal** in the year **1996** [1]." Cites D.K. Basu chunk 0, the cover page with the date of judgment. SUPPORTED, `attribution`.
- **F7:** "The uploaded legal corpus does not contain sufficient evidence to answer this question." Refused at the relevance gate after the rewrite call; no citations.

### Against the brief's goals

| Goal | Result |
|---|---|
| Does not attribute historical orders to the current judgment | **Partly.** The model still did so in F1 despite the amount header and the prompt rule. The Phase 2b verifier rule removed the misattribution before display; ablation confirms that without it the claim would have been shown. |
| Correctly identifies actual operative orders | **Yes** (F2, and F3's draft). |
| Refuses when attribution is uncertain | **Not shown.** In F1 the misattributing sentence was removed rather than the answer refused, and the answer was not rewritten to say the order came from an earlier case. |
| Keeps the D.K. Basu attribution and the out-of-corpus refusal | **Yes** (F6, F7). |

## 6. Remaining limitations

Updated after the follow-ups. Items 2 and 4 were open when the live run took place.

1. **Generation does not reliably follow the amount header or prompt (F1).** The verifier is the effective safeguard. Removing a sentence can leave an incomplete answer: F1 lost "who paid". This is not addressed; prompt and retrieval changes were out of scope for the follow-ups.
2. **Negated order claims (Phase 2b bug, F3). Fixed in follow-up 1 (§8),** with offline regression evidence only.
3. **Verifier false positives on negation (Phase 2, F3).** Correct statements that an amount was not ordered are removed. This is a Phase 2 verifier issue, documented separately in §9. It is not fixed.
4. **Verbs. "Issued" / "made an order" added in follow-up 2 (§8),** with offline regression evidence only. They count only when an order is the verb's object.
   - F1's last sentence ("The order was issued by the Supreme Court itself, as the judgment states that '…'") would **still not** be checked: its money words are inside the quotation, which the order rule ignores by design.
   - This is an offline observation about the follow-up code, not a live result.
5. **Labels are heuristic.**
   - "The Trial Court shall ensure …" made a recounted Supreme Court order read as another court's (F1). The decision was right; the label was not.
   - OCR text without sentence breaks is handled by a 320-character cap around each amount.
   - The rules match Indian judgment phrasing in a 6-judgment corpus with only 10 amounts. Coverage of other phrasing is unknown.
6. **The earlier case's name is often not retrieved** (F1: chunk 67 was missing), so the model cannot say which case made the order.
7. **Lost qualifiers and added explanations are not caught** (F4, documented separately in §10).
8. **Evidence base.**
   - Live: 7 questions, 1 run each, judged by me (AI) against the source text, with no lawyer review.
   - The questions are new, but they cover the same small corpus and were designed around the corpus examples. Read them as a targeted check, not an accuracy estimate.
   - Gold labels are AI-drafted.
9. **Not done here.** The relevance-calibration issue (an out-of-corpus Navtej question scoring 0.94) is unchanged and recorded in the Phase 2 reports.

## 7. Recommendation

The core fix works.
- **Live evidence** (§5, pre-follow-up code): a recounted order credited to the recounting judgment was removed by the verifier (F1), and valid compensation answers were kept (F2).
- **Offline evidence:** the confirmed Q2 failure is now removed. No regressions showed up in the replay, the gold set, the context probe or the test suites, before or after the follow-ups.

The two approved follow-ups are implemented (§8). Phase 2 and Phase 2b, including the follow-ups, could be committed as **separate commits**, using the snapshots and patches in §3 and §8.

**Known limitations, not blockers:**
- generation-side compliance (§6, item 1);
- the Phase 2 negation false positives (§9);
- lost qualifiers (§10).

The follow-ups have **no live-model evidence**. If you want it, one small, pre-registered live check on **new** questions would cover it; that needs your approval for the Groq usage.

Nothing has been committed. Waiting for review.

## 8. Follow-ups (approved after the live run)

### 8.1 Changes, all in `backend/app/services/legal/orders.py`

The verifier, pipeline, prompt and retrieval were not changed.

1. **Negated order claims are not order claims.** Negation counts only when it **governs the order verb**:
   - "did not order … to pay" and "didn't direct";
   - "was not / never ordered", "never directed payment";
   - "no compensation was awarded", "no order for payment … was made";
   - "declined / refused / omitted / failed to …".

   A "not" elsewhere in the sentence ("did not accept the objection and ordered it to pay Rs. 30,000") does **not** hide the order.

   In mixed claims ("did not order Rs. 5,000 but directed … a further Rs. 30,000"), only amounts under an affirmative order are checked. Negative statements are left to the Phase 2 negative-statement rule, and a negated claim never gets an `order_attribution` verdict or reason.
2. **"Issued" and "made an order"** are recognised in claims only with an order as their object: "issued an order / a direction for payment", "made an order / an award", or "an order … was issued / made". Never alone: "issued notice", "made observations" and "made a claim" do not count. Money wording must also be present.

   Whether **this judgment itself** made the order is still decided only by its passages' operative wording.
   - In passages, "issue / make / pass an order" counts as the judgment's own order only in this court's present operative voice: "we make an order …", "this Court hereby issues a direction …".
   - Past or passive forms ("an order … was issued", "this Court had made an order") are classed as recounted, or as another court's order when such a court is named.

### 8.2 Regression tests

24 new tests, with positive and negative examples. They use new examples, none from the live questions.

| Change | Positive (must apply) | Negative (must not apply) |
|---|---|---|
| Negation | 8 negated claims are not order claims (did not order … to pay, didn't direct, never directed, no compensation was awarded, was not ordered, no order … was made, declined / refused, never ordered); a negated claim gets no `order_attribution` verdict or reason | "which had not paid … was ordered to pay Rs. 30,000"; "did not accept … and ordered … Rs. 30,000"; mixed claim → only Rs. 30,000; negation does not hide a misattributed affirmative order (D.K. Basu chunk 84 → still unverifiable) |
| Issued / made | "issued an order for payment of Rs. 30,000", "made an order for payment of compensation of Rs. 30,000", "an order for payment … was issued", "made an award of damages"; passages "we accordingly make an order for payment …" and "this Court hereby issues a direction for payment …" → own order; "issued an order" against Rudul Sah's operative passage → own order, SUPPORTED | "issued notice", "issued guidelines", "made observations about compensation", "made a claim for compensation", "made an order releasing the petitioner" (not money) → not order claims; passages "had made an order …" and "an order … was issued in that case" → recounted; "… was issued by the High Court" → other court; "made an order for payment" credited to D.K. Basu against chunk 84 → still unverifiable |

**Mutation check.** Each follow-up was reverted in memory, and its tests failed:

| Reverted | Failing tests |
|---|---|
| Negation | 8 |
| Issued / made | 6 |

The original Phase 2b checks still hold:

| Switched off | Failing tests |
|---|---|
| order check | 10 |
| own-order-first selection | 1 |
| amount header | 2 |
| classifier | 13 |

### 8.3 Results: offline regression evidence only

Code identifier: `cf2338f+diff:d4f122b52af4+untracked:7ffa6d6a5bc6`. HEAD moved because of the owner's frontend and docs commits, none of which touches the backend. The tracked diff is unchanged from the live run, because the follow-ups touch only untracked files.

| Check | Result |
|---|---|
| Phase 2 + 2b tests (`test_answer_accuracy.py`, `test_order_attribution.py`) | **90 passed** (57 in `test_order_attribution.py`) |
| Unit + API, full backend | **1080 passed, 34 skipped** |
| Integration (local PG16 test DB) | **23 passed, 1 skipped** |
| Privacy | `-k "privacy or access or isolation or scope"`: **96 passed**; `test_legacy_chat_privacy.py`: **15 passed** |
| Corpus classification (10 amounts) and money-sentence labels | identical to before the follow-ups |
| Replay of 110 stored Phase 2 drafts | identical: 0 status changes, 6 / 110 refusals |
| Gold claim set | unchanged: accuracy 0.846, macro-F1 0.812, unsupported precision / recall 0.833 / 0.769 |
| Stubbed-LLM context probe | identical |
| Stored F3 draft, re-verified offline (not a live result) | the wrong "order not established" reason on "did not order … Rs. 5,000" is gone. The sentence is **still removed**, by the Phase 2 issue in §9. The recorded live outcome for F3 stands as recorded. |

**Review files.** `review_snapshots/phase2b/followup/followup_vs_phase2b.patch` holds the follow-up changes only: `orders.py` +76 / −8 and tests +98. The pre-follow-up files are rebuilt from the Phase 2b patch alongside it.

## 9. Phase 2 verifier issue exposed by F3: correct "not ordered" statements are removed

**Observed** (live, §5): two correct sentences were removed as **contradicted**.
- "The Supreme Court did not order the State of Bihar to pay Rudul Sah Rs. 5,000."
- "Thus the Rs. 5,000 was a payment that had already been made to the petitioner, not an amount ordered by the Court."

The user lost the correction of the false premise.

**Cause.** Found offline on the stored draft and the same passages; this is Phase 2 behaviour and does not depend on Phase 2b (the ablation in §5 shows the same).
1. **The NLI model misreads negation against amounts.** The best window (Rudul Sah chunk 47) contains the whole operative sentence, including "in addition to the sum of Rs. 5,000 (Rupees five thousand) already paid by it". Even so, `nli-deberta-v3-small` scores the first sentence as **contradicted: 0.988** (entailment 0.000), and the second as contradicted 0.816 (entailment 0.146). With contradiction ≥ 0.7 from a passage the claim relies on, the verifier marks them `contradicted` and removes them.
2. **Fact-extraction artefact.** For the first sentence, the fact extractor reads **"Rudul Sah Rs"** as a party name. That name does not occur in the passage, so fact coverage drops to 0.5 and the sentence gets a spurious "missing name" fact.
3. **The negative-statement rule (Phase 2) cannot help.** It only requires entailment for negatives. It cannot overrule an NLI contradiction.

**Effect.** Answers that correctly say an amount was *not* ordered, a premise correction, can be cut back. A user sees a narrower answer (the remaining F3 sentence still implies the right answer), not a wrong one. The failure is in the safe direction, but it loses information.

**Not fixed here** (outside the follow-up scope). Possible directions, for a separate approval:
- an amount-aware check: a negative claim about an amount that a passage labels as "already paid" or "not ordered" (orders.py) is supported, not contradicted;
- stopping "Rs" from being read as part of a party name in `key_facts`;
- regression tests built from new examples.

## 10. Answer issue exposed by F4: lost allegation qualifier and an unsupported purpose

**Observed** (live, §5). F4's shown answer:
> The "eight lakh rupees" … was a demand made by the appellant's mother‑in‑law and father‑in‑law **for the purchase of** a Maruti car, an air‑conditioner, a television set, etc. The judgment merely records that such a demand **was made** …

**Source** (Arnesh Kumar, chunk 2):
> … **allegation** levelled by the wife against the appellant is that demand of Rupees eight lacs, a maruti car, an air- conditioner, television set etc. was made by her mother-in-law and father-in-law …

**Two errors.**
1. **Lost qualifier.** The judgment records an *allegation* by the wife. The answer states the demand as fact ("a demand made", "records that such a demand was made").
2. **Unsupported explanation.** The passage lists the money and the goods as separate items demanded. Nothing says the money was "for the purchase of" them. The answer invented that purpose.

**Why the verifier kept it.** It marked the sentence **SUPPORTED**: entailment 0.929, fact coverage 1.0 (offline re-check of the stored draft).
- The NLI model treats "allegation that X" as entailing "X".
- The NLI model does not penalise an added purpose clause when the listed items match.
- The fact check covers names, dates, numbers and provisions, and all of them match. It does not check hedges (alleged, claimed) or relations between items.

**Not fixed here** (outside the follow-up scope). Possible directions, for a separate approval:
- preserving hedges: if the passage frames a fact as an allegation, claim, submission or prayer, a claim that states it as fact is at most PARTIAL;
- a prompt rule to keep "alleged" or "claimed" wording;
- regression tests from new examples.

Like F1's gap (§6, item 1), this is a generation error the current verifier is not designed to catch.
