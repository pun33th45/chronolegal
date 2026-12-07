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
| C4 | minor | `pages/ChatPage.tsx:348-354, 334-343` | **Fixed in `d6759ab`.** A chip clicked *while the answer is still streaming* stored `messageId: 'streaming-answer'`; when the stream ended the panel showed "No source selected". | Chips and claim markers on the streamed copy are now `aria-disabled` and labelled "Opens when the answer is complete"; live once the saved message arrives. Test: `ChatPage.test.tsx` (pending chip). |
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

## Accessibility and cross-browser pass (Step 2)

Run against the live app and backend with real data (`frontend/e2e/specs/*.e2e.ts`, see
`frontend/playwright.config.ts`). Results of the final runs on 2026-12-05:

| Check | Browsers | Result |
|---|---|---|
| axe-core WCAG 2.1 A/AA (`a11y.e2e.ts`): landing, dashboard, chat answer, evidence panel, events timeline / graph / table, event drawer, library, search, compare, analytics, palette; light and dark | Chromium | 26/26 pass, 0 serious/critical (before fixes: 28 `label-content-name-mismatch`, 4 `color-contrast`, 2 `definition-list`, 2 `dlitem`, 2 `aria-hidden-focus` nodes) |
| Non-text contrast from computed colours (`contrast.e2e.ts`): focus indicators (first 10 Tab stops), field borders, placeholders, icons, every graph edge, node outlines, graph focus ring, timeline marks | Chromium | pass, light and dark |
| Keyboard-only walkthrough (`keyboard.e2e.ts`): palette → Ask → Tab to a `[n]` chip → evidence → close → focus on the chip; graph nodes with arrows → drawer → Escape → focus on the node | Chromium, Firefox, WebKit | pass (twice in a row). Submitting the question by Enter ran once in Chromium (`KB_ASK=1`, one LLM call); routine runs reopen a saved answer |
| 390 / 768 px (`layout.e2e.ts`): no sideways page scroll on 10 views, evidence bottom sheet fits and closes, timeline controls on screen | Chromium, Firefox, WebKit | pass |
| Forced colors, light and dark system scheme (`forced-colors.e2e.ts`): focus outline visible, SVG text and marks in timeline / graph, claim markers keep an icon | Chromium (emulation is Chromium-only) | pass, including the provision graph (A11) |
| Reduced motion: no animation longer than 20 ms after opening the bottom sheet | Chromium | pass |

### Fixed

| ID | Issue | Fix |
|---|---|---|
| A1 | Timeline marks, graph nodes and provision-graph nodes: visible (truncated) text inside the `role=button/link` differed from its accessible name (WCAG 2.5.3); header search and account buttons overrode their visible text | `f215499`: visible text moved to an `aria-hidden` sibling (still clickable); names start with the visible text |
| A2 | Conversation timestamp 80 % muted text below 4.5:1; analytics tiles used `dt/dd` outside a valid `dl`; Recharts pie added a tab stop inside its `aria-hidden` layer | `f215499` |
| A3 | Focus rings `ring-primary/30…60` were 1.6–2.9:1 in light | `319bb70`: solid `--ring`; light `--ring` 45 % → 40 % lightness (3.69:1). `--primary` unchanged |
| A4 | Field borders (`--input`/`--border`) 1.26:1 light, 1.45:1 dark | `319bb70`: `--input` 54 % / 45 % (3.19 / 3.56:1); search input and chat composer use `--input` |
| A5 | Placeholders: Tailwind preflight gray-400, 2.54:1 in light | `319bb70`: `muted-foreground` (5.57:1) |
| A6 | Graph node outlines (`--border`) 1.34:1 | `319bb70`: `--input` (3.38:1) |
| A7 | Graph "order stated in the judgment" edges in `--primary`, 2.96:1 on card | `9e64ca2`: `--ring` (3.69:1) |

### Not fixed

| ID | Severity | Issue | Why not |
|---|---|---|---|
| A10 | minor (a11y) | **Fixed in `d6759ab`.** Desktop evidence pane: focus stayed on the chip and Close was 18–19 Tab presses away; Escape did nothing | Focus now moves into the pane (Close is one Tab away); Escape in the pane closes it, returns focus to the chip and is not propagated (the palette's Escape leaves the pane open). Tests: `ChatPage.test.tsx`, `keyboard.e2e.ts` (Chromium, Firefox, WebKit) |
| A11 | minor (a11y) | **Fixed: light in `e285116`, dark in `e56f86b`.** Provision graph links: plain `--border` 1.34:1 light / 1.36:1 dark, shared gold 2.63:1 light | Measured against the card behind the graph (`section.bg-card`; dark rgb(20, 24, 36)). Light: plain 3.18:1, shared 3.77:1 (at 0.9 opacity). Dark: plain 3.03:1, shared 6.31:1. Asserted in both themes by `contrast.e2e.ts` and `forced-colors.e2e.ts`. The labels are the links (each opens or searches) and underline on hover and focus; the data is also in the table view |
| A13 | info (test) | **Fixed in `7f47775`.** axe on Analytics failed 1 in 6 runs with `scrollable-region-focusable` on `#main-content` | The scan ran while charts still showed skeletons (`aria-busy`), so `<main>` scrolled with nothing focusable inside. The spec now waits for the provision graph and for no `aria-busy` section; 18/18 scans that loaded passed afterwards. Two other timeouts in that run came from Neon closing DB connections (backend log), not from the page |
| A12 | info | Reduced-motion check covers CSS and Web Animations; framer-motion JS animations are covered by `<MotionConfig reducedMotion="user">` but not measured | — |

Not verified here: real screen readers (NVDA, JAWS, VoiceOver, TalkBack), real Windows High
Contrast themes (only Chromium's `forced-colors` emulation), physical phones and tablets (viewport
emulation only), Safari on macOS/iOS (Playwright WebKit on Windows only), Edge (Chromium engine).
