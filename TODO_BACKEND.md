# TODO — backend items found during the UI revamp

Items the redesigned UI would use but the backend does not (yet) provide, and backend
behaviour changes made on the `ui-revamp` branch that need follow-up.

## A. Behaviour changes made on this branch (need follow-up)

### A1. Claim extraction: markdown tables (commit `63ec3a6`) — **re-run verification metrics**

`app/services/verification/claims.py` + `verifier.py`:

- Table header rows and `|---|` rows are no longer claims; each data row is one claim
  (`block: "table_row"`), previously split into sentence claims.
- `correct_answer()` keeps tables valid (partial marker inside the last cell; unsupported row removed whole).

This changes Module 3 output for any answer that contains a markdown table: claim counts, support rate,
unsupported rate, citation correctness, and the corrected answer text.

| Evaluation code | Affected? | Why |
|---|---|---|
| `backend/scripts/run_research_eval.py ablation` → `benchmarks/research/ablation.py` (C4, C5 verified configurations) | **Yes — re-run** | Runs `verify_answer()` on generated answers through the RAG pipeline. The recorded final run (`benchmark_results/research_2026-12-01_final/ablation_eval.json`) contains **no** markdown tables, so its numbers should be reproduced unchanged — but that must be confirmed by a re-run, not assumed (LLM output varies between runs). |
| `backend/scripts/run_research_eval.py report` → `benchmarks/research/report.py` | **Yes — regenerate** after the ablation re-run | Renders the ablation/verification tables and charts from the JSON outputs. |
| `backend/scripts/run_research_eval.py verification` → `benchmarks/research/eval_verification.py` (39 gold claims) | No | Builds each gold claim with `Claim(...)` directly and calls `verify_claims()`; it never calls `extract_claims()` or `correct_answer()`. |
| `benchmarks/research/audit_labels.py` | No | Uses only `key_facts` / `fact_coverage`. |
| `benchmarks/suites/*` (answer_quality, robustness, ablation suites) | No (verification not invoked) | They do not import the verification module. |
| Previously reported numbers in `EVALUATION_REPORT.md` §5 / `RESULTS.md` (ablation C4/C5 support rate, unsupported rate, citation correctness, accuracy) | **Mark as "pre-fix" until re-run** | — |

### A2. Judge names (commit `985c632`)

`normalize_judges()` now re-parses Indian Kanoon "SURNAME, GIVEN (J)" bench lines. Because the case
response schema applies it on every read, the 2 already-stored affected cases display correctly with
no database write. **Not covered:** endpoints that read `legal_cases.judges` straight from SQL without the
schema — `CaseService.get_distinct_judges()` (filter dropdown) and `AnalyticsService.get_top_judges()` —
still see the raw stored fragments for those 2 cases. Fix: either normalise in those queries' Python
post-processing, or run a one-off, reviewed backfill of `legal_cases.judges` (not done: production DB).

The bench designation (CJ) is stripped by design (`clean_judge_name`), so the UI cannot show
"Y.V. Chandrachud (CJ)". To show it, the API would need a structured field, e.g.
`bench: [{name, designation}]`.

## B. Data the UI would use but the backend does not provide (UI works around or hides it)

