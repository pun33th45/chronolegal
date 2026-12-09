# Phase 1 security audit: user-level data isolation

**Date:** 2026-12-04.
**Scope:** backend `app/` on branch `feature/temporal-evidence` (commit
`3df5b01` plus uncommitted changes).
**Method:** code review of every route under `/api/v1` and `/ws`, the
upload path, the retrieval services, and the cache keys. No production
system was accessed.

**Requirement:** a judgment a user uploads, and everything derived from it,
is visible only to that user. Derived data includes passages, vectors, the
original file, summaries, timelines, the event graph, entities, answers,
citations and analytics.

---

## 1. How identity and ownership work today

| Aspect | Current behaviour |
|---|---|
| Identity | JWT bearer access token. `get_current_user` (auth.py) resolves the `User`, and `get_current_admin` requires `is_admin`. Every data route requires a signed-in user. |
| Ownership record | Not stored in a column. The upload worker names each judgment `upload_{user_id}_{task_id[:8]}` (`document_processor.py`), using the authenticated user's id, so the client cannot choose it. `provenance.uploader_id(case_id)` parses it back. Judgments that did not come through the upload path (seeded or imported) have other ids. These are the shared **corpus**. |
| Where ownership is enforced | **Only in `DELETE /cases/{id}`** (`cases._can_delete`): the owner or an admin. `GET /cases?mine=true` uses it as an optional filter. |
| Read policy | Stated as deliberate in code comments: "the knowledge base is shared for reading", and "judgments are readable by every signed-in user" (`cases.py`, `chat.py`, `temporal.py`). Every read route checks only that the judgment **exists**. |
| Vector store | One Chroma collection for all users. Each passage's metadata holds `case_id`, `case_name`, `court`, `date`, `chunk_index` and so on, but **no owner field**. Only `court` and `case_id` filters exist. |
| BM25 | One in-memory index over the whole collection (`lexical_index.py`). Its filter accepts only `{"field": {"$eq": v}}`. |
| Conversations | Owner-checked correctly: `ConversationService.get/update/delete` all filter on `user_id`. |
| Upload status | Owner-checked correctly: `get_task_status(task_id, user_id)`. |

**Conclusion:** the ownership model already exists and is trustworthy,
because the server derives it from the authenticated user at upload. So
isolation can be enforced **without a database migration**. What is
missing is enforcement on reads.

---

## 2. Findings

Severity scale:

| Severity | Meaning |
|---|---|
| **Critical** | Another user's private document text or file is readable directly. |
| **High** | Private content is reachable indirectly: through generated answers, derived data or caches. |
| **Medium** | Private metadata leaks (names, counts, existence). |
| **Low** | Aggregate or operational information only. |

Each reproduction scenario uses two ordinary accounts, A and B. B uploads
`private.pdf`, which becomes `upload_<B>_1a2b3c4d`. A is signed in and does
not own that judgment.

### P-01: Direct reads of another user's judgment (Critical)

**Affected (9 routes):** all in `cases.py`.
- `GET /cases/{id}`: full text.
- `GET /cases/{id}/chunks`, `/chunks/count`.
- `GET /cases/{id}/summary`.
- `GET /cases/{id}/chunks/{i}/vector`.
- `POST /cases/{id}/retrieve`.
- `GET /cases/{id}/passages/{i}`.
- `GET /cases/{id}/file`: the **original uploaded file**.
- `GET /cases/{id}/similar`.

**Root cause:** existence is the only check (`get_by_case_id` /
`get_db_id`).

**Reproduction:** A calls `GET /api/v1/cases/upload_<B>_1a2b3c4d`, gets 200
and B's full text, then calls `/file` and gets B's original PDF.

**Fix:** a central `can_read(case_id, user)` check before any lookup result
is used. An unreadable judgment gets **404, the same as a missing one**, so
the response does not reveal that it exists.

**Tests:** A gets 404 on every route above for B's judgment. B gets 200 on
the same routes. Corpus judgments stay readable by both.

### P-02: Library listing shows every user's uploads (Critical)

**Affected:** `GET /cases/` and `GET /cases/count` (`case_service.list_cases/count_cases`).

**Root cause:** there is no visibility predicate. `mine` is optional and
narrows only.

**Reproduction:** A opens the Library and sees B's judgment by name, court
and date, then opens it (P-01).

