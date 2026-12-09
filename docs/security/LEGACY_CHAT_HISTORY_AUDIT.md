# Legacy chat history: privacy audit (Phase 1B, 2026-12-04)

**For:** the project owner, who decides whether and how stored history is cleaned up.

**Scope:**
- This is an audit only. No record was deleted, updated or modified.
- No chat history and no cache was cleared.
- Production was not accessed. `.env` files and credentials were not changed or read.
- Every query ran on the **local QA copy** (`chronolegal_qa` on 127.0.0.1) inside `BEGIN READ ONLY … ROLLBACK`, in a session with `default_transaction_read_only=on`.
- Only counts were printed: no judgment text, no message text, no e-mail addresses.
- In this report, users are anonymised ("user 1", "user 2"), and the two published uploader accounts are not identified.

**Background:**
- Before the Phase 1 fix (`PHASE_1_PRIVACY_AUDIT.md`), chat retrieval searched every indexed passage, including other users' private uploads.
- Answers generated in that period were stored with the conversation.
- The Phase 1 fix stops new leaks. It does not change what is already stored.

---

## 1. Summary

| Question | Answer |
|---|---|
| Is another user's judgment content stored in chat history? | **Yes, by design of the old code.** On the QA copy, 117 assistant messages (in 80 conversations, belonging to 2 users) cite judgments that someone else uploaded. |
| Is any of it *private* under the current policy? | **On the QA copy: no.** Every one of those citations names one of the two uploaders now published through `PUBLIC_UPLOADER_IDS` (the six public demo judgments). **If `PUBLIC_UPLOADER_IDS` is left empty (the default), all 117 messages would show judgments that the reader can no longer open.** |
| Production | **Measured read-only (§9):** 6 answers of 1 user cite another account's uploads, all from a demo uploader; 5 of them cite a since-deleted judgment. 0 would be withheld if the demo uploaders are published, 6 if not. |
| Chat history, cached responses, or both? | **Chat history** is the lasting exposure. **Caches** are not exposed: pre-fix answer-cache entries cannot be read by the new chat code and expire within 1 hour (§5). |
| Can access be restricted without deleting data? | **Yes.** Every stored message is read through four code paths. A redaction applied at read time covers all of them and changes no data (§6). |

---

## 2. Tables and fields examined

| Table | Field | What it holds | Can it carry another user's judgment content? |
|---|---|---|---|
| `messages` | `citations` (JSONB list) | Per citation: `case_id`, `case_name`, `chunk_id`, `page_number`, `court`, `date`, `similarity_score`, `source_type`, and **`content`: the first 500 characters of the cited passage** | **Yes: verbatim passage excerpts** plus case metadata |
| `messages` | `content` (text) | The generated answer for assistant messages; the user's question for user messages | **Yes, for assistant messages:** a paraphrase or quotation of the retrieved passages. It cannot be redacted reliably, because the text is free-form |
| `messages` | `metadata` (JSONB; API name `analysis`) | `temporal`: events, dates, source sentences, evidence chunk ids, case id and name. `verification`: per-claim verdicts and evidence passages with `case_id` and `case_name` | **Yes:** event sentences and evidence passages |
| `conversations` | `title` | The user's first question | No: the user's own words |
| `search_feedback` | `retrieved_doc_ids` (text, comma-separated) | Ids returned for a rated search | Ids only (no text) |
| `search_logs` | `query`, `rewritten_query`, `filters_used` | The user's query, the rewritten query, the filters used | Ids only. The rewritten query is built from the user's history (§4.3) |
| RAG answer cache (`rag:{md5}`; Redis, or in-process if Redis is unavailable) | Answer, citations, temporal, verification | Same as an assistant message | See §5 |
| Summary and timeline caches (in-process) | Generated summaries and timelines | Whole-judgment derived text | Only served after the read check (Phase 1). Not exposed |

How ownership is decided:
- Uploaded judgments have `case_id = upload_{uploader_uuid}_{task}`.
- A citation is another user's if that uuid differs from the conversation owner's `user_id`.
- Non-upload ids belong to the shared corpus. None were found on this copy.

---

## 3. Queries used

### 3.1 Review of the Phase 1 §5 query

The query in `PHASE_1_PRIVACY_AUDIT.md` §5 **fails on real data**:

```
ERROR:  cannot extract elements from a scalar
```

