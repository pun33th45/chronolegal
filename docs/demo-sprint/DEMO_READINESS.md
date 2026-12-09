# ChronoLegal: demo readiness audit (2026-12-04)

**For:** the presenter and the project supervisor.

**How this was tested:**
- End-to-end in a headless Chrome browser against an isolated local stack:
  local PostgreSQL 16, a copy of the Chroma index, and six public Supreme
  Court judgments (1,486 passages);
- with a test account on that stack only;
- with no production data and no production actions.

A feature is marked WORKING only if it was seen working in the browser. Unit
tests alone were not counted.

**Corpus:**
- Rudul Sah v. State of Bihar (1983)
- D.K. Basu v. State of West Bengal (1996)
- Arnesh Kumar v. State of Bihar (2014)
- Hussainara Khatoon v. Home Secretary, Bihar (1979)
- Prakash Singh v. Union of India (2006)
- R.C. Poudyal v. Union of India (1993)

## 1. Feature status

| # | Feature | Status | Evidence (browser, 2026-12-04) | Limitation |
|---|---|---|---|---|
| 1 | Login and navigation | **WORKING** | Login → dashboard; every sidebar page opens; no console errors. `screenshots/01_login.png`, `02_dashboard.png` | — |
| 2 | Legal document upload | **WORKING** | Five stages, then "Judgment added successfully". `04_upload_done.png`. The test upload was then deleted by its owner. | Entity extraction calls the LLM, so it is slow under the rate limit. Uploading a judgment that is already indexed duplicates passages. |
| 3 | Legal question answering | **WORKING WITH LIMITATIONS** | Arrest safeguards: 3 of 3 runs correct. Speedy trial: 2 of 2. Arnesh: 3 of 3. `05_chat_answer_with_verification.png` | See the defects below. |
| 4 | Evidence retrieval and citations | **WORKING** | Citations [1]–[5] with page and passage; *View Source* opens the PDF page. `06_citation_card.png`, `07_citation_source_page.png` | — |
| 5 | Hybrid retrieval and reranking | **WORKING WITH LIMITATIONS** | Chat retrieval is dense LegalBERT plus BM25, fused with RRF and reranked by a cross-encoder; the relevance scores are shown on the sources. | The stages are not visible separately in the UI. The **Search page** uses dense retrieval and reranking only (no BM25); its "search type" setting is ignored. |
| 6 | Case summaries | **WORKING** | Structured summary of Rudul Sah. `10_case_summary.png` | Uses the LLM. It is now cached after the first complete result (fix 2). |
| 7 | Case comparisons | **WORKING** | Rudul Sah vs Hussainara: full table plus the relation section. `14_compare.png` | About 30 s; uses the LLM. |
| 8 | Timeline generation | **WORKING WITH LIMITATIONS** | Dated, ordered events; the cross-format duplicates were fixed (fix 1). | Under the rate limit, one section can fail, and the app flags "Partial timeline" (`11_timeline_partial_banner.png`). One near-duplicate remains (two "release" events on 16 Oct 1982). |
| 9 | Temporal question answering | **WORKING WITH LIMITATIONS** | In chat: "When was that case decided?" → 18 Dec 1996 (WHEN, answered). On the graph: acquittal → release = 5,248 days, with no LLM. `09_chat_temporal_answer.png`, `13_graph_temporal_answer.png` | Event extraction generalises poorly: F1 0.31 on the single held-out judgment. |
| 10 | Temporal knowledge graph | **WORKING** | Rudul Sah: 19 events, 15 dated (13 to the day); lanes, and an events table with source sentences. `12_events_graph.png` | Built by rules; it misses events phrased unusually. |
| 11 | Claim-level verification | **WORKING WITH LIMITATIONS** | Counts shown (supported, partly supported, unsupported); unsupported claims removed; the original draft can be viewed. | Recall for unsupported claims is 0.77 on 39 test claims. Once, a wrong "no compensation was ordered" claim was marked "partly supported" and not removed. |
| 12 | Search and filters | **WORKING** (after fix 3) | 10 results in about 1 s. The court filter works. The date filters now work (`20_search_date_filter_from_2000.png`). | The date filter applies to the top 50 candidates, so a narrow range can return fewer than Top N. |
| 13 | Analytics dashboard | **WORKING** | 6 judgments, 1 court, 1979–2014, provision-overlap graph. `16_analytics.png`; the benchmarks page also loads (`17_benchmarks.png`). | Benchmarks shows earlier stored runs, not live results. Since the Phase 1 privacy fix, Benchmarks is admin-only and Analytics covers only the judgments the user can read. |
| 14 | Follow-up contextualisation | **WORKING WITH LIMITATIONS** | D.K. Basu "When was that case decided?": 3 of 3. Rudul Sah: 2 of 3. `08_followup_when_decided.png` | "Which judgment laid down these requirements, and in which year?" was refused 2 of 3 times (`19_limitation_which_judgment_refused.png`). |

