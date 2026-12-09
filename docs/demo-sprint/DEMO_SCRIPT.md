# ChronoLegal: live demo script (about 10–11 minutes)

**For:** the presenter at the final-year demonstration and the award video.

Every expected output below was observed in the browser on 2026-12-04, on
the isolated local stack with the six indexed public Supreme Court judgments.
The chat questions in the main path are the ones that answered correctly in
**3 of 3** repeated runs. Wording varies between runs because the LLM is not
deterministic; the facts did not.

Use only the demo account and the public judgments listed here. Never use a
private or confidential document.

---

## A. Before the audience arrives (20 minutes before)

1. **Start the stack**, with your demo database and index, never production
   data. Start the backend, wait for `/health` to return `healthy`, then
   start the frontend. Log in with the demo account.
2. **Check the Library** shows 6 judgments and 1,486 passages: Rudul Sah,
   D.K. Basu, Arnesh Kumar, Hussainara Khatoon, Prakash Singh, R.C. Poudyal.
   Since the privacy fix (`docs/security/PHASE_1_PRIVACY_AUDIT.md`), uploads
   are private to their uploader. If the Library is empty:
   - start the backend with `PUBLIC_UPLOADER_IDS` set to the accounts that
     uploaded these six public judgments; or
   - log in as that account.

   Benchmarks now appears only for admin accounts.
3. **Pre-warm** (complete timelines and summaries are now cached on the
   server; this does not change any output):
   - Rudul Sah → **Timeline** tab. Wait until it shows events with no
     "Partial timeline" banner. If the banner appears, click *Try Again* after
     a minute.
   - Rudul Sah → **Summary** → *Concise* → *Generate*.
   - Rudul Sah → **Events & Graph** (the graph loads from disk).
   - The cache lives in the backend process, so **do not restart the backend
     after pre-warming.**
4. **Prepare the upload file:** a short public Supreme Court judgment PDF
   that is **not** one of the six above. Download it beforehand from the
   official Supreme Court of India website. Check that its file name contains
   no personal information.
5. **Open the browser tabs:** Dashboard; a second tab with `docs/demo-sprint`
   screenshots (backup); the evaluation slide.
6. **Know the rate limit:** the LLM provider allows about 8,000 tokens per
   minute on the current plan, and one chat answer uses roughly 2,000–4,000.
   **Leave about 20–30 seconds between LLM questions** by talking over the
   pause. If you see "The AI model is busy right now", wait one minute and
   press send again.
7. **Know the daily quota.** The same plan also allows only **200,000 tokens
   per day** (roughly 50–80 chat answers, fewer if uploads and compares are
   included). Testing on 4 December used it all up by mid-morning, after
   which every LLM feature returned "busy" for the rest of the day. So:
   - do at most **one** full rehearsal on demo day, and none in the hour
     before;
   - if the same Groq key is used by the deployed site, its users share the
     same quota: use a separate key for the demo if you can;
   - if the quota is gone, switch to the backup demo (section C) at once.
8. **Don't click the "Research starters"** on the empty chat page. They are
   fixed examples (basic structure, free speech) about judgments that are
   not in this library, so the system will correctly refuse, which looks
   like a failure. Type the questions below instead.

---

## B. The script