The cause:
- 137 messages store `citations` as JSON `null`, not SQL `NULL` (every user message and 6 refused answers).
- `jsonb_array_elements` raises an error on a JSON scalar.

It also compares the uuid case-sensitively, while `access.py` lower-cases it. Use the corrected form below, which works on production as well. It is read-only and returns counts only.

### 3.2 Main query (counts)

```sql
BEGIN READ ONLY;
SELECT count(*)                       AS citation_rows,
       count(DISTINCT m.id)           AS messages,
       count(DISTINCT c.id)           AS conversations,
       count(DISTINCT c.user_id)      AS affected_users,
       count(DISTINCT lower(substring(cit->>'case_id' from 8 for 36))) AS cited_uploaders,
       count(DISTINCT cit->>'case_id')                                   AS cited_cases
FROM messages m
JOIN conversations c ON c.id = m.conversation_id,
     jsonb_array_elements(CASE WHEN jsonb_typeof(m.citations) = 'array'
                               THEN m.citations ELSE '[]'::jsonb END) cit
WHERE cit->>'case_id' ~ '^upload_[0-9a-fA-F-]{36}_'
  AND lower(substring(cit->>'case_id' from 8 for 36)) <> c.user_id::text;
ROLLBACK;
```

To see what remains private under the publisher setting, add:

```sql
  AND lower(substring(cit->>'case_id' from 8 for 36)) NOT IN (<published uploader ids>)
```

### 3.3 Supporting queries

The full script, 14 queries, all read-only, is in the QA scratchpad as `legacy_audit.sql`. Its other queries check:
- whether the cited judgment still exists (`LEFT JOIN legal_cases`);
- which citation fields are populated;
- other users' upload ids inside `messages.metadata`, matched with `regexp_matches(metadata::text, 'upload_([0-9a-fA-F-]{36})_')`;
- the split by message role;
- later answers in affected conversations;
- the date range;
- `search_feedback.retrieved_doc_ids`;
- `search_logs.filters_used` and `rewritten_query`.

---

## 4. Results (local QA copy, 2026-12-04)

### 4.1 Size of the data

| users | conversations | messages | of which assistant | assistant messages with citations | messages with metadata | feedback rows | search-log rows |
|---|---|---|---|---|---|---|---|
| 4 | 88 | 258 | 127 | 121 | 240 | 2 | 33 |

### 4.2 Potentially affected records

| Measure | Count |
|---|---|
| Citations naming **another user's** upload | **573** citation entries |
| … in assistant messages | **117** |
| … in conversations | **80** |
| … belonging to users | **2** (one of them is itself a publishing uploader) |
| … naming distinct uploaders / judgments | 2 / 7 |
| Of those, still private under the current setting (both demo uploaders published) | **0** |
| Of those, private if `PUBLIC_UPLOADER_IDS` is empty (the default) | **117 messages** |
| Messages whose cited upload has **since been deleted** | **5** (22 citation entries). The excerpts outlive the judgment |
| Affected messages that are user messages | 0. Only assistant answers carry the content |
| Messages with other users' ids in `metadata` | 91: verification 91, temporal 25. **All are within the 117**; no message is affected through metadata alone |
| Later answers in the same conversation as an affected answer | 43: 37 are themselves affected; **6 are "clean" but may have been shaped by the earlier answer** (§4.3) |
| Conversations with more than one affected answer | 30 (at most 3 in one) |
| Dates of affected messages | 2026-10-26 to 2026-12-04 |
| `search_feedback` rows naming another user's upload | 0 of 2 |
| `search_logs` rows naming another user's upload | 0 of 33 |
| Citations naming a judgment that no longer exists (any owner) | 22 messages, 2 judgments |

**Interpretation for this copy:** the "other users' content" in history is the six public demo judgments, uploaded by two developer accounts and now deliberately published. **No private judgment text is exposed on this copy under the current configuration.** This says nothing about production, where real users may have uploaded private documents.

### 4.3 Types of information exposed (for any record that is affected)

1. **Verbatim passage excerpts:** up to 500 characters per citation, populated on all 573 entries.
2. **Judgment metadata:** case name, court, date and page number (all 573 entries).
3. **Generated answer text:** paraphrased or quoted from those passages.
4. **Temporal analysis:** event sentences and dates from the judgment.
5. **Verification evidence:** passages quoted as evidence for each claim.
6. **Indirect:** on later turns, the last 10 messages (role and answer text) are passed back into:
   - the query rewriter;
   - the answer prompt;
   - the RAG cache key (`history_context`).

   This is how a stored leaked answer can keep influencing new answers. The 6 "clean" follow-ups are where that could have happened. This cannot be confirmed from the data.

