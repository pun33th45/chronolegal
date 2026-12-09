# Viva preparation: likely questions and honest answers

**For:** the project team, before the final-year viva.

Answers give the facts as they stand on 2026-12-04. If an examiner asks for
a number, give its sample size too. All the numbers are in
`RESEARCH_EVIDENCE.md`.

## Problem and scope

**Q1. What problem does ChronoLegal solve?**
Indian judgments are long, and many research questions are about evidence
and sequence: what the court held, when something happened, and how long a
delay lasted. A general chatbot can invent a date or a holding. ChronoLegal
answers only from the indexed judgments, cites the passage and page, checks
each claim of its answer against the evidence, and computes date questions
from an extracted event graph instead of letting the LLM guess.

**Q2. Who would use it?**
Law students, junior advocates and researchers doing first-pass research.
It is not a substitute for legal advice, and every answer points back to
the source so it can be checked.

**Q3. What is new compared with a standard RAG chatbot?**
Three things:
1. Claim-level verification after generation. Each sentence is checked with
   an NLI model plus fact checks, and unsupported sentences are removed.
2. A temporal layer. Rule-based event extraction builds a knowledge graph
   per judgment, and WHEN / BEFORE / AFTER / BETWEEN / GAP / SEQUENCE
   questions are answered deterministically from it.
3. An evidence gate that refuses when the retrieved evidence is weak.

## Architecture

**Q4. Walk us through a question.**
1. The question is rewritten using the conversation history ("that case" →
   the case named earlier).
2. Candidates are retrieved with dense LegalBERT embeddings (Chroma) and
   BM25.
3. The two lists are fused with Reciprocal Rank Fusion (k = 60).
4. A cross-encoder (`ms-marco-MiniLM-L-6-v2`) reranks them, keeping the top
   5.
5. If the best score is below 0.6, the system refuses.
6. Temporal analysis adds graph facts when the question is about time.
7. The LLM (Groq `openai/gpt-oss-20b`) drafts the answer with citations.
8. The verifier (`nli-deberta-v3-small` plus fact checks) labels each claim
   and removes unsupported ones.

**Q5. Why LegalBERT and not a general embedding model?**
It is pre-trained on legal text, so legal vocabulary is represented better.
We did not run a controlled comparison against a general model on our data.
Say this if asked.

**Q6. Why both dense retrieval and BM25?**
Dense retrieval matches meaning. BM25 matches exact terms such as section
numbers and party names. RRF combines the two rank lists without needing
their scores to be calibrated. The preliminary retrieval baselines
(30 questions) are in `RESEARCH_EVIDENCE.md`. They are preliminary because
they were not re-run on the current code.

**Q7. Why a reranker?**
Bi-encoder retrieval is fast but coarse. The cross-encoder reads the
question and the passage together, so it orders the top candidates better.
It runs only on a few dozen candidates, so it stays fast on a CPU.

**Q8. Why is the temporal module rule-based rather than LLM-based?**
Dates in legal text must be exact and traceable. Rules keep the source
sentence and the date's precision (day, month or year), and the
arithmetic is done in code. An LLM can produce a plausible but wrong date.
The trade-off is coverage: the rules miss events phrased in unusual ways.
That is why held-out F1 is low (Q14).

**Q9. What is the database design?**
- PostgreSQL (Neon) holds users, cases, conversations and messages
  (SQLAlchemy async, Alembic migrations, at head 0003).
- Chroma holds the passage vectors with metadata.
- Temporal graphs are stored per case as files (NetworkX).
- Redis is optional. Without it, an in-process cache is used.

**Q10. How do you handle the LLM's rate limits?**
- Each LLM failure is turned into a clear "model is busy" message (HTTP
  429), not a crash.
- A timeline that is missing sections is flagged as partial and never
  cached.
- Complete timelines and summaries are cached.
- The search-time query rewrite has a timeout, so search still works
  without the LLM.

## Evaluation

**Q11. How did you evaluate it?**
- Temporal extraction, relations and QA on 3 development judgments and
  1 held-out judgment.
- Claim verification on 39 labelled claims.
- A synthetic logic test of the temporal reasoner.
- Preliminary retrieval baselines.

The temporal and verification results were re-run on 2026-12-04 from the
current code and matched the stored results exactly.

