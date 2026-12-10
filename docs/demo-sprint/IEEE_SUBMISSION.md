# ChronoLegal: IEEE Computer Society AI Rising Stars Award, nomination materials

**For:** the college nominator (who fills in the IEEE portal) and the student
team. Placeholders in [brackets] are details only the nominator or the team
can supply. Draft prepared 2026-12-04; updated 2026-12-10 after the
pre-release audit (`docs/research-readiness/FINAL_PRE_RELEASE_AUDIT.md`).

**What can be checked where:** the code, tests, the development-set results
(`benchmark_results/research_2026-12-01_final/`,
`benchmark_results/retrieval_2026-10-12/`) and the evaluation reports under
`docs/research-readiness/` are in the repository. The held-out benchmark
files and results (`benchmark_results/heldout_2026-12-08/`) and the ablation
suite runs (`benchmark_results/suites/`) are **not yet committed**; they are
held locally pending a commit decision, so the §6.2 figures cannot yet be
checked from the public repository.

---

## 0. Requirements (checked 2026-12-04)

The official pages block automated reading, so these were checked through
the pages' search listings and the IEEE awards portal page. **The nominator
should open the official page once and confirm each line before
submitting.**

| Item | What the official sources say | Status |
|---|---|---|
| Purpose | Honours "undergraduate excellence, innovation, and responsible advancement" in AI; "student-led or mentor-supported projects that demonstrate originality", clear AI integration and "measurable societal or technological impact" | Consistent across sources |
| Who is nominated | Undergraduate students (individuals or small teams with mentors, per the award page excerpts) | Nominator to confirm team size and recent-graduate rules |
| Nominator | **Our case: the college submits the nomination.** General CS rule: voting Board of Governors members and current Award Committee members may not nominate or endorse | Self-nomination question resolved: the college is the nominator |
| IEEE membership | computer.org award page and press release: **not required**. The July 2026 IEEE TAB Awards Manual says nominees "must be an IEEE member of any grade" | **Conflict.** Nominator to confirm with IEEE CS awards staff (or the student(s) take student membership as a precaution) |
| Required materials | Completed nomination form; **proposed citation of no more than 25 words**; comprehensive description of technical achievements and impact | Confirmed in search excerpts |
| Endorsements | **At least two letters of endorsement** "from a recognized authority". An earlier excerpt also said at least one endorser should be from outside the nominee's institution | Two letters confirmed; the outside-institution rule needs confirming |
| Deadline | **15 December 2026, 11:59 PM.** computer.org says EST, the portal says EDT | **Submit by 14 December** to avoid the ambiguity |
| Criteria | Innovation and originality 40%; impact and applicability 30%; the remainder (technical rigour, exposition) not fully visible in excerpts | Partly confirmed |
| Portal | ieee.secure-platform.com (IEEE Computer Society Awards) | Confirmed |