Not exposed: the uploader's identity is not shown as text (it is encoded only in the case id), and nothing is shown to anyone except the conversation owner. Every conversation read is filtered by `Conversation.user_id`.

---

## 5. Caches

| Cache | Status | Action needed |
|---|---|---|
| RAG answer cache (`rag:`) | Since Phase 1, every chat, compare, retrieve and websocket pipeline is built with a scope, and its key always contains `"s": <scope fingerprint>`. Pre-fix keys had no `"s"`, so **the new code can never produce them**. TTL 1 hour. | **None.** In-process: gone on restart (the local stack runs in-process, Redis is unreachable by design). Redis: expires 1 h after deploy. |
| Same cache, unscoped callers | `benchmark_runs.py`, `benchmark_suites.py` and `scripts/run_retrieval_benchmark.py` build `RAGPipeline()` without a scope. Their keys have the old format, so within 1 h of deploy a benchmark run could reuse a pre-fix answer. | Low risk: admin-only, and only metrics are shown. Either wait 1 h after deploy before running benchmarks, or approve a targeted flush of `rag:*`. |
| Summary and timeline caches | Only served after `readable_case`. Tested in Phase 1 (warmed caches are not served to user A). | None |
| Scope cache (30 s), filter and analytics caches | Keyed by scope fingerprint | None |

**Conclusion:** the lasting issue is **chat history**. Caches need no clearing.

---

## 6. Can access be restricted without deleting data? Yes

All stored messages are read in exactly four places:

| Path | Purpose |
|---|---|
| `chat.py` `GET /conversations/{id}` → `get_with_messages` | Shows history to the owner (citations, content, analysis) |
| `chat.py` `POST /chat` → `get_messages(limit=10)` | History passed to the LLM |
| `chat.py` `POST /chat/stream` → `get_messages(limit=10)` | History passed to the LLM |
| `websocket.py` → `get_messages(limit=10)` | History passed to the LLM |

`GET /conversations` (the list) returns titles only: the user's own words.

**Proposed read-time redaction (not implemented):**

1. Add one pure function, e.g. `access.redact_message(message, user)`. It is string-only, using the existing `can_read`, with no database call and no LLM call. For an assistant message it collects the case ids in `citations` and the upload ids in `metadata`. If any id is not readable by `user`, it returns a copy with:
   - `content` replaced by a fixed notice ("This answer drew on a judgment you no longer have access to.");
   - `citations = []`;
   - `analysis = None`.

   The whole answer is withheld, not just the citation, because:
   - the answer text paraphrases the passage;
   - `[n]` markers would be renumbered.
2. Apply it on all four paths. On the three LLM paths, a withheld message must also be left out of `history_context`, so it influences neither the rewriter nor the prompt nor the cache key.
3. **Taint for follow-ups (recommended):** also withhold an assistant message that comes *after* a withheld message in the same conversation (6 such messages on this copy).
4. **Optional, needs a decision:** treat a citation of a *deleted* upload by another user as unreadable. This takes one batched `legal_cases` lookup per conversation read.

Properties:
- **No row is changed.**
- Reversible by configuration: if an uploader is later published, their messages reappear.
- Consistent with Phase 1: the same rule (`can_read`) decides access everywhere.
- On this copy, with the current setting, it would withhold **0** messages. With `PUBLIC_UPLOADER_IDS` empty, it would withhold **117 + 6**.

**Side effect to note:** if production does not set `PUBLIC_UPLOADER_IDS` for the demo uploaders, developer accounts' old demo conversations will appear redacted there. That is the intended behaviour, but it should be expected.

---

## 7. Recommended cleanup strategy (each step needs your approval; nothing is implemented)