| # | Time | Action | Expected output (observed) | What to say | Can fail if… | Fallback |
|---|---|---|---|---|---|---|
| 1 | 0:00 | Title slide | — | "Legal judgments are long, and the questions lawyers ask are about evidence and sequence: who decided what, when, and how long something took. A chatbot that sounds confident but invents a date is dangerous here. ChronoLegal answers only from the judgments, shows its evidence, and checks its own claims." | — | — |
| 2 | 0:45 | **Dashboard**, then the architecture slide (`diagrams/01_system_architecture.png`) | "Searching 6 judgments across 1 court"; recently indexed judgments | "React frontend, FastAPI backend. LegalBERT embeddings in ChromaDB, Postgres for cases and conversations, a cross-encoder reranker and an NLI verifier run locally; the LLM is Groq-hosted." | — | Architecture slide only |
| 3 | 1:30 | **Upload Judgment** → choose the prepared PDF → *Process Judgment* | Five stages tick through (extract → structure → entities → embeddings → index), then "Judgment added successfully", with court, year and the number of chunks | "Upload extracts the text, splits it along its legal structure, extracts entities with the LLM, embeds each passage, and indexes it. The judgment's events are extracted for the temporal graph." | Slow CPU; LLM busy during entity extraction | Talk through the stages. If it fails, show `screenshots/04_upload_done.png` and move on: the rest of the demo does not depend on the upload |
| 4 | 2:30 | **Legal AI Chat** → *New Research* → ask: **"What safeguards must the police follow when arresting a person?"** | A list of safeguards (arrest memo, informing a relative, diary entry, notifying the police station within 8–12 hours…), cited [1]–[5]; sources are D.K. Basu v. State of West Bengal, 1996, relevance 96–100% | "Retrieval is hybrid (dense plus keyword), reranked by a cross-encoder. It only answers because the evidence passed the gate." | LLM busy (wait, resend) | `screenshots/05_chat_answer_with_verification.png` |
| 5 | 3:30 | Expand **Claim-level evidence check** | e.g. "6 supported · 2 partially supported · 1 unsupported", "1 unsupported statement removed", *Show original draft* | "Every sentence of the draft is checked against the passages with an NLI model and fact checks. Unsupported claims were removed before you saw the answer; partly supported ones are labelled." Counts vary per run; don't promise a number | — | `screenshots/05_chat_answer_with_verification.png` |
| 6 | 4:00 | Expand source **[1]** → **View Source** | The original PDF page of D.K. Basu with the cited passage | "Every citation opens the exact page it came from: the answer is checkable." | — | `screenshots/06_citation_card.png` and `screenshots/07_citation_source_page.png` |
| 7 | 4:30 | Back in the chat, ask the follow-up: **"When was that case decided?"** | "The judgment in D.K. Basu v. State of West Bengal was delivered on 18 December 1996", 1 supported; "Temporal reasoning used · WHEN · answered" | "'That case' has no meaning on its own. The query rewriter resolves it from the conversation, and the date comes from the judgment's event graph." | Rarely refused | Say "it refused rather than guess", then show `screenshots/08_followup_when_decided.png` |
| 8 | 5:15 | Open **Browse Library** → *Rudul Sah v. State of Bihar* → **Summary** tab (pre-warmed) | Structured summary: Article 32 / Article 21 issues; Rs 30,000 interim compensation; released 16 Oct 1982 | "An LLM summary of the judgment: useful for orientation, but here the evidence-checked parts are chat and the graph." | Cache lost after a backend restart (then it generates in about 10 s) | `screenshots/10_case_summary.png` |
| 9 | 5:45 | **Timeline** tab (pre-warmed) | Dated events from 25.3.67 (received from Hazaribagh jail) to 26 April 1983, in date order | "A readable chronology of the judgment." | Rate limit gives "Partial timeline" | *Try Again* after a minute, or `screenshots/11_timeline_partial_banner.png` |
| 10 | 6:15 | **Events & Graph** tab | "Temporal knowledge graph: 19 events · 15 dated (13 to the day)", event lanes, and the extracted-events table with verbatim sentences | "This is extracted by rules, not the LLM. Every event keeps the sentence it came from and its date at the precision the judgment states." | — | `screenshots/12_events_graph.png` |
| 11 | 7:00 | In *Ask a temporal question* type **"How long was it between the acquittal and the release?"** → *Ask* | "Answered from the event graph": acquittal E004 1968-06-03 → release E005 1982-10-16; **5248 days (14 y, 4 m, 13 d)**, each with its source sentence | "No language model here. The dates are read from the text and the gap is computed in code, exactly, because both dates are day-precise." | — (deterministic) | — |
| 12 | 7:45 | **Research in Chat** (button on the case page) → ask **"What did the court order the State to pay him?"** | Scoped to Rudul Sah: "directed the State of Bihar to pay … an additional sum of Rs 30,000 … in addition to the Rs 5,000 already paid", supported | "Research can be scoped to one judgment; then retrieval searches that whole judgment." | LLM busy | Ask "What did the court order the State to pay the petitioner?" (also 3/3) |
| 13 | 8:30 | **Compare Cases** → A = Rudul Sah, B = Hussainara Khatoon → *Compare Cases* (about 30 s; talk while it runs) | Side-by-side table (court, year, bench, provisions, core issue, decision) and "How are these judgments related?" | "Both are Article 21 cases about illegal detention: one about compensation after detention, the other about undertrials waiting for trial." | LLM busy or slow | `screenshots/14_compare.png` |
| 14 | 9:15 | **New Research** → ask **"What did the Supreme Court decide in Navtej Singh Johar v. Union of India?"** | "The uploaded legal corpus does not contain sufficient evidence to answer this question." | "That judgment is not in the library, so it declines, instead of answering from the model's memory." | — (3/3 refused) | No screenshot was captured; describe the refusal (it refused in 3 of 3 runs) |
| 15 | 9:45 | **Analytics** | 6 judgments · 1 court · 1979–2014 · provision-overlap graph (Article 21 links D.K. Basu, Rudul Sah, Hussainara…) | "Corpus-level view: which judgments share provisions." | — | `screenshots/16_analytics.png` |
| 16 | 10:15 | Evaluation slide (from `RESEARCH_EVIDENCE.md`) | — | "On the development judgments, event extraction F1 is 0.94; on a held-out judgment it is 0.31, so it does not yet generalise. The verifier classifies 85% of 39 test claims correctly, against 64% for a word-overlap baseline. The labels are AI-drafted and not yet human-reviewed. These are early, small-sample results." | — | — |

**Do not ask in the live demo** (observed failures, see the readiness report):
- "Which judgment laid down these requirements, and in which year?" (refused
  2 of 3 times: the case-attribution limitation);
- "What compensation did the Supreme Court order for Rudul Sah?" (refused, or
  once wrongly answered "no compensation");
- questions about Navtej Johar as if it were indexed.

---

## C. Backup demo (LLM provider down, or no network)

Everything below works **without the LLM**. Open the pages in this order:

1. Dashboard and Library: real counts.
2. Rudul Sah → **Judgment** tab: full text.
3. **Events & Graph**: the graph, the events table, and the temporal question
   box (no LLM). Ask:
   - "How long was it between the acquittal and the release?"
   - "What is the chronological sequence of events?"
4. **Timeline** and **Summary**, if they were pre-warmed in the same backend
   process (cached).
5. **Search**: works without the LLM. The query rewrite times out and the
   search continues with the original wording. Try "compensation for illegal
   detention".
6. **Analytics**, and **Benchmarks** (previous runs; admin accounts only
   since the privacy fix).
7. For chat, compare and verification, show the screenshots in
   `docs/demo-sprint/screenshots/` and say clearly that they are recordings
   from the 4 December test run.

If the backend itself will not start, present from the screenshots and
diagrams only, and say so.

---

## D. Recording the award video (3–5 minutes)

Use steps 4–7, 10–11, 14 and 16. Record each step as a separate clip, so a
rate-limit pause can be cut without editing any output. Leave the counts and
wording exactly as they appeared.