**Q12. What are the main numbers?**
- Development event F1 is 0.935; held-out it is 0.308.
- Relation accuracy is 28/33 on development and 1/6 held-out.
- Temporal QA is 17/20 on development and 3/6 held-out.
- The NLI verifier gets 33/39 claims right (0.85, 95% CI 0.70–0.93). A
  word-overlap baseline gets 25/39 (0.64).
- For unsupported claims, the verifier's recall is 0.77 and its precision
  0.83.

**Q13. Who made the gold labels?**
They were drafted with AI assistance and **have not yet been reviewed by a
human**. A review workflow is ready (`REVIEW_WORKFLOW.md`). Even after the
author reviews them, they will not be an independent validation.

**Q14. Why is the held-out score so much lower?**
- The rules were developed while looking at the development judgments, so
  that score is optimistic.
- The held-out judgment phrases events differently.
- With 6 gold events, one more or one fewer match changes F1 a lot.

The honest conclusion is that extraction does not yet generalise. We did
not tune against the held-out set.

**Q15. Are your sample sizes enough?**
No, not for strong claims. The confidence intervals are wide (held-out QA
3/6 has a CI of 0.19–0.81). These are early results. The next step is a
larger, human-labelled, held-out set.

**Q16. Any data leakage?**
- Retrieval set v2 was described as held-out but was used to choose a
  rerank cap, so we now call it a validation set.
- Some questions are repeated across sets.

Both points are disclosed in `RESEARCH_EVIDENCE.md` §3.

## Behaviour and limitations

**Q17. What happens if I ask about a case that is not indexed?**
It refuses: "The uploaded legal corpus does not contain sufficient
evidence". This happened in 3 of 3 runs for Navtej Johar.

**Q18. Can it still hallucinate?**
Yes, though less often. The gate and the verifier reduce unsupported
statements but do not remove them all. Verifier recall is 0.77.

Before Phase 2, a wrong "no compensation was ordered" sentence was labelled
partly supported and kept. Negative claims now need a passage that states
them. In a live spot check, the model credited D.K. Basu with an order that
D.K. Basu only recounts from an earlier case. The Phase 2b order check now
removes such a sentence, but the answer can then be incomplete.

**Q19. What are its known weaknesses?**
- Case and order attribution are now checked (Phase 2/2b), but the evidence
  is only regression tests, a development replay and two small live spot
  checks. No person has reviewed the answers.
- Correct "did not order this amount" sentences can be wrongly removed
  (F3). An allegation can be restated as fact (F4).
- It is sensitive to phrasing for some questions.
- Temporal extraction generalises poorly.
- The LLM quota is small.
- The Search page has no BM25 stage.
- Embedded Chroma means a single backend process.

**Q20. How is user data protected?**
- Login uses JWT access and refresh tokens; refresh revocation fails closed
  when the cache is unavailable.
- An uploaded judgment, and everything derived from it, is readable only by
  its uploader. Derived data covers search, chat, summaries, timelines,
  analytics and caches. The exception is uploaders the deployment publishes
  (`PUBLIC_UPLOADER_IDS`). This is Phase 1, with 37 unit and 6 PostgreSQL
  tests.
- Older chat answers that cite a judgment the reader can no longer read, or
  that was deleted, are hidden. They are also left out of the history sent
  to the LLM (Phase 1B). No stored data is changed.
- Credentials live in environment files that are not committed.

It has not been independently security-reviewed. Say so if asked.

**Q21. Is it deployed?**
The design targets Render (backend), Vercel (frontend), Neon (database)
and Groq (LLM). The demo runs on a local stack. Do not claim the live
deployment is verified unless you have checked it on the day.

## Engineering

**Q22. How did you test it?**
- 1,080 backend unit and API tests pass, 34 skipped, plus 23 PostgreSQL
  integration tests (5 Dec 2026).
- The frontend passes its type-check, lint and unit tests.
- Every demo feature was checked end to end in a browser on an isolated
  stack, with no production data (`DEMO_READINESS.md`).

**Q23. What bugs did you find during demo preparation?**
Three, all fixed with tests and checked in the browser:
- duplicate timeline events in different date formats;
- timelines and summaries regenerated on every click;
- Search page date filters ignored.

**Q24. What would you do next?**
1. Human review of the labels, then a larger held-out temporal set.
2. Evaluate attribution checks on human-labelled questions; make the
   verifier negation-aware and allegation-aware (F3, F4).
3. Learned or hybrid event extraction to improve held-out recall.
4. BM25 for the Search page.
5. Multi-process vector storage, and Redis for token refresh.