| Step | What | Changes data? |
|---|---|---|
| 0 | **Measure production.** You, or I with your explicit approval, run the §3.2 query **read-only** against production, with and without the published ids. Counts only. | No |
| 1 | **Read-time redaction** (§6), with the tests in §8. A code change only, no migration. | No |
| 2 | **Decide the retention policy** for the affected rows: keep them redacted indefinitely, or scrub them later. Also decide whether deleting an upload should redact excerpts in other users' history (5 messages here). | No |
| 3 | **Only if step 2 chooses scrubbing:**<br>a. export the affected rows to an encrypted, access-restricted backup;<br>b. present a reviewed `UPDATE`, never a `DELETE`, that clears `citations[*].content`, the evidence text in `metadata`, and the answer `content` of the listed message ids only;<br>c. run it on a copy first, then on production after approval.<br>Conversations and user questions are kept. | **Yes (approval required)** |
| 4 | Redis: no flush needed. Wait 1 h after deploy before running benchmarks, or approve `rag:*` deletion. | Cache only (approval required) |

Not recommended:
- Deleting whole conversations. That removes the user's own questions, and it is irreversible.
- Clearing all history.

---

## 8. Tests required (before step 1 is called done)

Unit tests:
1. User A's stored assistant message citing B's private upload → `GET /conversations/{id}` returns the notice, `citations == []` and `analysis is None`, and none of the excerpt text appears anywhere in the response body.
2. The same message citing A's own upload, a corpus case, or a published uploader → returned unchanged.
3. A message whose only unreadable id is in `metadata` (temporal or verification evidence) → withheld.
4. A mixed message (one readable citation, one unreadable) → withheld whole.
5. Taint: a clean assistant message after a withheld one in the same conversation → withheld. A message before it → shown.
6. History to the LLM, for `/chat`, `/chat/stream` and the websocket: the redacted excerpt and answer text are absent from the rewriter input, the prompt and the `history_context` used in the cache key.
7. Publishing B through `PUBLIC_UPLOADER_IDS` → A's message reappears unchanged (reversibility).
8. User messages and conversation titles are never altered.
9. The redaction function makes no database write. Assert the session is not flushed or committed, and row counts are unchanged.
10. (If step 2 opts in) a cited upload of another user that has since been deleted → withheld.

Integration test on `chronolegal_test`:

11. Seed two users, a private upload and a message with JSON-`null` and array citations. Run the §3.2 query: the counts match, and it does not error on JSON `null`. Then call the API and check the redaction.

Regression:

12. The existing 966 unit and 22 integration tests still pass, along with the Phase 1 privacy suite (37 + 6).

---

## 9. Production results (approved read-only run, 2026-12-04)

**How it ran:**
- You approved this run explicitly.
- Database: the production Neon database (`DATABASE_URL`, read in-process and never printed).
- Read-only safeguards:
  - session `default_transaction_read_only = on`, set explicitly, because Neon ignored the startup parameter;
  - a `READ ONLY` repeatable-read transaction;
  - both verified as `on` before the first query; the script was built to stop otherwise, and an earlier attempt did stop there.
- Only `SELECT` and `SHOW` statements ran. The transaction was rolled back.
- Counts only were printed.

| Measure | Production |
|---|---|
| Users / conversations / messages (of which assistant answers) | 3 / 8 / 18 (9) |
| Judgments indexed (all uploads) / distinct uploaders | 6 / 2 |
| Citations naming **another user's** upload | **30**, in **6 answers**, **5 conversations**, belonging to **1 user** |
| Distinct uploaders / judgments cited | 1 / 3 |
| … uploader is one of the two demo (public-judgment) uploaders | 30 of 30 |
| … judgment **deleted** since | 22 citations, **5 answers**, 4 conversations, 1 judgment |
| … judgment still present | 8 citations, 2 answers, 2 conversations, 2 judgments |
| Citations of the user's own uploads | 15, in 3 answers |
| Citations of non-upload (corpus) ids | 0 |
| Answers the read-time filter would withhold if only the demo uploaders are published | **0** |
| … if `PUBLIC_UPLOADER_IDS` is empty | **6** |
| Answers affected through metadata only / through any metadata | 0 / 0 |
| Affected user messages | 0 |
| Clean follow-up answers after an affected answer | 0 |
| Dates of affected answers | 2026-10-26 to 2026-11-02 |
| `search_feedback` / `search_logs` rows naming another user's upload | 0 / 0 |
| Excerpts on affected citations | 30 of 30 (at most 500 characters) |

**Reading:**
- Production holds no answers built from an upload by any account other than the two demo uploaders.
- Every affected answer belongs to one user and cites one demo uploader's judgments.
- Five of the six cite a judgment that has since been deleted, so its excerpts outlive it.
- `PUBLIC_UPLOADER_IDS` is not set in `backend/.env`; the deployed host's setting was not inspected. If production leaves it empty, the filter would withhold all 6 answers from that one user.

