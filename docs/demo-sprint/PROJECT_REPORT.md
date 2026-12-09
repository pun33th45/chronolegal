# ChronoLegal: an evidence-grounded legal research assistant with temporal reasoning and claim-level verification

**Final-year project report.** Implemented system as of 4 December 2026.

[Team members, roll numbers, guide and institution: insert in the
institution's report template. They are deliberately not stored in this
repository.]

---

## Abstract

Legal judgments are long and densely written. The questions asked of them
often concern evidence and sequence: who held what, when something happened,
and how long it lasted. General-purpose language models answer such questions
fluently but can state facts their sources do not contain [12], [13].

ChronoLegal is a web application for researching Indian Supreme Court
judgments. It combines:
- retrieval-augmented generation [2] with hybrid dense and BM25 retrieval
  [3], [9], fused by Reciprocal Rank Fusion [5], [15], and cross-encoder
  reranking [10], [19];
- an evidence-sufficiency gate that refuses weakly supported questions;
- a rule-based temporal knowledge graph that answers order, interval and
  duration questions deterministically from dated events and their source
  sentences;
- a claim-level verifier that checks each sentence of a generated answer
  against the retrieved passages with a natural-language-inference model and
  fact checks, and removes unsupported claims.

**Results** (re-run on 4 December 2026 on the current code):
- Event extraction reaches F1 0.935 on the three development judgments but
  0.308 on one held-out judgment.
- Temporal question answering is 17/20 (development) and 3/6 (held-out).
- The verifier classifies 33/39 test claims correctly (0.85), against 0.64
  for a lexical baseline.

All gold labels are AI-drafted and not yet human-reviewed. The results are
small-sample and preliminary.

---

## 1. Introduction

### 1.1 Problem

A researcher who wants to know when a detainee was released, or which
safeguards the Supreme Court laid down for arrests, must find the right
passage in a judgment that may run to hundreds of paragraphs. Keyword search
misses paraphrases. A general chatbot may answer from memory, misattribute a
holding, or get a date wrong. Studies of legal AI tools report substantial
hallucination rates even in commercial products [12], [13].

### 1.2 Objectives

1. Build a working system that indexes uploaded judgments and answers
   natural-language questions **only** from retrieved passages, with
   citations that open the source page.
2. Refuse rather than guess when the evidence is insufficient.
3. Answer temporal questions (order, intervals, durations) from an explicit
   event graph, not from the language model's arithmetic.
4. Check generated answers claim by claim, and remove claims the evidence
   does not support.
5. Evaluate each component honestly, with held-out data where available.

### 1.3 Scope

- **In scope:**
  - English-language Indian Supreme Court judgments;
  - a single-organisation deployment;
  - research use.
- **Out of scope:**
  - legal advice;
  - multi-organisation tenancy. Per-user privacy of uploads is implemented,
    but has not been independently reviewed (see §8);
  - production-scale corpora.

---

## 2. Background and related work

Retrieval-augmented generation conditions a generator on retrieved passages
[2]. Dense passage retrieval [9] and BM25 [3] capture different signals;
combining them with rank fusion [5] is a common, robust choice, and fusion
functions are analysed in [15]. Cross-encoder rerankers [10], here a MiniLM
model [19], rescore candidates more precisely than bi-encoders. Query
rewriting [16] and hypothetical-document approaches [17] improve retrieval for
under-specified queries. Late-interaction retrieval [18] is an alternative we
did not adopt.

For the legal domain, LEGAL-BERT [4] and Indian-law pretrained models [11]
provide domain representations. The available corpora include ILDC [7]
(judgment prediction) and rhetorical-role structuring [6]. Event-based case
retrieval [14] is the closest related use of legal events. LegalBench-RAG [1]
and CBR-RAG [20] study retrieval-augmented legal QA. On attribution and
evaluation, ALCE [21] studies generation with citations, and RAGAs [22]
automates RAG evaluation. Hallucination studies [12], [13] motivate
verification.