**Fix:** always apply `visible_to(user)`, meaning "corpus, or uploaded by
this user", in SQL.

**Tests:** A's list and count exclude B's upload. B's include it.

### P-03: Chat and RAG retrieve from every user's uploads (Critical)

**Affected:**
- `POST /chat/`;
- `POST /chat/stream`;
- WebSocket `/ws/chat`;
- `RAGPipeline._retrieve_candidates`, both dense (Chroma) and BM25.

**Root cause:** the global question path has no filter. Chroma and the BM25
index cover every user's passages.

**Reproduction:** A asks a question that matches B's document. The answer
quotes B's text, and the citation carries B's `case_id`, `case_name`, page
and `content[:500]`. *View Source* then opens it through P-01.

**Fix:** a retrieval **scope**: the set of `case_id`s the user can read,
computed from Postgres. It is applied as Chroma `where case_id $in [...]`
and as the same filter in BM25. Candidates are also post-filtered as defence
in depth. Citations come only from retrieved passages, so they inherit the
scope.

**Tests:** with fakes, B's passages never reach A's answer, citations or
`related_cases`, whether through dense retrieval, BM25 or temporal
evidence.

### P-04: Case-scoped chat on another user's judgment (Critical)

**Affected:** `filters.case_id` on `/chat`, `/chat/stream` and `/ws/chat`
(`chat._resolve_case_name`).

**Root cause:** the scoped case id is checked for existence only. Scoped
retrieval then reads up to 200 of that judgment's passages.

**Reproduction:** A sends `{"message": "Summarise this judgment", "filters":
{"case_id": "upload_<B>_1a2b3c4d"}}` and gets a full answer from B's
document.

**Fix:** `_resolve_case_name` returns 404 unless `can_read`.

**Tests:** A gets 404 and no retrieval runs. B is answered.

### P-05: RAG answer cache shared across users (High)

**Affected:** `RAGPipeline._cache_key` (`rag:{md5(query, top_k, filters,
features, history)}`).

**Root cause:** the key has no user or visibility component. Even after
P-03 is fixed, a cached answer built from B's documents would be served to
A for the same question.

**Reproduction:** B asks Q and the answer is cached. A asks Q within the TTL
and gets B's answer and citations.

**Fix:** add the scope's fingerprint to the key: a hash of the sorted
readable `case_id`s. Users who can read the same set still share entries.
The key changes whenever the user's set changes (on upload or delete).

**Tests:** after B's answer to Q is cached, A asking Q gets a cache miss and
never B's citations.

### P-06: Search, suggestions and similar cases are global (High)

**Affected:**
- `POST /search/`;
- `GET /search/suggestions`, whose cache key `suggest:{prefix}` is global;
- `GET /cases/{id}/similar`.

**Root cause:** they all call Chroma with no visibility filter.

**Reproduction:** A searches for words from B's document and gets B's
passage, with B's case name and text. Typing a prefix suggests B's case
name.

**Fix:** apply the same scope `where`. The suggestion cache key includes
the scope fingerprint. Similar-case results are post-filtered to readable
ids.

**Tests:** A's search, suggestions and similar results never contain B's
judgment.

### P-07: Derived data of another user's judgment (High)

**Affected:**
- `POST /summary/`;
- `GET /timeline/{id}`;
- `POST /ner/` with `case_id`;
- `GET /temporal/{id}/graph`, `/events`, and `POST /extract` and `/query`;
- `POST /compare/`, either side.

**Root cause:** existence-only checks. The summary and timeline caches are
keyed by case id and text hash only. They are safe once the route is gated,
because a cached value then reaches only users who can read the judgment.

**Reproduction:** A calls `POST /summary/ {"case_id": "upload_<B>_…"}` and
gets an LLM summary of B's document. A compares B's judgment with any
corpus judgment.

**Fix:** a `can_read` check (404) before any cache lookup or generation.

**Tests:** A gets 404 on each route for B's judgment, even after B has
warmed the summary and timeline caches.

### P-08: Analytics, statistics and filter options include private uploads (Medium)

**Affected:**
- `GET /analytics/dashboard` and `/insights`. `case_refs` includes **case
  names**, which are shown in the provision graph.
- `/analytics/top-acts`, `/top-courts`, `/case-trends`, `/decision-types`.
- `GET /cases/stats`.
- `GET /search/filters`.