| # | Need | Current workaround in the UI | Suggested backend change |
|---|---|---|---|
| B1 | **Side-effect-free read of the temporal graph.** `GET /temporal/{case}/graph` extracts and stores a graph when none is cached. | The case-page tab count and the Ctrl+K palette only read graphs already in the client cache (never fetch). Opening the Events tab is still the only trigger. | `GET …/graph?create=false` → 404 when not built, or a cheap `GET …/graph/stats`. |
| B2 | **Stable event IDs across re-extraction.** IDs are positional (`E001…`). | "View in graph" links carry `?highlight=E004,E005`; after a re-extract they may point at other events. The re-extract dialog warns about this. | Derive IDs from content (e.g. hash of chunk id + sentence offset + type), or store an `extraction_id` in the chat analysis and compare. |
| B3 | **Explicit answer kind.** Factual / temporal / unanswerable. | Inferred: temporal = `analysis.temporal` answered; unanswerable = the answer text matches the fixed refusal phrases in `verifier._INSUFFICIENT` / the evidence gate (`answerModel.ts`, `INSUFFICIENT_RE`). Wording changes in the backend would break detection. | Add `analysis.answer_kind: "factual" \| "temporal" \| "unanswerable"` to the stream's `done` event and the saved message. |
| B4 | **Clean answer text.** The verifier writes `*(only partly supported…)*` and `*Evidence check: …*` into `verified_answer`, which is saved as `message.content`. | The UI rebuilds the display answer from `original_answer` + claim spans and strips the exact phrases for older messages (`stripVerificationText`). | Keep `content` clean (or store the marker-free text separately); the record already carries per-claim status. |
| B5 | **Structured bench with designation** (A2). | Names only; "(CJ)" cannot be shown. | `bench: [{ name, designation }]`. |
| B6 | **Event-level contradictions on real cases.** UI support exists (red ring, banner, drawer note), but no stored case currently has contradictions, so it is covered by tests only. | — | None needed; listed so reviewers know it is untested on live data. |
| B7 | **Full passage in the citation event.** `citation.content` is cut at 500 characters. | The evidence panel fetches `GET /cases/{id}/passages/{n}` for the full text. | Optional: include `chunk_index` explicitly in `Citation` (now parsed from `chunk_id`). |
| B8 | **Search highlights and page numbers.** `POST /search` results carry empty `highlights` and no `page_number`. | Search cards mark the query words on the client (`lib/searchSnippet.ts`, plain word matching, so synonyms found by the semantic search are not marked) and show the passage number parsed from `chunk_id` (`{case_id}__chunk_{n}`). | Return matched spans (offsets into `content`) and the page the passage starts on; the evidence passages already know their page. |
| B9 | **Compare by topic.** The comparison answer is free prose; only the citations carry `selected_for` (facts / issue / reasoning / decision / directions …). | Evidence is aligned in topic rows from `selected_for`; the written comparison is shown as prose, not split by topic. | Return the comparison as structured sections, e.g. `topics: [{ topic, case_a, case_b, citations }]`, with the prose as a fallback. |
| B10 | **Judge names stored with a stray prefix.** *Hussainara Khatoon & Ors. v. Home Secretary*: the API returns `["P.N. Bench: Bhagwati", "P.N. Pathak", "R.S. Koshal"]` (should be "P.N. Bhagwati"). | Cleaned at display time by `judgeNames()` (`frontend/src/lib/caseMeta.ts`): removes "Bench:" labels, `(j)` / `(cj)` / `((cj)` markers and duplicates; never re-orders or completes a name. Raw fragments that merge two judges (e.g. `/search/filters` returns "Amarendra Nath (j) Misra Rangnath") cannot be repaired on the client; that list is not displayed today. | Extend the A2 parser to strip "Bench:" labels inside the stored string, then the same read-time normalisation applies; a backfill would need review (production DB). |
| B11 | **CORS for other local origins.** The backend `.env` allows only `http://localhost:5173`. | Screenshot runs on other ports go through the Vite dev/preview proxy (same-origin `/api/v1`). | None required; noted for anyone running a second frontend build locally. |
| B12 | **Citation `rank` on saved messages.** `GET /chat/conversations/{id}` drops `rank` (and `source_type`, `selected_for`) because `schemas/conversation.py` `Citation` lacks them, although the stored rows have them and the answer's `[n]` markers refer to `rank`. | The UI numbers saved citations by stored position (`withCitationRanks`, `frontend/src/lib/citations.ts`), which matches how the pipeline assigns ranks today. The "uploaded copy" badge (from `source_type`) shows only on the live streamed answer. | Add `rank`, `source_type`, `selected_for` to `conversation.Citation`. |
| B13 | **Claim verification for comparisons.** `POST /compare` returns prose and citations but no verification record (chat answers carry one). An earlier comparison misstated the compensation awarded in *Rudul Sah*, and nothing flagged it. | The written comparison carries a visible **"Not verified"** label and a line asking the reader to check each point against the cited passages (`ComparePage.tsx`). | Run the existing `verify_answer()` over the comparison and return its record, the same shape as chat's `verification`; the UI's claim markers can then be reused. |
| B14 | **Event dates and counts in the cases list.** `GET /cases` has no event data. | The library card's event timeline strip and the dashboard's per-judgment event counts are left out; the dashboard spotlight loads one case's graph (`temporalApi.graph`). | Add `event_count` and `event_dates: string[]` (dated events only) to `LegalCaseSummary`, read from the cached graph without triggering extraction (see B1). |
| B15 | **Search filters by judgment and by year.** `POST /search` filters take `date_from` / `date_to` but no `case_id`; the frontend type also lists `year_from` / `year_to`, which the backend schema ignores. | The year range is sent as `date_from = YYYY-01-01`, `date_to = YYYY-12-31`. "Judgment" narrows the results already returned (client-side, labelled "Narrows the results below") rather than searching within one judgment. | Add `case_ids: list[str]` to `SearchFilters` and apply it in the vector query; drop or implement `year_from` / `year_to`. |
| B16 | **Each search costs an LLM call.** The query rewrite (`query_rewriter.rewrite_query`) runs on every `POST /search`; its cache needs Redis, so local and Redis-less deployments call the LLM every time. | None. | Optional: an in-process LRU fallback when Redis is absent, or skip the rewrite for plain keyword-like queries. |
| B17 | **Admin stats: "today" figures and fixed zeros.** `AnalyticsService.get_admin_stats()` returns `total_searches_today` = the all-time count of `search_logs` (no date filter), and `active_users_today`, `cache_hit_rate`, `storage_used_mb` as constant `0`. `avg_latency_ms` is the all-time average. | Admin shows "Searches — All time (no daily count yet)", "Avg search latency — Across all logged searches", and leaves out the three zero fields. | Filter by `created_at >= today` for the daily figures (and rename or add `total_searches` for all-time); compute or drop the zero fields. |
| B18 | **Re-index progress.** `POST /admin/reindex` embeds only not-yet-indexed judgments (`get_unembedded`) and records progress in the cache under `reindex:{task_id}`, but no endpoint reads it. | The confirmation dialog says what it does and that progress isn't shown; admins refresh the figures. | `GET /admin/reindex/{task_id}` returning the cached `{status, progress, failed}`. |