ChronoLegal differs in combining, in one inspectable pipeline for Indian
judgments, deterministic temporal reasoning over extracted events with
claim-level verification that edits the answer. We do not claim this
combination is unique; a systematic comparison was not done.

---

## 3. System design

The figures are in `docs/demo-sprint/diagrams/`.

### 3.1 Architecture

See Figure 1, `01_system_architecture.png`.

- **Frontend:** React 19 / TypeScript single-page app.
- **Backend:** FastAPI (async) with SQLAlchemy and PostgreSQL for users,
  cases, passages and conversations.
- **Vector store:** embedded ChromaDB for passage vectors.
- **Local models:** LegalBERT embeddings, a cross-encoder reranker and an NLI
  model, all on CPU.
- **LLM:** Groq-hosted `openai/gpt-oss-20b` for answers, query rewriting,
  entity extraction, summaries, timelines and comparisons.
- **Redis:** optional; there is an in-memory fallback.

### 3.2 Data model

| Store | Holds |
|---|---|
| PostgreSQL | `users`, `legal_cases` (metadata, full text, extracted entities), `case_chunks`, `conversations`, `messages` (with citations and analysis), feedback, search logs. Schema by Alembic migrations (head `0003`) |
| Chroma | One vector per passage, id `{case_id}__chunk_{i}`, with metadata (case id and name, court, date, page, section) |
| Disk | Uploaded files and one temporal graph (JSON) per judgment |

### 3.3 Question-answering pipeline

See Figure 2, `02_question_answering_pipeline.png`.

1. **Query rewrite.** An LLM rewrites the question for retrieval. Within a
   conversation, the last three user questions and the latest non-refusal
   answer are shown to the rewriter, so a follow-up such as "When was that
   case decided?" becomes self-contained. A rewrite that still points at the
   conversation ("as described above") is rejected for a deterministic
   fallback (previous question + follow-up).
2. **Hybrid retrieval.** Dense search with LegalBERT (768-dimensional, mean
   pooled) runs alongside BM25 candidates; the two are fused with RRF
   (k = 60). Questions scoped to one judgment search up to 200 passages of
   it.
3. **Reranking.** A cross-encoder (`ms-marco-MiniLM-L-6-v2`, int8) keeps the
   top 5 passages.
4. **Evidence gate.** If the best reranker score is below 0.6, the system
   answers "The uploaded legal corpus does not contain sufficient evidence to
   answer this question" and does not call the LLM.
5. **Temporal analysis** for time questions (§3.4).
6. **Generation.** The LLM answers only from the numbered passages, citing
   them as [n].
7. **Verification** (§3.5). Then the answer streams to the UI with
   citations, the evidence check and the temporal panel.

### 3.4 Temporal knowledge graph and reasoning

See Figures 3 and 4.

**Extraction (rule-1.2):**
- About 15 legal event types: filing, arrest, acquittal, order, hearing,
  release, judgment and others.
- Each event's date is normalised at its stated precision (day, month, year
  or unknown).
- Each event keeps its verbatim sentence and passage.

**Graph (NetworkX):**
- Relations BEFORE, AFTER, SIMULTANEOUS, INCLUDES and OVERLAP, derived from
  dates and explicit ordering words.
- Contradictions are reported.

**Reasoning:**
- The question is classified as WHEN, BEFORE, AFTER, BETWEEN, ORDER, GAP or
  SEQUENCE.
- Its words are matched to anchor events, and the answer is computed. Exact
  day gaps are given only when both dates are day-precise.
- Every outcome has an explicit status (answered, anchor not found,
  insufficient dates, contradiction, …).
- Example: *Rudul Sah v. State of Bihar*, acquittal 1968-06-03 → release
  1982-10-16 = 5,248 days (14 years, 4 months, 13 days).

### 3.5 Claim-level verification

See Figure 5.

1. The answer is split into claims; headings and meta sentences are skipped.
2. Each claim is checked against the passages with
   `cross-encoder/nli-deberta-v3-small`. Its key facts (dates, numbers,
   provisions, names) must also appear in the evidence.