Sources:
- [Award page](https://www.computer.org/volunteering/awards/ai-rising-stars)
- [Announcement](https://www.computer.org/press-room/2026-ai-awards-endowed)
- [IEEE awards portal](https://ieee.secure-platform.com/a/page/society_awards/computersocietyawards)
- [IEEE TAB Awards Manual, July 2026](https://ta.ieee.org/images/files/tab_awards_and_recognition_manual.pdf)

---

## 1. Proposed citation (at most 25 words)

Pick one. Word counts include every word.

- **A (21 words):** For ChronoLegal, a legal research assistant that answers
  from cited court-judgment passages, reasons deterministically about legal
  timelines, and flags unsupported claims.
- **B (22 words):** For developing ChronoLegal, which combines hybrid
  retrieval, temporal knowledge graphs and claim-level verification to give
  traceable, evidence-grounded answers from Indian court judgments.
- **C (22 words):** For ChronoLegal: trustworthy AI legal research that
  grounds answers in cited judgments, reasons over legal timelines, and
  checks every claim against evidence.

Recommendation: **B**. It names the three technical contributions without
overstating them. **Do not use C:** "checks every claim" is not accurate.
Only the first 15 factual claims of an answer are checked, sentences phrased
as "X does not provide …" are skipped, and in the chat UI an unverified
draft is shown while the answer streams (see §4, Claim verification).

---

## 2. Technical achievement (summary paragraph)

ChronoLegal is a working, web-based legal research system for Indian
Supreme Court judgments. A user uploads a judgment (PDF, DOCX or TXT). The
system:

- splits it along its legal structure;
- extracts its entities and dated events;
- indexes it for hybrid semantic and keyword search.

The user then asks questions in plain English. Each answer is built only from
retrieved passages of the judgments and cites them. Passages are retrieved
with dense LegalBERT embeddings fused with BM25 and reranked by a
cross-encoder. Every passage can be opened at its page in the original
document.

Three research components go beyond a standard retrieval-augmented
generation (RAG) chatbot:

1. **An evidence gate.** It refuses to answer when the best retrieved
   evidence is too weak.
2. **A temporal knowledge graph built from each judgment.** Rule-based event
   extraction and a NetworkX graph let questions about order, intervals and
   durations ("How long after his acquittal was he released?") be answered
   deterministically, with the source sentence for every date.
3. **Claim-level verification.** Each generated answer is split into claims.
   Up to 15 factual claims per answer are checked against the retrieved
   passages with a natural-language-inference model plus date, number and
   name checks. Claims the evidence does not support are removed from the
   final answer, and partly supported claims are kept with a label. In the
   chat UI the unverified draft streams first and is replaced when
   verification finishes.

The system also keeps context across follow-up questions, generates case
timelines and summaries, compares two judgments, and has an analytics
dashboard and a built-in benchmark runner.

---

## 3. Innovation and originality (40%)

- **Temporal reasoning that does not trust the language model with dates.**
  - Legal questions are often about sequence and delay: how long someone was
    detained, what happened before an appeal was filed.
  - Language models are unreliable at date arithmetic. ChronoLegal reads the
    events from the judgment text, keeps each date at the precision it was
    stated (day, month or year), and computes order and gaps in code. For
    example: *5,248 days (14 years, 4 months, 13 days) between the acquittal
    on 3 June 1968 and the release on 16 October 1982*, each date linked to
    the sentence it came from.
  - Exact day counts are produced only when both dates are day-precise.
- **Verification that edits the answer, not just scores it.**
  - The verifier's output changes what the user sees: unsupported claims are
    removed, partly supported ones are marked, and the original draft stays
    available for inspection (behind "Show verification", off by default).
  - Citation correctness (does the cited passage support the claim?) is
    measured separately from claim support. It is not yet acted on: on the
    held-out set, mean draft citation correctness was 0.417
    (`benchmark_results/heldout_2026-12-08/results/answers_run1/summary.json`).
- **Refusal as a first-class outcome.** Questions outside the indexed
  judgments are declined rather than answered from the model's general
  knowledge. In our tests, a question about a judgment that is not in the
  corpus was refused 3 times out of 3.
- **Built for inspection.** Every number in the interface (reranker relevance,
  verification counts, temporal reasoning status) comes from the pipeline
  itself, and every cited passage opens at its page in the original document.

Originality claim, stated carefully: the individual techniques (dense and
BM25 retrieval, cross-encoder reranking, NLI verification, event graphs) are
established. The contribution is their integration into one inspectable
pipeline for Indian legal judgments, where temporal reasoning and claim
verification feed directly into what the user is shown. We have not done a
systematic literature comparison that would let us claim this combination is
unique.

---

## 4. Technical methodology

### Ingestion

- Text extraction from PDF, DOCX and TXT.
- Structure-aware chunking (numbered paragraphs, headings).
- LLM-based named-entity extraction (judges, courts, Acts, sections, parties).
- LegalBERT embeddings (`nlpaueb/legal-bert-base-uncased`, 768 dimensions)
  stored in ChromaDB.
- Case and passage records stored in PostgreSQL.

### Retrieval

1. An LLM rewrites the question into a search query. In a conversation, the
   rewrite resolves references to earlier turns, with deterministic fallbacks
   when the rewrite is unusable.
2. Dense search and BM25 run in parallel and are fused with Reciprocal Rank
   Fusion.
3. A cross-encoder (`ms-marco-MiniLM-L-6-v2`) reranks the candidates.
4. An evidence gate (minimum reranker score 0.6) decides whether to answer at
   all.

### Generation

- Groq-hosted `openai/gpt-oss-20b`, prompted to answer only from the numbered
  passages and to cite them.

### Temporal module

- Rule-based extraction (version rule-1.2; rule-1.3 since 2026-12-09) of about 15 legal event types, with
  dates at their stated precision and the exact source sentence.
- Relations (BEFORE, AFTER, SIMULTANEOUS, INCLUDES, OVERLAP) come from dates
  and explicit ordering words.
- Contradictions are reported.
- A deterministic reasoner answers WHEN, BEFORE, AFTER, BETWEEN, ORDER, GAP and
  SEQUENCE questions. Its result and evidence are added to the chat answer.

### Claim verification

- The answer is segmented into claims.
- Each claim is checked with an NLI cross-encoder
  (`cross-encoder/nli-deberta-v3-small`) against the retrieved passages.
  Support may come from a passage other than the one the claim cites.
- Key facts (dates, numbers, provisions, names) must also appear in the
  evidence.
- Each claim is labelled SUPPORTED, PARTIALLY SUPPORTED or UNSUPPORTED.
  An unsupported claim is also marked as *contradicted* or *unverifiable*.
- Unsupported claims are removed. If nothing remains, the system refuses.
- **Case attribution:** a claim that names a judgment, or gives its decision
  year, is checked against that judgment's own metadata (name and decision
  date). A judgment that is only quoted inside another judgment gets no such
  support, which keeps "established in" apart from "cited in". A wrong
  decision date counts as contradicted.
- **Order attribution:** each amount in a passage is classified: this
  judgment's own operative order, an order recounted from an earlier case,
  another court's order, a request, or an amount that was not ordered.
  Amounts written in words are included. A claim that a judgment ordered an
  amount is kept only if that judgment's own passages state it as its order.
  Negated claims ("did not order …") are not treated as order claims.
- **Negative claims** ("the court did not order …") need a passage that
  states them. Missing evidence is not treated as proof.
- **Limits (pre-release audit, 2026-12-10):**
  - only the first 15 factual claims are checked (`MAX_CLAIMS = 15`); later
    claims stay in the answer unchecked;
  - sentences about what is not stated or provided ("X does not provide …")
    are skipped as "absence" statements;
  - partly supported claims are kept with a marker; the one held-out
    fabrication passed as two partly supported claims (§6.2);
  - if the NLI model fails to load, a lexical fallback is used that does
    not handle negation;
  - in the chat UI the draft streams before verification; if verification
    raises an error, the unverified draft is saved without a verification
    record;
  - a rule that dissenting or separate opinions and party submissions cannot
    support "the Court held" claims is being added in the current
    remediation; no results are reported for it.

### Engineering

- FastAPI (async SQLAlchemy and PostgreSQL) backend; React 19 and TypeScript
  frontend.
- JWT authentication with refresh-token revocation.
- Per-user privacy: an uploaded judgment, and everything derived from it, is
  readable only by its uploader, unless the deployment publishes that
  uploader. Older chat answers that cite a judgment the reader can no longer
  read are hidden.
- 1,201 backend tests pass, 58 skipped, and 389 frontend tests pass, run
  locally on 2026-12-09 (`FINAL_PRE_RELEASE_AUDIT.md`). The 39 database
  integration tests were skipped in that run. GitHub CI on that commit was
  red (formatting step), and is being repaired. (Earlier record: 1,080
  backend passed, 34 skipped, on 5 Dec 2026.)

---

## 5. Impact and applicability (30%)

- **Who it helps:** law students, researchers and legal-aid workers who must
  find the passage that answers a specific question in long, densely written
  judgments. A typical judgment in our corpus runs from 18,000 to 70,000
  characters, and one is 968 passages long.
- **Why trust matters here:** in law a confident but unsupported answer is
  worse than no answer. ChronoLegal's design choices all trade fluency for
  traceability:
  - the refusal gate;
  - claim removal;
  - verbatim source sentences for every date;
  - one click from a citation to its page in the original document.
- **Generality:** the pipeline is not specific to the judgments indexed
  today (five in the live index; six in the held-out evaluation). Any judgment can be uploaded and becomes searchable, comparable and
  analysable. The temporal module applies to any document with dated events,
  such as contracts, case files and regulatory histories.
- **Responsible use:** the application states on every answer that it is not
  legal advice and that answers should be checked against official sources.

[Nominator: if there is a real-world pilot, user feedback, or a course or
legal-aid clinic that has used it, add it here with dates. Do not add
anything that has not happened.]

---

## 6. Evaluation and results

**Status:** all evaluations below use gold labels drafted with AI assistance.
These labels have **not yet been reviewed by a person** (0 of 166 items in
§6.1/§6.3; the 90-question held-out set in §6.2 is likewise AI-annotated and
its answers AI-graded). The
datasets are small, and every evaluation was designed by the project team. No
independent validation has been done.

### 6.1 Reproduced on the current code (2026-12-04)

These deterministic evaluations were re-run on the current code: commit
`3df5b01` plus uncommitted changes, with gold-file SHA-256 hashes recorded.
They gave **exactly the same numbers** as the published 2026-12-01 run.

**Temporal event extraction and reasoning**

| Set | Events: P / R / F1 (lenient) | Relation accuracy | Temporal QA accuracy |
|---|---|---|---|
| Development (3 judgments; the system was tuned on these) | 0.923 / 0.947 / **0.935** (36 TP, 3 FP, 2 FN) | 28/33 = 0.85 [0.69, 0.93] | 17/20 = 0.85 [0.64, 0.95] |
| **Held-out (1 judgment, never used for development)** | 0.286 / 0.333 / **0.308** (2 TP, 5 FP, 4 FN) | 1/6 = 0.17 [0.03, 0.56] | 3/6 = 0.50 [0.19, 0.81] |
| Synthetic logic test (40 generated documents) | 1.000 / 1.000 / 1.000 | 1.000 | 0.996 (n = 270) |

Brackets are Wilson 95% confidence intervals computed from the counts shown.

**The honest reading of this table:**
- The extractor works well on the judgments it was developed on.
- It **does not yet generalise**: on the single held-out judgment, extraction
  F1 falls to 0.31.
- The held-out temporal figures (Hussainara only, n = 6) have **not been
  re-evaluated** since the rule-1.3 extractor change or the case knowledge
  graph (2026-12-09), so no improvement is claimed.
- The synthetic result shows that the reasoning logic is correct when events
  are extracted correctly. It says nothing about real-world accuracy, because
  the same author wrote the synthetic templates and the rules.

**Claim-level verification (39 claims over real passages)**

| Method | Three-way accuracy | Macro-F1 | Unsupported-claim detection: P / R / F1 |
|---|---|---|---|
| NLI verifier (used in ChronoLegal) | 33/39 = **0.85** [0.70, 0.93] | 0.81 | 0.83 / 0.77 / 0.80 |
| Lexical-overlap baseline | 25/39 = 0.64 [0.48, 0.77] | 0.54 | 1.00 / 0.23 / 0.38 |

- The thresholds were fixed before the claim set was written, but the same
  author wrote both.
- The verifier misses about one in four unsupported claims (recall 0.77).

### 6.2 Held-out evaluation (frozen 2026-12-08)

**AI-annotated, AI-graded, not lawyer-validated.** 90 questions over six
judgments (78 answerable, 12 unanswerable), written by AI annotators (Claude)
from the judgment text alone and frozen before any system ran on them
(`benchmark_results/heldout_2026-12-08/FREEZE.json`). The answer grader was
also Claude. These files are not yet committed (see the note at the top).

**Corpus caveat:** the evaluation used an index of 1,486 passages over 6
judgments (`FREEZE.json`). The live system now indexes 1,362 passages over 5
judgments (one judgment removed afterwards), so these figures describe the
evaluated corpus, not the system now running, and the 78-question set no
longer validates against the live index.

**Retrieval (78 answerable questions; query rewriting off).** Source:
`benchmark_results/heldout_2026-12-08/results/retrieval/REPORT_TABLES.md` §A.

| System | Recall@10 | MRR@10 | nDCG@10 | Hit@10 |
|---|---|---|---|---|
| BM25 | 0.562 | 0.714 | 0.535 | 71/78 |
| Dense (LegalBERT) | 0.317 | 0.434 | 0.294 | 47/78 |
| Hybrid, no reranker | 0.549 | 0.688 | 0.521 | 69/78 |
| **ChronoLegal (hybrid + reranker)** | **0.643** | **0.854** | **0.666** | **75/78** |

- ChronoLegal minus BM25 (paired bootstrap, 10,000 resamples, 95% CI):
  Recall@10 +0.081 [+0.039, +0.125]; MRR@10 +0.140 [+0.068, +0.216];
  nDCG@10 +0.131 [+0.085, +0.180].
- The reranker's contribution (hybrid minus hybrid without reranker):
  Recall@10 +0.094 [+0.053, +0.140].
- Hit@10 is "at least one relevant passage in the top 10"; it is not recall.

**Answers (45 questions: 33 answerable, 12 unanswerable; full pipeline with
query rewriting, non-streaming path, one run).** Source:
`benchmark_results/heldout_2026-12-08/results/answers_run1/STATS.md`
(Wilson 95% intervals) and `summary.json`.

| Measure | Result |
|---|---|
| Correct among the 23 answered | 16/23 = 70% [49%, 84%]; 1 incorrect |
| Answerable: correct | 16/33 = 48% [33%, 65%] |
| Answerable: unnecessary refusals | 10/33 = 30% [17%, 47%] |
| Unanswerable: correctly declined | 11/12 = 92% [65%, 99%] |
| Unanswerable: fabricated | 1/12 = 8% [1%, 35%] |
| Cited passages from the question's own judgment | 38/38 |
| Answers citing a labelled relevant passage | 19/23 = 83% [63%, 93%] |
| Draft citation correctness at passage level (NLI, mean) | 0.417 |

- The fabrication (hrc-16) passed verification as two partly supported
  claims.
- Full reports: `docs/research-readiness/RETRIEVAL_EVALUATION.md` and
  `ANSWER_EVALUATION.md`.

### 6.3 Earlier development-set results (not re-run on the current code)

- **Retrieval**, on 30 questions over 4 judgments with 200 labelled relevant
  passages, using whole-corpus search: hybrid Recall@10 0.587 vs BM25 0.457 vs
  dense 0.396; MRR@10 0.769.
  - The retrieval settings were tuned partly on this same question set, so it
    is not a held-out test.
- **End-to-end ablation**, on 18 questions with the LLM in the loop: answer
  accuracy rose from 12/18 (baseline RAG) to 17/18 (full system).
  - These are development-set questions, and 11 of the 18 duplicate the
    temporal QA development questions.
  - They were scored automatically against expected facts.
  - This 18-question ablation was not re-run. The held-out answer evaluation
    in §6.2 measures the full system on unseen questions, but it has no
    baseline-RAG arm, so it does not replace this comparison.

### 6.4 What these results do and do not show

- **They show:**
  - a complete, working system;
  - reproducible deterministic components;
  - a measurable benefit from the verifier over a lexical baseline;
  - deterministic temporal reasoning that is exact when extraction is right.
- **They do not show:**
  - generalisation of the temporal extractor to unseen judgments (held-out
    n = 6, F1 0.31);
  - human-validated accuracy;
  - performance at scale (6 judgments, 1,486 passages evaluated; the live
    index now has 5 judgments, 1,362 passages).

---

## 7. Limitations and future work

**Limitations (all disclosed):**
- **Labels:** the gold labels are AI-drafted and not yet human-reviewed. A
  review by the project author is in progress; it is not an independent
  validation.
- **Small data:** 6 judgments, one held-out judgment for the temporal
  evaluation, 39 claims, 18 end-to-end development questions, and a
  78/45-question AI-annotated held-out set (§6.2). The overlaps between question sets are documented.
- **Generalisation:** the temporal extractor does not yet generalise (held-out
  F1 0.31).
- **Case and order attribution (now checked, with limits):** the verifier
  checks a judgment's own name, its decision date, and which court made an
  order. The evidence for this is small:
  - offline regression tests;
  - a replay of 110 stored development answers (answers reduced to a refusal
    fell from 13 to 6);
  - two small live spot checks, run once each: 3 of 5 passed, then 5 of 7
    passed with 2 partial.

  Remaining weaknesses:
  - most correct attribution claims are marked "partly supported";
  - the model can still misattribute a recounted order in its draft. The
    verifier removes that sentence, which can leave the answer incomplete;
  - correct "the court did not order this amount" sentences can be wrongly
    removed by the NLI model (F3);
  - an allegation can be restated as fact, and an added explanation is not
    detected (F4).

  The 39-claim gold-set results are unchanged (unsupported-claim recall
  0.77).
- **Retrieval gaps:** payment questions now also search with payment
  wording, and add passages that state an amount. This was confirmed offline
  for the Rudul Sah compensation phrasings. A wider evaluation has not been
  done, and the relevance gate still passes some questions about judgments
  that are not in the corpus.
- **Dependence on the hosted LLM:** answers depend on a hosted model and its
  rate limits.
- **Not production-ready:**
  - per-user privacy is implemented and tested, but has not been reviewed
    independently;
  - token refresh needs Redis, which the deployment does not have;
  - there is no hosted deployment with real users.

**Future work:**
- human review of all labels, and a second, independent reviewer;
- new held-out judgments;
- an evaluation of case and order attribution on new, human-labelled
  questions;
- negation-aware and allegation-aware verification (F3, F4);
- learning-based event extraction to close the generalisation gap.

---

## 8. Figures to attach

Diagrams: see `DIAGRAMS.md`. Screenshots from the 2026-12-04 browser run: see
`screenshots/`.

| Figure | File |
|---|---|
| System architecture | DIAGRAMS.md §1 |
| Retrieval and verification pipeline | DIAGRAMS.md §2 and §5 |
| Temporal knowledge graph in the app | screenshots/12_events_graph.png |
| Deterministic temporal answer | screenshots/13_graph_temporal_answer.png |
| Answer with claim-level verification | screenshots/05_chat_answer_with_verification.png |
| Citation opened at its source page | screenshots/07_citation_source_page.png |
| Case comparison | screenshots/14_compare.png |
| Refusal outside the corpus | not captured: record it when the LLM quota allows (no screenshot exists yet) |

---

## 9. Demo video outline (3–5 minutes, if the form asks for one)

1. **0:00–0:30, the problem.** Long judgments, questions about sequences and
   delays, and why an unsupported answer is dangerous in law.
2. **0:30–1:30, grounded Q&A.**
   - Ask "What safeguards must the police follow when arresting a person?"
   - Show the citations, open one at its PDF page, and expand the claim-level
     evidence check.
3. **1:30–2:15, follow-up.** Ask "When was that case decided?" Context is
   kept, and the answer (18 December 1996) is supported.
4. **2:15–3:15, temporal reasoning.**
   - Open Rudul Sah → Events & Graph.
   - Ask "How long was it between the acquittal and the release?" The answer
     is computed from the graph with no LLM: 14 years, 4 months, 13 days,
     with source sentences. (The jailor's affidavit gives a different
     acquittal-order date, 30.8.68; the UI does not yet flag this conflict.
     Avoid "which court ordered the release" questions until the
     court-attribution fix lands.)
5. **3:15–3:45, refusal.** Ask about a judgment that is not indexed. The
   system declines.
6. **3:45–4:30, evidence.** Show the evaluation table, including the held-out
   result, and state the limitations in one sentence.

Record with the pre-loaded demo corpus (see `DEMO_SCRIPT.md`). Record each
segment separately, so a rate-limit pause can be cut without editing any
output.

---

## 10. Submission checklist

**Before the nominator opens the form:**
- [ ] The nominator confirms on the official page: team size, membership
      rule, the outside-institution endorser rule, and the description
      length.
- [ ] Nominee details: [names, year of study, institution, mentor(s)]. Each
      nominee confirms they are an undergraduate.
- [ ] Two or more endorsers have agreed to write. Send them
      `ENDORSER_BRIEFING.md`. Endorsers write their own letters; the team
      does not draft them.
- [ ] Citation chosen (§1); 25 words or fewer.
- [ ] Description (§2–§7) pasted and checked against the form's length
      limit.
- [ ] Figures exported (DIAGRAMS.md rendered to PNG; screenshots).
- [ ] Every number in the description appears in §6, with its sample size.
- [ ] The statement that the labels are AI-drafted and not yet human-reviewed
      is present. If the review finishes, update it to "reviewed by the
      project author (not independent)".
- [ ] Optional video recorded (§9).

**Submit:**
- [ ] Submit by **14 December 2026**, which avoids the EST/EDT ambiguity.
- [ ] Save the confirmation email or PDF.

---

## 11. Things this document deliberately does not do

- It contains no endorsement letters and no wording for them.
- It does not claim independent validation, human-reviewed labels, or
  results on the current code that were not re-run.
- It does not state national case-pendency figures. If the nominator wants
  one, cite the National Judicial Data Grid with the date it was read.