None of the 14 features is BROKEN. None is NOT VERIFIED.

## 2. Answer-quality defects (documented, not fixed)

| Defect | Observed | Why not fixed now |
|---|---|---|
| Case attribution: "which judgment…" questions are often refused | 1 of 3 answered | The verifier strips the case-name claim. Changing it is a verification-algorithm change, which needs your approval (plan B2). |
| Phrasing sensitivity in the whole corpus: "What compensation did the Supreme Court order for Rudul Sah?" | 0 of 3. Twice refused; once wrongly answered "did not contain any directive to pay" | Retrieval gap. Tuning it against observed failures would bias the evaluation. The scoped wording "What did the court order the State to pay him?" works 3 of 3, and the demo uses that. |
| "Research starters" on the empty chat page are about judgments not in this corpus | The system correctly refuses, which looks like a failure | Cosmetic. The demo script says not to click them. |
| LLM provider quota (8,000 tokens a minute; 200,000 a day) | The daily quota was used up by testing at about 10:12 IST | Infrastructure or plan choice; no paid infrastructure is to be created. The demo script limits rehearsals. |

## 3. Fixes made (smallest set; details in `CHANGELOG.md`)

1. Timeline: the same event appeared twice in different date formats
   (`timeline_service.py`).
2. Timelines and summaries were regenerated on every click, which used
   quota and caused partial timelines. Complete results are now cached
   (`timeline.py`, `summary.py`).
3. Search page: the date filters were ignored (`search_service.py`).

**Tests:** 917 unit tests passed, 18 skipped, 0 failed. All three fixes were
verified in the browser.

## 4. Demo checklist

- [ ] Stack started from the demo database and index. `/health` shows
      `healthy`.
- [ ] The Library shows 6 judgments and 1,486 passages.
- [ ] Rudul Sah's Timeline and Summary are pre-warmed. **Do not restart the
      backend afterwards.**
- [ ] The upload PDF is ready: public, not one of the six, and with a clean
      file name.
- [ ] Rehearsal LLM use is limited (daily quota). If possible, use a demo API
      key that the deployed site does not share.
- [ ] The backup tab with `docs/demo-sprint/screenshots/` is open.
- [ ] You know the main-path questions (`DEMO_SCRIPT.md`) and the "do not
      ask" list.
- [ ] Do not click the Research starters.

## 5. Deferred (not demo-blocking)

**Update, 5 Dec 2026.** Several of the §2 defects were addressed after this
check:
- case attribution (Phase 2, `a8d5b3e`);
- the compensation retrieval gap (Phase 2) and order attribution (Phase 2b,
  `f73095e`);
- upload privacy (Phase 1, committed earlier) and the legacy chat history
  filter (Phase 1B, `62bec11`).

The §2 observations are the record from 4 Dec, before these changes.

The changes were checked live only once per question:
- "Which judgment … and in which year?" → D.K. Basu, 1996: passed;
- Rudul Sah's compensation: passed.

**Rehearse both once before the demo.** Phase 1 privacy makes the library
show only the user's own uploads, plus uploads from accounts listed in
`PUBLIC_UPLOADER_IDS`. The demo stack must list the demo uploaders there, or
run from the uploader's account.

Still deferred:
- F3 and F4 (`docs/research/PHASE_2B_ORDER_ATTRIBUTION.md` §9–§10).
- Full Redis setup.
- `token_version` migration.
- WebSocket redesign.
- Rate-limit expansion.
- The `git_dirty` flag in evaluation output.
- A stale integration test.
- Remaining soft duplicates in the timeline.
- A BM25 stage for the Search page.