3. Labels:
   - **SUPPORTED** (entailed, facts present);
   - **PARTIALLY SUPPORTED** (marked in the answer);
   - **UNSUPPORTED** (removed).
4. Citation correctness is computed separately.
5. If every claim is removed, the system refuses. The original draft remains
   viewable.
6. **Unsupported reasons (Phase 2):** an unsupported claim is marked
   *contradicted* (a cited passage contradicts it) or *unverifiable* (no
   evidence either way). A negative claim ("did not order …") needs a passage
   that states it; word overlap alone is not enough.
7. **Case attribution (Phase 2):** a claim that names a judgment or its
   decision year is checked against that judgment's metadata: name and ISO
   decision date. A judgment only quoted inside another judgment gets no
   metadata support. A wrong decision date counts as contradicted.
8. **Order attribution (Phase 2b):** `orders.py` classifies every amount in
   a passage, including amounts written in words ("Rupees thirty thousand"),
   as one of:
   - this judgment's own operative order;
   - an order recounted from an earlier case;
   - another court's order;
   - a request;
   - an amount mentioned but not ordered;
   - unclear.

   A claim that judgment X ordered an amount is unverifiable unless X's own
   passages state it as X's order.
   - Negated claims ("did not order", "never directed payment") are not
     treated as order claims.
   - "Issued" and "made an order" count as order verbs only when an order is
     their object. They count as this court's own order only in its present
     operative voice ("we make an order …").
9. **Retrieval and prompt support (Phase 2/2b):**
   - Payment questions also search with payment wording, and up to 2 passages
     that state an amount are added, preferring the judgment's own orders.
   - Each passage carries a line listing the amounts it contains and who
     ordered them.
   - The prompt keeps "laid down in" apart from "cited in", and an order apart
     from a mention.

### 3.6 Other features

- **Upload:** text extraction from PDF, DOCX and TXT; structure-aware
  chunking; LLM-based entity extraction; embedding; indexing; duplicate
  detection.
- **Case Viewer:** judgment text, entities, an LLM timeline (deduplicated and
  sorted by parsed date), the events graph, and summaries (concise,
  detailed, bullet).
- **Compare:** two judgments side by side, with grounded "how are they
  related" text.
- **Search:** dense retrieval of the question and its rewrite, with
  cross-encoder reranking and court and date filters.
- **Analytics:** corpus statistics and a provision-overlap graph.
- **Benchmarks:** a built-in retrieval benchmark runner with stored runs.
- **Authentication:** JWT access and refresh tokens with revocation; Google
  sign-in.

### 3.7 Deployment

See Figure 6.

- **Configured:**
  - backend on Render (`render.yaml`: one worker, persistent disk for
    Chroma), Neon PostgreSQL over TLS, the Groq API;
  - frontend as a static build (`frontend/vercel.json`);
  - a `docker-compose.deploy.yml` alternative (backend, Redis and nginx).
- **Not verified:** a live production deployment was not checked during this
  report's preparation.

---

## 4. Implementation

| Area | Main files |
|---|---|
| RAG pipeline | `backend/app/services/ai/rag_pipeline.py`, `query_rewriter.py`, `reranker.py`, `lexical_index.py`, `embedding_service.py` |
| Temporal module | `backend/app/services/temporal/` (extraction, expressions, graph, reasoning, store) |
| Verification | `backend/app/services/verification/` (`claims.py`, `nli.py`, `verifier.py`) |
| API | `backend/app/api/v1/endpoints/` (auth, chat, cases, search, compare, summary, timeline, temporal, analytics, benchmarks, documents, verification) |
| Frontend | `frontend/src/pages/` (ChatPage, CaseViewerPage, ComparePage, SearchPage, UploadPage, AnalyticsPage, BenchmarksPage …) |
| Evaluation | `backend/benchmarks/research/`, `backend/scripts/run_research_eval.py` |