**Root cause:** the SQL covers all of `legal_cases`. The insights corpus
block and the filter options are cached **globally**.

**Reproduction:** A's Analytics page lists B's judgment in the provision
graph, and B's acts and courts in the counts.

**Fix:** the same `visible_to(user)` predicate in every query. Caches are
keyed by the scope fingerprint.

**Tests:** A's analytics and filter options are built only from A-visible
cases.

### P-09: Upload de-duplication works across users (Medium)

**Affected:** `POST /documents/upload`:
- `DocumentProcessor.find_case_with_text` compares md5 against **all**
  judgments;
- `in_flight_task_for` compares the SHA-256 of the file against **all**
  users' in-flight uploads.

**Root cause:** both checks are global.

**Reproduction:** A uploads the same file as B. The upload fails with "This
judgment is already in the knowledge base as «B's case name»". This reveals
that the private document exists, gives its name, and stops A from adding
their own copy. The in-flight check returns 409 while B's upload of the
same file is running, which is an oracle for what B is uploading.

**Fix:** compare only against judgments A can read, and only A's own
in-flight uploads.

**Tests:** A can upload a file B has already uploaded, and receives their
own `upload_<A>_…` id. A still gets the duplicate message for their own
earlier copy and for corpus copies.

### P-10: Benchmarks see the whole index (Medium)

**Affected:**
- `GET /benchmarks/corpus`, which lists every judgment's case name;
- benchmark and benchmark-suite runs, which retrieve over the whole
  collection;
- `GET /benchmarks/runs/{id}`, `/questions` and `/files/{name}`, and the
  suite equivalents, which return the passages retrieved.

**Root cause:** benchmarks are research tooling over the global index. The
read endpoints are open to any signed-in user. Starting a run is
admin-only only when `APP_ENV=production` (or when
`BENCHMARK_RUNS_ADMIN_ONLY` is set).

**Fix (proposed):** make benchmark **read and run** endpoints admin-only.
Benchmarks are an operator tool, and their output can contain any user's
passages.

**Tests:** a non-admin gets 403 on the benchmark endpoints; an admin gets
200.

### P-11: Index-wide counts and other users' search activity (Low)

**Affected:**
- `GET /cases/index-info`: vector count and dimensions for the whole index.
- `/analytics/insights` research block: total searches, latency and
  searches per day across **all** users. A user's own top queries are
  correctly scoped.

**Fix:** make `index-info` admin-only, and scope the research block to the
user's own searches; administrators still see all searches. The Analytics
page's labels are unchanged, which is a small wording follow-up.

**Tests:** a non-admin gets 403 on `index-info`, and the research totals
count only their own searches.

### P-12: Stored chat history may already contain other users' passages (Low, data)

**Affected:** the `messages.citations` rows written before this fix.

**Root cause:** answers saved under P-03 keep their citation excerpts
(`content[:500]`).

**Fix:** none in code. This is recorded as a residual risk. Clearing those
rows would be a data change, and deleting user data is out of scope without
your approval. A read-only report query is listed in §5.

### P-13: Admin access (Info; decision needed)

- **Current state:** the admin routes (`/admin/*`) are correctly gated by
  `get_current_admin`. Admins can delete any judgment. Admins *read*
  exactly what everyone else can read, which today is everything.
- **Question:** once reads are private, should admins keep a read bypass?
- **Proposal:** least privilege. Admins keep **delete** (moderation) but do
  not get a read bypass to other users' private content. Admin aggregate
  statistics stay as they are.

### P-14: Existence oracle through status codes (Low)

**Affected:** `DELETE /cases/{id}` returns 403 for "exists, but not yours"
and 404 for "does not exist".

**Fix:** an unreadable judgment gets 404 on every route, delete included.
403 remains only for "you can read this, but may not delete it" (a corpus
judgment deleted by a non-admin).

**Tests:** A gets the same status and body for B's judgment as for a random
id, on every route.

### Out of scope but noted

- The WebSocket token is passed in the query string, so it may appear in
  proxy access logs.
- Refresh-token `token_version` migration (deferred earlier).
- Upload privacy of the files on disk: they are stored under a
  server-chosen path and are reachable only through `/cases/{id}/file`,
  which P-01 gates.

### Route coverage

