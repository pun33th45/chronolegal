# Review findings — `ui-revamp` frontend (`c115f92..ce29231`)

Independent bug review of `git diff c115f92..HEAD -- frontend/` before merge, in two parts (chat /
citations / verification, and temporal explorer / app shell). The reviewers did not write the code.
Every finding marked *fixed* has a regression test that fails on the pre-fix code and passes after.
File:line references are to `ce29231` (before the fixes).

Severity: **important** = user-visible bug or wrong data with realistic input; **minor** = edge case;
**nit** = cosmetic or wording.

## Fixed

| ID | Severity | Where (at `ce29231`) | Failing scenario | Fix | Test |
|---|---|---|---|---|---|
| C1 | important | `features/chat/AnswerContext.tsx:31-34` (`citationByRank`); also `AnswerNotes.tsx:110-147`, `ActionBar.tsx:17-21` | Ask a question, let it finish (or reload): `GET /chat/conversations/{id}` returns citations **without `rank`** (confirmed on the live API: keys `case_id, case_name, chunk_id, content, similarity_score, page_number, court, date`). Every `[n]` became an inert grey span, claim markers opened "No source selected", Markdown/PDF export listed `[undefined]`. The committed after-screenshots show the inert `[1] [5] [6]`. | `b3c6768`: missing rank = 1-based stored position (the backend numbers documents 1..k in stored order; same rule as the pre-revamp `CitationCard`). Backend item TODO_BACKEND B12. | `services/api.chat.test.ts` |
| C2 | important | `features/chat/answerModel.ts:135-143` | Answers saved before the table-claim fix (`63ec3a6`) have spans over whole table lines incl. pipes and a header-row claim: the marker went before the leading `\|`, shifting columns (citation cell dropped) or turning the table into a paragraph. | `bfc555b`: no marker on header/delimiter rows; row markers stay inside the outer pipes; unsupported rows removed whole. | `answer.test.tsx` "C2" |
| C3 | important | `features/chat/answerModel.ts:30, 56-66` | An answer with supported, cited claims that also ends with the prompt's refusal sentence ("…does not contain sufficient evidence…") was replaced by the "Not enough evidence" card. | `00a11cb`: answered if any claim is supported/partly supported; without claim results, text citing `[n]` is a partial answer (backend refusals cite nothing). | `answer.test.tsx` "C3" |
| T1 | important | `pages/CaseViewerPage.tsx:494` (no remount per case) | Open event E004 on case A, go to case B that is in the Library cache (placeholder keeps the page mounted): B's unrelated E004 opens (ids are positional in every case); A's filters, Q&A answer and entity count carried over. | `cf2338f`: case view remounts per `caseId`. | `EventsNavigation.integration.test.tsx` "T1" |
| T2 | important | `pages/CaseViewerPage.tsx:105-107`, `features/temporal/EventsPanel.tsx:47-48` | From a case page on the Judgment tab, pick one of its events in Ctrl+K: URL changes, nothing happens. Picking the same event again after closing: nothing. | `cf2338f`: `?tab` / `?event` followed on every push/back-forward navigation. | same file "T2" |
| T7 | minor | `EventsPanel.tsx:296` | After a palette jump, close the drawer, switch tab and back (or reload): the drawer reopens. | `cf2338f`: closing removes `?event=`. | same file "T2" |
| T3 | important | `features/temporal/TimelineView.tsx:251, 476-528` | One or two lanes (one category, or a category filter): plot ≈ 126/190 px, `overflow-hidden`; hover card and same-date list were cut off, list buttons focusable but invisible. | `b42f0bc`: popups render outside the clipping box (same origin). | `temporal.test.tsx` "T3" |
| T4 | important | `TimelineView.tsx:194`, `eventModel.ts:148-157` | Year-only event "2010" labelled **"1 Jan 2010"** on the compact axis; "2010-05" → "1 May 2010"; header "between **Jan** 2010 and **Dec** 2015". Invents precision the judgment does not state. | `142c79d`: labels use the finest precision stated at that time; summary shows the year alone for year-only dates. | `temporal.test.tsx` "T4" |
| X1 | minor (a11y) | `components/ui/Drawer.tsx:291`, `CommandPalette.tsx:60`, `ChatPage.tsx:731` | No `Dialog.Trigger`, so Radix returned focus to `<body>` after closing the event drawer, mobile evidence sheet, palette, or desktop evidence pane. | `6f70daa`: `useReturnFocus` (opener, or last control used outside a non-modal drawer); desktop pane refocuses its chip. | `Drawer.test.tsx`, `CommandPalette.test.tsx` |
| T9 | minor | `components/layout/AppLayout.tsx:49` | `[` pressed inside a Radix modal (no `aria-modal`) collapsed the sidebar behind it / opened the phone menu under it. | `c4d09de` | `Sidebar.test.tsx` "T9" |
| T5 | minor | `hooks/useElementSize.ts:6-18` | Filter the timeline to only undated events (empty state), then clear: the plot keeps its old or 900 px fallback width and ignores resizes (clipped on phones). | `c34dd81`: hook follows the ref to the new node. | `hooks/useElementSize.test.tsx` |
| J1 | important (data) | judges shown raw in 5 places | `GET /cases` returns `"P.N. Bench: Bhagwati"` (Hussainara Khatoon). | `cfa0a58`: `judgeNames()` at display time; tests use the API strings verbatim. Backend item B10. | `caseMeta.test.ts`, `CaseViewerPage.test.tsx` |