**Engineering practices:**
- Typed schemas (Pydantic v2, TypeScript).
- Async I/O throughout.
- Deterministic fallbacks whenever an LLM step fails.
- Explicit partial-result flags (for example, a timeline is marked partial
  when the LLM rate limit interrupted a section).
- Environment-specific configuration with TLS-verified database
  connections.

---

## 5. Testing

| Suite | Result (4 Dec 2026 unless stated) |
|---|---|
| Backend unit and API tests (5 Dec 2026, after Phase 1B, 2 and 2b) | **1,080 passed, 34 skipped, 0 failed**. Includes 33 answer-accuracy, 57 order-attribution and 15 legacy-chat privacy tests. |
| Backend integration tests on PostgreSQL (5 Dec 2026) | **23 passed, 1 skipped** (`pg_dump` not installed locally) |
| Frontend unit tests (Vitest) | 233 passed (re-run 4 Dec) |
| Frontend type-check and lint | Clean |
| API and integration tests (isolated test database) | 31 passed, 1 failed (a stale test that mocks a function the endpoint no longer calls; documented), 1 skipped |
| End-to-end browser checks | All 14 demonstration features exercised in a real browser on an isolated copy of the data (see `DEMO_READINESS.md`) |

Each defect fixed during the final sprint has a regression test built from
the exact failing case observed in the browser (see `CHANGELOG.md`):
- duplicate timeline events;
- uncached timelines and summaries;
- ignored search date filters.

---

## 6. Evaluation

### 6.1 Datasets