43 routes were reviewed. Owner-safe already:
- auth (10);
- conversations (4);
- upload status;
- feedback (write-only);
- `/verify` (it uses only the passages the client sends);
- admin (4).

Affected: P-01 to P-11 above (36 route or service paths).

---

## 3. Implementation plan

**Design:** one policy module, `app/services/legal/access.py`, used
everywhere. No migration.

| Piece | Purpose |
|---|---|
| `can_read(case_id, user)` | A corpus judgment returns True. An upload returns True only if `uploader_id(case_id) == user.id`. |
| `visible_to(user)` | The SQLAlchemy predicate for the same rule. The same regex `^upload_[0-9a-fA-F-]{36}_` is used in Python and in Postgres (`~`). |
| `async readable_case(db, case_id, user, summary=False)` | Looks up the judgment and raises 404 unless it exists **and** is readable. Every per-judgment route uses this. |
| `async retrieval_scope(db, user)` | Returns a `Scope` holding the readable `case_id`s, `chroma_where()`, `allows(meta)` and `fingerprint`. Cached in-process for a short time and cleared on upload or delete (existing `filter_cache` hook). |

Changes, in separate reviewable steps:

| Step | Change | Files |
|---|---|---|
| 1 | Policy module plus unit tests | `services/legal/access.py`, `tests/unit/test_access_policy.py` |
| 2 | Judgment routes (P-01, P-02, P-14) | `endpoints/cases.py`, `services/legal/case_service.py` |
| 3 | User-scoped retrieval (P-03 to P-06): scope through `RAGPipeline.run/stream/compare`, the Chroma `$in` filter, the BM25 evaluator for `$in`/`$and`, defence-in-depth post-filter, scope in the answer cache key; search, suggestions and similar cases | `rag_pipeline.py`, `lexical_index.py`, `search_service.py`, `endpoints/chat.py`, `endpoints/search.py`, `api/websocket.py` |
| 4 | Derived data (P-07) | `summary.py`, `timeline.py`, `temporal.py`, `ner.py`, `compare.py` |
| 5 | Analytics and filters (P-08, P-11) | `analytics_service.py`, `endpoints/analytics.py`, `endpoints/search.py`, `cases.py` |
| 6 | Upload de-duplication (P-09) | `document_processor.py`, `endpoints/documents.py` |
| 7 | Admin-only benchmarks and index info (P-10, P-11) | `benchmarks.py`, `benchmark_suites.py`, `cases.py` |
| 8 | Two-user security test suite (the five required properties) | `tests/unit/test_privacy_isolation.py` |

**Behaviour preserved:**
- Owners see and use their own uploads exactly as before.
- Corpus judgments are visible to everyone.
- Scoped chat, compare, summaries, timelines and the graph are unchanged
  for readable judgments.

**Scaling note:**
- **Current approach.** The `$in` scope list grows with the number of
  judgments a user can read. That is fine for hundreds of judgments.
- **Larger corpora.** For many thousands, add `owner_id` and `visibility`
  to the Chroma metadata at upload, and backfill existing vectors. That is a
  data operation on the index and needs approval, so it is deferred.

---

## 4. Decisions needed (they affect the demo)

1. **Shared demo corpus.** All six demo judgments are *uploads* by two user
   accounts. Under the new rule, only those two accounts can see them. The
   options:
   - (a) Demo with the uploading account.
   - (b) A setting that lists uploader accounts whose uploads are
     **published** to everyone, for curated public judgments. The setting
     defaults to empty and is set by you in the environment.
   - (c) A `visibility` column. This needs a migration and is deferred.
2. **Admin read bypass.** The proposal is none; admins keep delete only.
3. **Benchmarks admin-only.** Proposed.

## 5. Residual-risk check (read-only, for you to run on a copy)

```sql
-- assistant messages whose citations name an upload that the conversation
-- owner did not upload (exposure before the fix)
SELECT m.id, c.user_id, cit->>'case_id' AS cited
FROM messages m
JOIN conversations c ON c.id = m.conversation_id,
     jsonb_array_elements(m.citations) cit
WHERE cit->>'case_id' ~ '^upload_[0-9a-fA-F-]{36}_'
  AND substring(cit->>'case_id' from 8 for 36) <> c.user_id::text;
```

> **Correction (Phase 1B):** this query fails with "cannot extract elements
> from a scalar" when `citations` holds JSON `null`, as every user message does.
> Use the corrected, count-only query in `LEGACY_CHAT_HISTORY_AUDIT.md` §3.2.