## 10. Limits of this audit

- Production was examined only through the aggregate counts in §9.
- `messages.content` was not searched for judgment text. That would mean printing or matching private text, which the audit brief excludes. Answers are attributed through their citations instead. An answer whose citations were stripped, or a refusal, could in principle still paraphrase retrieved text. On this copy, all 6 assistant messages with `citations = null` are refusal or error notices (at most 87 characters; checked by pattern count, without reading them).
- Whether the 6 "clean" follow-ups actually reused leaked content cannot be determined from the data.

---

## 11. Implementation record (2026-12-04): **complete**

You approved the minimal read-time filter with these decisions:

1. Hide answers that cite a judgment the reader cannot read.
2. Hide answers that cite a deleted judgment, even if its uploader is published.
3. Judge each answer on its own: no hiding of later answers (this replaces the "taint" option in §6, item 3, and test 5 in §8).
4. Show a clear notice in place of a hidden answer.
5. Keep hidden answers out of the history sent to the language model.

**Changes (code only):**
- No migration, and no stored row changed.
- `.env` and production untouched.

| File | Change |
|---|---|
| `app/services/legal/access.py` | Added `HIDDEN_ANSWER_NOTICE`, `cited_case_ids`, `hidden_message_ids` and `visible_history`. Hiding is decided by:<br>• `can_read` (unchanged rule);<br>• one read-only `SELECT` of which cited judgments still exist, made only when something is cited. |
| `app/api/v1/endpoints/chat.py` | `GET /conversations/{id}` returns a **copy**: a hidden answer has `content` set to the notice, `citations` and `analysis` set to null, and `hidden: true`. `POST /chat` and `POST /chat/stream` send `visible_history(...)` to the pipeline. |
| `app/api/websocket.py` | The same `visible_history(...)` for websocket chat. |
| `app/schemas/conversation.py` | `MessageRead.hidden: bool = False`. Additive; the frontend shows the notice text as is. |
| `tests/unit/conftest.py`, `pytest.ini` | Autouse stand-in for the existence lookup, plus a `deleted_case_ids` marker. |

**Tests:**

| # (§8) | Test |
|---|---|
| 1 | `test_01_answer_citing_another_users_upload_is_hidden`: no excerpt, answer text or case id in the response |
| 2 | `test_02_readable_answers_are_returned_unchanged` (own upload, corpus, published) |
| 3 | `test_03_unreadable_judgment_only_in_analysis_is_hidden` |
| 4 | `test_04_mixed_citations_hide_the_whole_answer` |
| 5 | `test_05_each_answer_is_judged_on_its_own` (decision 3) |
| 6 | `test_06a/b/c`: `/chat`, `/chat/stream` and the websocket. Hidden answers are absent from the history, the rewriter input/cache key, and the prompt history |
| 7 | `test_07_publishing_the_uploader_shows_the_answer_again` |
| 8 | `test_08_user_messages_and_titles_are_never_altered` |
| 9 | `test_09_reading_history_never_writes_or_edits_stored_rows`: the real lookup issues one `SELECT`; stored objects are unchanged |
| 10 | `test_10_answers_citing_a_deleted_judgment_are_hidden_even_if_published` |
| 11 | `tests/integration/test_legacy_chat_privacy_sql.py`, on PostgreSQL. It checks:<br>• JSON-`null` citations;<br>• the §3.2 query counts;<br>• the filter result;<br>• a checksum of `messages`, unchanged. |
| 12 | The full suites (below) |
| — | `test_no_lookup_when_nothing_is_cited` |

With the filter disabled in memory, 11 of the 15 new unit tests fail. The 4 that still pass check that readable content is left alone.

**Results (local only):**
- Unit and API tests: **981 passed**, 34 skipped, 0 failed (966 before, plus 15 new).
- Integration tests on `chronolegal_test`: **23 passed**, 1 skipped.
- Live local stack, read-only `GET`s as the QA account: 79 conversations, 0 errors. 16 answers are hidden, which matches an independent read-only SQL count of that account's answers citing its own since-deleted test uploads (decision 2).

**Expected effect in production (from §9):**
- If the demo uploaders are published, the 5 answers citing the deleted judgment are hidden.
- If they are not published, all 6 affected answers are hidden.