| Set | Content | Role |
|---|---|---|
| Event gold | 3 judgments (Rudul Sah, D.K. Basu, Arnesh Kumar): 38 events, 33 relations | Development |
| Temporal QA | 20 questions on the same judgments | Development |
| Held-out | Hussainara Khatoon: 6 events, 6 relations, 6 questions | Held-out (annotated before the extractor's output was seen) |
| Claims | 39 claims (true, and perturbed by negation, date, number, entity, fabrication) | Verifier test (same author) |
| Synthetic | 40 generated documents, 270 questions | Logic test |
| Retrieval v1 / v2 | 30 + 30 questions with labelled passages | Tuning / validation |
| End-to-end | 18 questions | Development (11 overlap the temporal QA set) |

**All labels were drafted with AI assistance; none have yet been reviewed by
a person.**

### 6.2 Results reproduced on the current code

| Set | Event F1 (lenient) | Relation accuracy | Temporal QA |
|---|---|---|---|
| Development | 0.935 | 28/33 = 0.85 [0.69, 0.93] | 17/20 = 0.85 [0.64, 0.95] |
| Held-out | 0.308 | 1/6 = 0.17 [0.03, 0.56] | 3/6 = 0.50 [0.19, 0.81] |
| Synthetic | 1.000 | 1.000 | 0.996 |

| Verifier | Accuracy | Macro-F1 | Unsupported P / R / F1 |
|---|---|---|---|
| NLI | 33/39 = 0.85 [0.70, 0.93] | 0.81 | 0.83 / 0.77 / 0.80 |
| Lexical | 25/39 = 0.64 [0.48, 0.77] | 0.54 | 1.00 / 0.23 / 0.38 |

Brackets are Wilson 95% intervals.

### 6.3 Preliminary results (not re-run on the current code)

- **Retrieval** (30 questions): hybrid Recall@10 0.587 vs BM25 0.457 vs
  dense 0.396. Partly tuned on this set.
- **End-to-end ablation** (18 development questions): accuracy 12/18 for
  baseline RAG vs 17/18 for the full system. Scored automatically; 11 of the
  questions overlap the temporal QA set.

### 6.4 Discussion

- **Extraction generalisation:** the gap between development (0.935) and
  held-out (0.308) extraction F1 is the main finding. The rules were refined
  on the development judgments and do not yet generalise.
- **Reasoning:** the synthetic results show that the reasoning logic is
  exact when the events are extracted correctly.
- **Verification:** the verifier clearly beats lexical overlap, but it misses
  about a quarter of unsupported claims.
- **Small samples:** every interval is wide because the sets are small.

---

## 7. Demonstration observations (4 Dec 2026)

Repeated live runs (3 per question) showed the following. These observations
are not a formal evaluation.

- **Reliable:**
  - the arrest-safeguards question, with D.K. Basu as the top source;
  - the follow-up "When was that case decided?" (3/3);
  - detention length in Rudul Sah (3/3);
  - refusal for a judgment that is not indexed (3/3).
- **Case attribution not yet verified:** "Which judgment laid down these
  requirements, and in which year?" was refused 2/3 times. The verifier does
  not use the passage's case name and date when it checks a claim.
- **A retrieval gap:** whole-corpus questions about Rudul Sah's compensation
  were refused. One phrasing produced a wrong negative answer, which the
  verifier marked only "partly supported". The same question scoped to the
  judgment ("What did the court order the State to pay him?") was answered
  correctly 3/3.

**After Phase 2 and 2b (4–5 Dec 2026).** These targeted the two failures
above. Full reports are in `docs/research/`.
- **Offline (regression tests and a replay of 110 stored development
  answers):**
  - correct D.K. Basu attribution answers are no longer reduced to refusals
    (refusals fell from 13 to 6 of 110);
  - the false "no compensation ordered" claims are removed;
  - the Rs. 30,000 order passage now reaches the model for the Rudul Sah
    compensation phrasings.
- **Live spot checks** (one run per question; questions and criteria written
  down beforehand):
  - Phase 2: 3 of 5 passed. One answer credited D.K. Basu with an order it
    only recounts from an earlier case, which Phase 2b then addressed.
  - Phase 2b: 5 of 7 passed and 2 were partial. This run used the code before
    the last two follow-ups and was not repeated.
- **Not evaluated:** no person has reviewed these answers, and the 39-claim
  gold-set scores are unchanged.

---

## 8. Limitations

- Gold labels are AI-drafted and not yet human-reviewed. A review by the
  project author is planned; it will not be independent.
- The datasets are small, with one held-out judgment and documented question
  overlaps.
- The verifier misses about one in four unsupported claims (gold-set recall
  0.77).
- Case and order attribution checks have only offline and small live
  evidence (§7). Most correct attribution claims are marked "partly
  supported".
- **F3:** correct "the court did not order this amount" sentences can be
  removed, because the NLI model misreads the negation.
- **F4:** an allegation ("the wife alleged …") can be restated as fact, and
  an added explanation is not detected.
- When the model misattributes an order, the verifier removes the sentence,
  but the answer can then be incomplete.
- Some phrasings fail to retrieve the key passage in whole-corpus search. The
  relevance gate passes some questions about judgments that are not in the
  corpus.
- The system depends on a hosted LLM and its rate limits.
- **Not production-ready:**
  - per-user privacy (Phase 1) and the legacy-chat filter (Phase 1B) are
    tested but not independently reviewed;
  - token refresh depends on Redis, which the deployment does not have;
  - rate limits cover the auth routes per IP, and LLM and upload routes per user (5 Dec 2026, uncommitted);
  - logout revokes only the refresh token; a password change ends every session (5 Dec 2026, uncommitted);
  - the WebSocket endpoint is unused and defective.

---

## 9. Conclusion and future work

ChronoLegal shows that a legal research assistant can be built to prefer
traceability over fluency:
- answers come from cited passages;
- temporal facts come from an explicit event graph;
- unsupported claims are removed;
- the system refuses when it lacks evidence.

**Future work:**
- complete the human review of the labels, and add an independent second
  reviewer;
- build new held-out judgments;
- evaluate case and order attribution on new, human-labelled questions;
- make the verifier aware of negation and allegations (F3, F4);
- use learned event extraction to close the generalisation gap;
- broader rate limiting and token-version revocation.

---

## References

References [1]–[22] are listed, with verification notes, in
`docs/project-stage-1/Literature_Review_Sources.md`. Only those references are
cited here.