---

## 6. Decisions taken (2026-12-04)

1. **Shared judgments:** a publisher setting, `PUBLIC_UPLOADER_IDS`. It is a
   comma-separated list of user ids whose uploads every signed-in user can
   read. It is empty by default, so nothing is shared unless configured. This
   change did not set it in any `.env` file.
2. **Admins:** no read bypass. They keep delete, for moderation.
3. **Benchmarks:** admin-only. This covers reading and running them, and
   `/cases/index-info`.

## 7. Implementation record

No database migration. No schema or data change. No change to the
Chroma index.

| Step | Findings | Change | Files |
|---|---|---|---|
| 1 | All | One policy module: `can_read`, `visible_to` (SQLAlchemy), `VISIBLE_SQL` (raw SQL), `readable_case` / `readable_db_id` (404 helpers), and `Scope` (readable case ids with a Chroma `$in` filter, a post-filter and a cache fingerprint) | `app/services/legal/access.py` (new), `app/core/config.py` (`PUBLIC_UPLOADER_IDS`) |
| 2 | P-01, P-02, P-14 | Every per-judgment route uses `readable_case` or `readable_db_id`. List, count and stats always apply `visible_to`. Delete checks readability (or admin) **before** the lookup, so an unreadable judgment gets 404 and a readable-but-not-deletable one gets 403. | `endpoints/cases.py`, `services/legal/case_service.py` |
| 3 | P-03 to P-06 | `RAGPipeline(scope=...)`, which every API route passes. Retrieval uses Chroma `where` combined with `case_id $in` scope, the same filter in BM25 (`lexical_index.matches`: `$and`, `$eq`, `$in`; unknown operators match nothing), and a post-filter. The answer-cache key includes the scope fingerprint. Search, suggestions (cache key per scope) and similar cases are scoped. Case-scoped chat returns 404 unless readable. The WebSocket builds the scope per message. | `services/ai/rag_pipeline.py`, `lexical_index.py`, `search_service.py`, `endpoints/chat.py`, `endpoints/search.py`, `api/websocket.py` |
| 4 | P-07 | `readable_case` runs before any cache lookup or generation in summary, timeline, entities, the four temporal routes and compare (both sides; the pipeline is scoped). | `endpoints/summary.py`, `timeline.py`, `ner.py`, `temporal.py`, `compare.py` |
| 5 | P-08, P-11 | Analytics SQL goes through `scoped_sql`: `visible_cases` and `visible_searches` CTEs (`NOT MATERIALIZED`, so `full_text` is not copied). Non-admins see only their own search activity. The corpus cache and the filter-options cache are keyed by scope. | `services/legal/analytics_service.py`, `filter_cache.py`, `endpoints/analytics.py` |
| 6 | P-09 | Text de-duplication considers only readable judgments. The in-flight check considers only the same user's uploads. | `services/ai/document_processor.py`, `endpoints/documents.py` |
| 7 | P-10, P-11 | Benchmark and benchmark-suite endpoints and `/cases/index-info` require an admin. The sidebar shows Benchmarks only to admins. | `endpoints/benchmarks.py`, `benchmark_suites.py`, `cases.py`, `frontend/src/components/layout/Sidebar.tsx` |

The policy tests planned as `test_access_policy.py` are in
`test_privacy_isolation.py`.

## 8. Tests

### Unit tests

New: `tests/unit/test_privacy_isolation.py`, with 37 tests. They use a real
in-memory Chroma collection and the real BM25 index.

| Required property | Tests |
|---|---|
| A cannot access B's uploaded judgments | 21 routes, each parametrised. B's id returns the **same status and body** as a missing id, and B's judgment is never looked up. Administrators also get 404 on reads. |
| A cannot retrieve B's documents through chat or search | Dense plus BM25 retrieval, with and without filters. A control test proves the setup would leak without a scope. Search, suggestions and similar cases are covered, as is a user with nothing readable. Every `/chat/stream` request builds its pipeline with the caller's scope. |
| A cannot access B's summaries, timelines or citations | Summary and timeline return 404 after B has warmed the caches. Citations come only from scoped retrieval, and View Source (passages and file) returns 404. |
| Cached answers cannot leak across users | B's cached answer and citations are not served to A for the same question, and B still gets the cache hit. Fingerprints are shared only by identical readable sets. |
| Unauthorised ids are rejected consistently | The same 404 and body as a missing judgment on every route. A corpus judgment gets 403 on delete (readable, not deletable). Published uploads are readable but not deletable. |

