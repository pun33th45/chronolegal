# Verification toggle and temporal knowledge graph: implementation report

Date: 2026-12-09. Written on branch `main` at `3756803`, with uncommitted working-tree changes. **Update 2026-12-10:** these changes were committed and pushed to `main` in `1ee3bf1` (2026-12-09). Known issues found afterwards (court attribution, affidavit statements labelled as the judgment's, the unflagged acquittal date conflict, claim labels visible in the Evidence panel when verification is hidden) are listed in `FINAL_PRE_RELEASE_AUDIT.md` (P0-2, P1-14 to P1-16, P1-20).

## 1. What already existed

- **Claim verification (NLI).** Each answer was checked and the result was always shown above it: the "N of M claims supported" summary, a status filter and an "Inline marks" switch.
- **Temporal engine** (`backend/app/services/temporal/`). It is rule-based and uses no language model:
  - an event extractor (`rule-1.2`);
  - relations: BEFORE / AFTER / SIMULTANEOUS / INCLUDES / DURING / OVERLAP, each recorded as either stated in the text or computed from dates;
  - contradiction detection;
  - a graph cache (`temporal_data/{case_id}.json`);
  - chronology reasoning: SEQUENCE / BEFORE / AFTER / BETWEEN / ORDER / GAP / WHEN.
- **Events tab** on the case page, with:
  - three views: timeline, event-only relation graph and table;
  - category chips, search, and a toggle for events from cited precedents;
  - an event drawer showing the sentence and a passage link;
  - a chronology question box.
- **Entry points:** the dashboard, the command palette, the chat "View in graph" button and the upload page.

**Missing before this work:**
- entity nodes (courts, people, parties, statutes) in the graph;
- clickable relation evidence;
- a time-range filter;
- "which court" and "which cited cases" questions;
- labels saying what each date is;
- a reliability notice;
- a link from case-scoped chat to the graph.

## 2. What was implemented

### Feature 1: verification hidden by default
- The NLI check still runs on every answer. Only how the result is displayed changed.
- No verification statistics are shown above or below the answer by default. The inline claim marks are also off by default.
- A **Show verification** button sits under each answer:
  - It reveals the totals, the supported / partial / unsupported counts and the status filter.
  - It shows each claim with its status, its evidence excerpt ("Evidence" or "Closest passage"), the cited sources as clickable citation chips, and the reasons.
  - It turns on the inline marks.
  - **Hide verification** collapses all of this again.
- The answer's own citation chips `[n]` are always shown, independent of the toggle.
- State is kept per answer:
  - Each answer manages its own toggle, so a new answer or another conversation starts hidden.
  - The filter resets when the panel is closed.
  - The panel is not offered while an answer is still streaming.
- Accessibility: the toggle is a real `<button>` with `aria-expanded` and `aria-controls`. Its layout wraps on narrow screens.

### Feature 2: temporal knowledge graph and reasoning

**A. Timeline (Events tab)**
- Existing behaviour is kept: chronological order; dates and ranges; precision ("month or year only"); events placed only by the judgment's ordering words; a separate list for events with no date; contradictions ringed in red.
- **New:**
  - every date is labelled as a **judgment, order / decision, hearing, filing or event date** in the drawer, the table and the answers;
  - a **year from / to filter** with an **"Include undated events"** switch. An event is kept when any part of its date range overlaps the filter.

**B. Interactive graph**
- **Entity chips** add entity nodes to the graph: Courts, Judges & people, Parties, Institutions, Statutes & provisions. They are off by default.
  - Each entity is joined by a dotted line to the events whose sentence names it.
  - At most the 12 most-mentioned entities are drawn, and the panel shows "Showing 12 of N".
- **Relation arrows are clickable.** A wide invisible hit area makes them easy to click on touch screens. Clicking opens a details panel with:
  - the source event → relation → target event, each with its labelled date;
  - **"Stated in the judgment"** plus the sentence and its ordering words, *or* **"Computed from the two dates — inferred, not stated in the text"**;
  - the confidence;
  - a link to the source passage (for date-based relations, to both events' passages).
- **Entity nodes are clickable.** The details panel lists every event naming the entity, each clickable, with the warning that being named in a sentence does not mean the entity decided or took part in the event.
- The filters (category, time, search and cited precedents) apply to the graph. The existing behaviours still work: pan, zoom, minimap, hover-to-focus and event drawer.

**C. Reasoning (the "Ask about order, durations, courts and cited cases" box)**
- The chronology questions are unchanged: sequence, before, after, between dates, order, gap, when.
- **New: "Which court …?"** questions (`graph_questions.py`):
  - A court is reported only when the event's own sentence names it as *acting*. The accepted patterns are "<event> … by the <court>", "<court> … <event>" a few words apart, and "we <event>", which is attributed to the bench writing the judgment.
  - A court that is only mentioned is listed as "mentions X but does not say it issued this event", not attributed.
  - When no sentence names the acting court, the answer says "Court not stated in the evidence".
- **New: "Which cases are referred to?"**
  - Returns the events attributed to cited precedents, each with its sentence.
  - When there are none, it says so, and adds that this "does not prove no case is cited".
- "What changed between two decisions" is answered only as events *between* the two (the BETWEEN intent), not as a comparison of the decisions.
- Every answer lists its events with their sentence and a source-passage link. No language model is involved.
- Research Chat still uses the original chronology classifier, so chat answers are unchanged.

**D. Attribution**
- Events narrated from cited precedents are kept apart from this case's events. They are hidden by default, tagged "cited precedent, not this case" in answers, and excluded from chronology with a count shown.
- Date roles separate the judgment date from order, hearing and filing dates.
- Uncertainty is visible: date precision, "approximate", "date not stated", inferred relations, contradictions, and a permanent reliability notice.
- **Not implemented:** separate or dissenting opinions are not told apart from the court's opinion. The notice says so.

**E. Navigation**
- From a case page, open the **Events** tab.
- From case-scoped Research Chat, use the new **Timeline & graph** link next to "View judgment".
- The existing paths still work: the dashboard spotlight, the command palette, chat "View in graph" and the upload page.
- Search, chat, the library and compare are untouched, and their tests pass.

## 3. Files

**Backend**
- `app/services/temporal/graph_questions.py` (new): COURT and CITED questions and actor-based court attribution.
- `app/api/v1/endpoints/temporal.py`: `/query` now routes through `graph_questions.answer_question`.
- `tests/unit/test_temporal_graph_questions.py` (new, 19 tests).
- `tests/unit/test_temporal_api.py`: added one HTTP test.

**Frontend**
- `features/chat/AssistantMessage.tsx`, `VerificationSummary.tsx`: the verification toggle.
- `features/temporal/GraphView.tsx`: entity nodes, clickable edges, stable defaults.
- `features/temporal/GraphDetails.tsx` (new): the relation and entity details panel.
- `features/temporal/graphKeys.ts` (new): relation keys, kept outside the lazily loaded graph code so the graph library stays out of the main bundle.
- `features/temporal/EventsPanel.tsx`: time filter, entity chips, details panel, reliability notice, new example questions.
- `features/temporal/TemporalAnswerView.tsx`: court attribution, cited-case tags, date roles, explanations.
- `features/temporal/eventModel.ts`: date roles and entity collection.
- `EventDrawer.tsx`, `EventTableView.tsx`: date-role labels.
- `pages/ChatPage.tsx`: the "Timeline & graph" link.
- `types/index.ts`: `courts`, `courts_mentioned` and `narrative_scope` on answer events.

**Frontend tests**
- `features/temporal/GraphExplorer.integration.test.tsx` (new, 9 tests).
- `__fixtures__/rudul_court_answer.json` and `rudul_court_empty_answer.json` (new; real backend output).
- Updated: `features/chat/answer.test.tsx`, `ChatResearch.integration.test.tsx`, `temporal.test.tsx`.

**Not touched:** `.env`, `.env.neon`, retrieval flags, gold labels, benchmark data, and the three files you already had uncommitted changes in (`backend/Dockerfile`, `app/core/config.py`, `app/main.py`).

## 4. Where the graph data comes from

1. When a judgment is uploaded, its passages are indexed.
2. The rule-based extractor reads those passages and writes events, entities, relations and contradictions to `backend/temporal_data/{case_id}.json` (`store.get_or_build`).
3. The Events tab reads that file through `GET /api/v1/temporal/{case_id}/graph`, which requires sign-in and access to the case.

Every event and entity comes from one source sentence with a passage index. Nothing is generated by a language model, and nothing is filled in when the text is silent.

## 5. How reasoning works

`POST /api/v1/temporal/{case_id}/query` works in three steps:

1. **Classify the question.**
   - Questions that ask for a court ("which court …", "who passed …", "by which court …") are COURT questions.
   - Questions about cited, referred-to or relied-on cases are CITED questions.
   - Everything else goes to the existing chronology engine, unchanged.
2. **Match the question to events.** Phrases such as "the acquittal" are matched to events by type and wording. A verb in a COURT question first narrows the search to events of that type; for example, "adjourned" looks among hearings.
3. **Answer from the graph only:**
   - chronology answers come from the stated dates and the judgment's ordering words;
   - court answers come from the actor patterns in the event's own sentence;
   - cited-case answers come from the extractor's narrative-scope labels.

## 6. How evidence is shown

- **Events:** in the drawer and in answers, as the quoted source sentence plus "View source passage".
- **Relations:** in the graph details panel, either as the sentence with its ordering words and a passage link, or as "computed from the two dates" with both events' passages.
- **Courts:** "Court stated in the sentence as acting: X". Unattributed mentions are listed with their reason.
- **Verification:** per claim, the evidence excerpt and source chips, inside "Show verification".

## 7. Test results (all run on 2026-12-08/09)

| Suite | Result |
|---|---|
| Backend unit (all) | **1160 passed, 18 skipped** |
| Backend temporal / chat / RAG / verification subset | 212 passed |
| Frontend type check (`tsc --noEmit`) | clean |
| Frontend tests (`vitest run src`) | **52 files, 361 tests passed** |
| Docker rebuild (`START_CHRONOLEGAL.bat rebuild`) | all 6 launcher checks OK; migration 0003; 5 judgments; 1,362 passages |
| Served bundle | contains all new UI strings (verification toggle, graph, filters, court answers) |
| In-container graph questions on the real Rudul Sah graph | acquittal → Court of Sessions; "we passed a specific order" → this bench; cited cases → empty, stated honestly; sequence in date order |
| `/temporal/*/query` without sign-in | 401 |
| CORS | localhost:8080 and chronolegal.vercel.app both still allowed |

**Real-judgment checks in the tests:**
- dates come out in order;
- every answer event has a sentence and a chunk;
- the court reported is the actor, not just any court in the sentence: the Court of Sessions acquitted the petitioner, but it is *not* reported as ordering his release.

**Bug found and fixed during testing:** an unstable default in the graph component sent the graph into an endless re-render whenever the caller passed no entity list. This affected the 250-event scale test and the theme preview page. It is fixed with a stable empty default.

**Not run:** a signed-in browser click-through of the Docker app. My test account has no judgments, because uploads are visible only to their uploader, and I did not upload data into your stack. The same pages were exercised in rendered integration tests with real extractor output, and the backend was checked inside the container.

## 8. Limitations, stated plainly

- **The temporal engine is not validated.** On the small held-out check, relation accuracy was 1/6 (0.17, 95% CI 0.03–0.56) and lenient event F1 was 0.308. The in-domain figures (0.85, 0.935) do not carry over. The UI states this on every Events tab.
- Court attribution is rule-based, from a single sentence. Coreference is not resolved: "the learned Judge passed …" is not attributed to a court.
- Separate, concurring and dissenting opinions are not distinguished from the court's opinion.
- Cited-case detection finds only dated narratives of other cases, not every citation.
- "What changed between two decisions" is answered as the events between them, not as a legal comparison.
- Entity names are matched only by exact text (ignoring case), so two spellings of the same court or party appear as two nodes.
- The labels behind the evaluation figures were annotated by an AI (Claude), not by lawyers.

## 9. Demo in Docker (about 3 minutes)

1. Run `START_CHRONOLEGAL.bat` and wait for "READY". Open http://localhost:8080 and **sign in with your own account**, which owns the judgments.
2. **Feature 1:** open Research Chat and ask a question. The answer shows no verification statistics. Click **Show verification** to see the counts, the per-claim evidence and the source chips. Click **Hide verification** to collapse them. Ask a second question and note that the new answer starts hidden.
3. Open the library, choose *Rudul Sah v. State of Bihar*, then open the **Events** tab. Alternatively, in case-scoped chat, click **Timeline & graph**.
4. Point out the reliability notice (1/6, 0.308). In the table view, show the date labels (judgment date vs hearing date vs order date). Set **Years 1982 to 1983** and turn off **Include undated events**.
5. Switch to **Graph**:
   - Click an arrow. "Stated in the judgment" shows the sentence and the passage link; a dated arrow shows "Computed from the two dates".
   - Turn on **Courts** and click *Court of Sessions* to list the events naming it.
6. Ask **"Which court acquitted the petitioner?"**. The answer is the Court of Sessions, with its sentence.
7. Ask **"Which court ordered the release?"**. The answer is "Court not stated in the evidence"; the Court of Sessions is listed as mentioned only.
8. Ask **"Which cases are referred to in this judgment?"**. None are found, and the answer says this does not prove none are cited.