## Not fixed (listed for follow-up)

| ID | Severity | Where (at `ce29231`) | Scenario | Why not now |
|---|---|---|---|---|
| C4 | minor | `pages/ChatPage.tsx:348-354, 334-343` | A chip clicked *while the answer is still streaming* stores `messageId: 'streaming-answer'`; when the stream ends the panel shows "No source selected" (mobile sheet stays open, empty). Between the `verification` event and the refetch, claim markers open without highlight. | Needs re-keying the selection to the saved message id; streaming state is shared with the other session's backend work in progress. Recoverable by clicking the chip again. |
| C5 | minor | `answerModel.ts:143` | A claim that starts at a bold run beginning with punctuation (`**“Life”** includes …`) breaks the emphasis: literal `**` shown (CommonMark flanking rules). | Rare; fix needs moving the marker inside the emphasis delimiters. |
| C6 | minor | `features/chat/EvidencePanel.tsx:215-224` | Full passage fetch fails (404/403): the panel silently falls back to the 500-character preview, so the highlight often disappears without saying why. | Not wrong data; wording change only. |
| T5b | minor | `features/temporal/GraphView.tsx:102-113` | Graph's Ctrl+wheel listener is attached once; if the graph remounts after an empty state (only cited events + "Cited precedents" on), wheel zoom stops (buttons still work). | Needs a case with only cited events; the width part (T5) is fixed. |
| T8 | minor | `features/temporal/EventDrawer.tsx:44-46, 70` | Selecting an event hidden by the current filters (via a relation link) shows "0 / N" with Previous/Next disabled. In Table view, Previous/Next ignore the table's sort and search. | Behavioural choice to make with the product owner. |
| T10 | minor | `lib/theme.ts:57-62` | Theme "system" + OS switches light/dark: the page updates, but the toggle's label and first click act on the old theme. | Low impact. |
| T11 | minor | `GraphView.tsx:95`, `TimelineView.tsx:92-94` | Resizing (or collapsing the sidebar) resets graph pan/zoom; with `?highlight` the timeline re-frames on resize. | Low impact. |
| T12 | minor | `timelineModel.ts:117-124, 201-204`; `TimelineView.tsx:127, 407` | All events on one date: proportional ticks over a lone month/year mark overprint at the centre. Arrow-key navigation covers only marks in view when zoomed (no auto-pan). | No NaN or crash; readability only. Table view lists everything. |
| N1 | nit | `CaseViewerPage.tsx:287` | Tab count uses `stats.events` (includes cited events); the panel header counts only this case's events. | — |
| N2 | nit | `EventDrawer.tsx` | "Date as written" shows the ordering cue ("thereafter") for undated events (backend fills `temporal_expression` with the cue). | Backend field semantics. |
| N3 | nit | `exportImage.ts` | PNG/SVG export does nothing, with no message, when the timeline shows its "no dated events" state. | — |
| N4 | nit | `hooks/useMediaQuery.ts`, `ActionBar.tsx` | New `subscribe` each render (listener churn, no leak); Copy's 2 s timer not cleared on unmount (harmless). | — |

## Checked and found correct

- Chunk ids `{case_id}__chunk_{n}` parsed consistently; passage query disabled without an index.
- Highlight offsets vs the fetched passage (code-point → UTF-16, whitespace-insensitive search); out-of-range `[n]` renders inert; `[n]` inside code untouched.
- Claim placement with no verification, zero claims, missing/overlapping/out-of-range spans: falls back to stripping the backend phrases; escaped `\|` unaffected.
- Timeline with a single event, all events on one day, 0 events: no NaN (span and zoom guards); partial and inverted dates parsed per the backend's `YYYY`, `YYYY-MM`, ranges; extraction failure shows the API message with Retry.
- 250+ events: hover changes only the hover state; clustering and dagre layout do not depend on it (no re-layout on hover).
- `?highlight=` ids missing after a re-extract are filtered out; the banner hides.
- Listener cleanup: wheel (non-passive, removed), ResizeObserver, Ctrl+K, `[`, matchMedia, palette debounce.
- Mobile sidebar drawer: focus in, Tab wrap, Escape, focus back to the menu button, `inert` when closed.
- Fields shown vs backend: every verification, temporal and event field the UI displays exists in the committed backend output, except `rank` on saved messages (C1, now derived from stored order — the same numbering the backend uses).