Other unit additions:
- the in-flight upload check does not reveal other users' uploads
  (`test_upload_safety.py`);
- all 11 benchmark paths are admin-only (`test_benchmark_api.py`);
- `index-info` is admin-only (`test_index_inspector.py`).

### PostgreSQL tests

New: `tests/integration/test_privacy_sql.py`, with 6 tests. They run on the
isolated local test database only.

They cover:
- readable case ids, including published uploaders and the absence of an
  admin bypass;
- library list, count and stats;
- filter options;
- the analytics dashboard and the top-acts, top-courts, trends and
  decision-type endpoints;
- insights, which never name B's judgment;
- upload de-duplication.

### Updated existing tests

These encoded the old shared-read behaviour or old signatures:
- `test_case_delete.py`: another user's upload now returns 404, not 403;
- new parameters in `test_analytics_insights.py`, `test_round_trips.py`
  and `integration/test_array_queries.py`;
- the fakes in `test_case_stats.py`, `test_filter_cache.py`,
  `test_chat_case_scope.py`, `test_chat_stream_citations.py`,
  `test_research_pipeline.py` and `test_timeline_summary_cache.py`.

`tests/unit/conftest.py` stands in for the readable-id lookup, because
unit tests have no database. The PostgreSQL tests use the real one.

### Results (2026-12-04)

| Suite | Result |
|---|---|
| Backend unit | **966 passed**, 18 skipped, 0 failed |
| Backend integration (local `chronolegal_test`) | **22 passed**, 1 skipped. The migration tests need `DATABASE_SSL=""` in the test process for the local server; this is an environment setting, not related to this change. |
| Frontend | type-check clean, lint clean, **233/233** tests |
| Live check (isolated stack, real Postgres and Chroma, an account that uploaded none of the judgments) | **Nothing published:** library 0; every per-judgment route returns 404, identical to a missing id; search returns 0 results; suggestions, filters and analytics are empty; benchmarks and index-info return 403. **With the two demo uploaders published:** 6 judgments, search, case pages, graph and analytics all work in the browser, and the sidebar has no Benchmarks link for the non-admin account. |

## 9. Remaining risks

| Risk | Severity | Note |
|---|---|---|
| **Existing chat history** may hold citation excerpts from other users' uploads, saved before this fix (P-12) | Low (data) | The read-only query in §5 finds them. Clearing them is a data change that needs approval. |
| **Demo and production behaviour change** | Operational | Until `PUBLIC_UPLOADER_IDS` is set in the deployment, every account except the two uploaders sees an empty library. The demo needs either that setting or the uploader's account. |
| Scope size | Low (performance) | The readable-id list is passed to Chroma as `$in`. That is fine for hundreds of judgments. For many thousands, add owner and visibility metadata to the vectors; that is a backfill of the index and needs approval. |
| Cross-process freshness | Low | The per-user scope cache (30 s) and the filter and analytics caches are invalidated only within the process. With several workers, a user's **own** new upload can take up to 30 s to appear in their retrieval in another worker. This never widens access: ownership cannot change, and deleted judgments have no vectors. Changing `PUBLIC_UPLOADER_IDS` needs a restart. |
| WebSocket `/ws/chat` | Low | Scoped in code but not covered by an automated test. The frontend uses the HTTP stream. The token is in the query string (proxies may log it), and the route does not check that the user is active. |
| Offline tools (`scripts/`, `benchmarks/`, `run_research_eval.py`) | Accepted | They construct `RAGPipeline()` without a scope, so they read the whole index. They are operator tools, not API routes. |
| Admin moderation | Accepted | Admins cannot see private uploads in the library, so deleting one needs its id. |
| Out of scope (unchanged) | — | Refresh-token `token_version`; Redis; rate-limit coverage; files on disk are not encrypted. |

**Production readiness:** the isolation tests pass and the risks above are
documented. This is not a claim that the system is production-ready.
Deployment still needs:
- a decision on `PUBLIC_UPLOADER_IDS`: set it, or deliberately leave it
  empty;
- a review of the results of the P-12 query;
- the deferred items.
