# Demo sprint: record of modifications

All changes are uncommitted. Testing used only the isolated local stack: a
local PostgreSQL copy, a copy of the Chroma index, and local upload and
temporal folders. There were no production actions, migrations, credential
changes, Redis configuration changes or Git operations.

## 2026-12-04

### 1. Timeline showed the same event twice in different date formats

- **Seen in the browser:** the Rudul Sah timeline listed "Letter No. 1838"
  under both `10.5.74` and `May 10, 1974`, and "Civil Surgeon report" under
  both `18.2.77` and `February 18, 1977`. The judgment is split into
  overlapping sections for extraction, and two sections wrote the same date
  differently.
- **Cause:** `_is_duplicate` compared the raw date strings and the titles only.
  Different strings for the same date never matched, and the two copies often
  had different titles.
- **Change:** `backend/app/services/ai/timeline_service.py`. Two events count
  as being on the same date when the strings are equal or when they parse to
  the same day range, using the existing `_date_interval`. For two events on
  the same single day, the words of the title and description are also
  compared (overlap of at least 0.6, ignoring month names and common function
  words). A month or a year is not narrow enough for that second test.
- **Tests:** `backend/tests/unit/test_timeline_sorting.py`, 12 new tests built
  from the exact pairs observed, plus same-day events that are different and
  must be kept. 39 of 39 pass.
- **Browser:** after the change, the three observed duplicate pairs no longer
  appear. One soft pair remains ("Release from jail" and "Release in
  compliance with letter", both 16 Oct 1982). Its wording differs too much to
  merge safely.
- **Risk:** low. Display only; the temporal research module (event graph) is
  not touched.
- **Reversible:** yes.

### 2. Timelines and summaries were regenerated on every request

- **Seen in the browser:** under the LLM provider's rate limit, one of three
  timeline sections failed and the timeline was shown as partial. The app
  flagged this correctly. Every opening of the Timeline tab makes 3 or more
  LLM calls, and every Summary makes 1.
- **Change:** `backend/app/api/v1/endpoints/timeline.py` and
  `backend/app/api/v1/endpoints/summary.py`.
  - A complete result is cached for 7 days in the existing cache: Redis when
    configured, otherwise in-process memory.
  - The cache key is the case id plus a SHA-256 of the judgment text (and, for
    summaries, the summary type and length).
  - A partial timeline and an empty summary are never cached, so "Try again"
    still retries.
- **Tests:** `backend/tests/unit/test_timeline_summary_cache.py`, 5 tests. All
  pass.
- **Risk:** low.
  - A regenerated timeline is no longer different on each click. That was not
    a feature.
  - Visibility is unchanged: the same users who could request the timeline
    can still request it.
- **Reversible:** yes. Remove the cache lookup.
- **Follow-up fix (same day):** the first version built the cache key from
  the case record's own id. A unit test with a fake case that has no id
  failed (`test_rate_limited_summary_reaches_the_browser_as_429_with_cors`).
  The key now uses the id in the request (`payload.case_id` for summaries,
  the path `case_id` for timelines). The full unit suite then passed.

### 3. Search page "Date From" / "Date To" filters were ignored

- **Seen in the browser:** with Date From 2000-01-01, the 1983 Rudul Sah
  judgment was still returned.
- **Cause:** the filters were sent by the UI but never applied. Chroma
  compares only numbers, and the passages store the judgment date as an ISO
  string, so no date condition was ever built.
- **Change:** `backend/app/services/ai/search_service.py`. A new function,
  `_within_dates`, keeps only the retrieved candidates whose judgment date lies
  inside the inclusive range, before reranking. With a date filter set, a
  passage with no readable date is left out. Without a date filter, nothing
  changes.
- **Tests:** `backend/tests/unit/test_search_date_filter.py`, 7 tests (no
  filter; ranges; inclusive bounds; unreadable dates). All pass.
- **Browser (after a backend restart):** query "compensation for illegal
  detention":
  - no filter: Rudul Sah, D.K. Basu, Hussainara;
  - Date From 2000-01-01: Prakash Singh (2006) and Arnesh Kumar (2014) only;
  - Date To 1990-12-31: Rudul Sah (1983) and Hussainara (1979) only.

  Screenshot: `screenshots/20_search_date_filter_from_2000.png`.
- **Known limitation:** the filter is applied to the candidates retrieved, at
  most 50, not to the whole index. A narrow range can return fewer results
  than "Top N".
- **Risk:** low. Search page only; chat retrieval is not touched.
- **Reversible:** yes. Remove the one call in `search()`.

### 4. Documentation

- **`README.md`** corrected where it no longer matched the code:
  - search is dense retrieval plus reranking, not hybrid;
  - the database is Neon PostgreSQL;
  - the RAG steps now include the history rewrite, temporal analysis and
    claim verification;
  - the Final Verification, prerequisites, environment variables, Redis
    fallback and known limitations sections are updated;
  - it links to this folder.
- **New in `docs/demo-sprint/`:**
  - `DEMO_READINESS.md`, `DEMO_SCRIPT.md`;
  - `IEEE_SUBMISSION.md`, `ENDORSER_BRIEFING.md`;
  - `RESEARCH_EVIDENCE.md`, `REVIEW_WORKFLOW.md`;
  - `DIAGRAMS.md` with `diagrams/*.png`;
  - `screenshots/*.png`;
  - `PROJECT_REPORT.md`, `SLIDES.md`, `VIVA_QA.md`, `VIDEO_SCRIPT.md`.
- No code, data or label files were changed by this documentation work.

### Test environment events (no code change)

- **Test upload, created and deleted.** A 9 KB excerpt of Rudul Sah was
  uploaded to the isolated stack to test the upload flow. It duplicated
  passages already in the index, so it was deleted through the API as its
  owner (HTTP 204). The isolated corpus is back to 6 judgments and 1,486
  passages.
- **LLM daily quota used up.** Repeated browser and reliability tests used up
  the LLM provider's daily token quota (200,000 tokens) at about 10:12 IST.
  After that, every LLM feature showed the app's "model is busy" message. The
  app handled this correctly, but if the deployed site uses the same API key,
  it was affected too for the rest of that day.
