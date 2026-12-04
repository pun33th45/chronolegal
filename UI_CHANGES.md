# ChronoLegal — UI changes (`ui-revamp`)

The frontend was reworked in place: same React/Vite app, routes, API calls and data flow. Nothing in the UI is
mocked; where the backend lacks data the element is hidden or worked around and listed in `TODO_BACKEND.md`.
Issue numbers refer to `UI_AUDIT.md` §4.

## Commits

| Commit | What |
|---|---|
| `8ce2bc4` | UI audit (`UI_AUDIT.md`) |
| `f2a0050` | Dependencies: `@dagrejs/dagre` (runtime), `@playwright/test` (dev) |
| `63ec3a6` | **Backend, Module 3:** table rows are claims, header/delimiter rows are not; tables stay valid after correction (see TODO_BACKEND A1 — metrics to re-run) |
| `985c632` | **Backend:** Indian Kanoon surname-first bench parsing (judge names) |
| `5980ad0` | Design tokens, dark mode, theme toggle, Drawer, SegmentedControl |
| `49bba8d` | Chat: evidence-first answer layout |
| `3c2aba7` | Temporal explorer: timeline, graph, table, shared event drawer |
| `9e5a155` | Test: 250-event performance |
| `60af42b` | Case page header and accessible tabs |
| `c42253b` | Ctrl+K command palette |
| `6419b52` | Landing page |

## 1. Design system (`5980ad0`)

- **Tokens** (`styles/globals.css`, `tailwind.config.ts`): full light and dark sets; semantic verification colours
  `verify-{supported,partial,unsupported,unknown}`; six event categories `event-{filing,court,judgment,record,custody,other}`;
  shadows, motion durations, named z-index layers (`sticky … toast`).
- **Contrast:** text uses `--primary-ink` (AA ≥ 4.5 : 1) instead of the 2.8 : 1 gold; verification and category colours are
  always paired with an icon and a text label, never colour alone.
- **Dark mode:** system / light / dark, set before first paint (no flash); fixed the hard-coded `class="dark"` bug.
- **Components:** `Drawer` (side panel / bottom sheet on Radix Dialog), `SegmentedControl` (radio group, arrow keys);
  Badge and Toaster moved to tokens. Existing Card, Tooltip, Skeleton, EmptyState, ErrorState, Modal reused.
- Reduced motion: already honoured app-wide via `MotionConfig reducedMotion="user"`.

## 2. Chat answers, citations, verification (`49bba8d`) — C1–C14

| Audit | Change |
|---|---|
| C1, C2 | Answer rebuilt from the verifier's draft + claim spans (`features/chat/answerModel.ts`): unsupported claims removed, no verification wording inside the prose; real GFM tables with sticky header, zebra rows, own scroll region. Old saved answers with broken tables are repaired on display. |
| C3, C13 | Citation chips `[n]` with hover preview; click opens the **Evidence panel** (right pane; bottom sheet < 1024 px) with the full stored passage, the supporting sentence highlighted, linked claims, "Open in judgment". "Retrieved passages" list with score bars and which claims use each. |
| C4, C5 | Scroll follows only when already at the bottom; content column 48 rem; answer, verification and sources separated into clear blocks. |
| C6 | Inline claim markers ✓ / ◐ (icon + accessible label), hover highlights the claim; summary bar "X of N claims supported" with status filters and a **Show verification** switch; claim-by-claim details; "Show original draft". Removed claims listed with the reason. |
| C7, C8 | Question-type badge (Factual / Temporal / Unanswerable). Unanswerable answers get a calm card with what was searched and rephrasing suggestions. |
| C9 | Temporal answers: Timeline ⇄ Table/Answer toggle, gap annotations, undetermined events, no internal IDs. |
| C10, C12 | Action bar: Copy (clean text), Export Markdown / PDF (print), Regenerate, **View in graph** (opens the case timeline with the answer's events highlighted), feedback. |
| C11 | Starter chips including temporal questions. |
| — | Progress steps follow the backend's real `status` events (retrieving → reranking → answering → verifying). |

## 3. Temporal explorer (`3c2aba7`) — G1–G12

Case page → **Timeline & graph** tab (`features/temporal/`):

- **Header in plain language:** "What happened, and when — 19 events read from the judgment between Mar 1967 and Aug 1983 …".
- **Three views** sharing filters, selection and one detail drawer:
  - **Timeline** (`TimelineView.tsx`, `timelineModel.ts`): **proportional** time axis (G4) or **compact** equal steps; zoom
    (buttons, Ctrl+wheel, + / − / 0), pan (drag, shift-wheel), minimap; only lanes that have events (G2) with a fixed gutter
    (G1); readable titles "Acquittal · Court of Sessions" at 12 px instead of IDs (G5); "+n" clusters for crowded spots,
    same-date clusters open a list; long gaps measured ("14 yr 4 mo"); month/year dates drawn as intervals; relations only
    for the hovered/selected event unless "Show all relations" (G8); arrow-key navigation between events.
  - **Undated tray** (G9): events with no date and no anchoring wording are listed, never placed on the axis; events tied
    to a dated one by the judgment's wording ("on that date") are drawn hollow and say so.
  - **Graph** (`GraphView.tsx`, dagre): earliest → latest; order stated in the text (solid) vs computed from dates (dashed),
    same-time / during styles (G7); hover fades unrelated events; fit / zoom / pan / minimap; opens at a readable zoom.
  - **Table** (`EventTableView.tsx`): sortable (`aria-sort`), all events.
- **Filters** (G10): category chips (multi-select, also the legend), search across titles, sentences and entities,
  cited-precedents toggle; **Export** PNG / SVG / JSON.
- **Event drawer** (`EventDrawer.tsx`): **Stated in the judgment** (sentence highlighted in its passage, date as written,
  action word, ordering words) kept apart from **Inferred by ChronoLegal** (type, normalised date, order from dates,
  rule score — "not a probability"); prev/next; **Ask about this event** pre-fills Research Chat.
- **Chat ↔ graph:** `?highlight=` (from "View in graph") fades other events and zooms to the answer's events; `?event=`
  (from the palette) opens an event.
- **Contradictions:** red ring + banner listing both sides; ChronoLegal does not pick one.
- Re-extract moved behind a confirmation dialog. Colours come from tokens (G11).
- **Performance** (G12): 250 events — timeline clusters and renders, graph lays out and renders in ≈ 0.4 s (jsdom test).

## 4. Other pages

- **Case page** (`60af42b`): header with court · date · bench size · decision · citation counts · core issue; tabs are an
  ARIA tablist with arrow keys and counts once loaded. "Events & Graph" → **Timeline & graph**; the LLM-written
  "Timeline" → **AI chronology** (two different features no longer share a name). Judges shown as normalised by the API (S1).
- **Command palette** (`c42253b`, X5): Ctrl/⌘+K from anywhere — cases (server search by name), events from timelines
  opened this session, pages, new chat, theme; free text → full-text search or a pre-filled chat question.
- **Landing** (`6419b52`, L1–L2): plain claims, four real "How it works" steps, differentiators illustrated with
  screenshots of real extractor output (Rudul Sah v. State of Bihar), footer with the disclaimer.

## 5. Dependencies

| Package | Kind | Why |
|---|---|---|
| `@dagrejs/dagre` ^3.1.4 | runtime | Directed layered layout for the relation graph (no rendering, ~49 KB min ESM, ships types). Writing a correct layered layout with crossing minimisation by hand was not justified. |
| `@playwright/test` ^1.65 | dev only | Before/after screenshots with the real backend. Not in the production bundle. |

No other packages were added; react-markdown, remark-gfm, Radix and lucide were already installed.

## 6. Tests

`npm test` (vitest): **37 files, 255 tests, all passing**. New or rewritten for this work:

- Markdown tables in answers, including repairing a saved broken table (`features/chat/answer.test.tsx`)
- Citation chip → evidence panel with the full passage; claim marker → best evidence with the sentence highlighted
- Verification badges, summary filter, show/hide switch, removed-claims note, original draft (`temporal.test.tsx`)
- Graph view switching (timeline / graph / table), undated tray, drawer stated vs inferred, `?highlight=`, re-extract
  confirmation (`EventsTab.integration.test.tsx`, real extractor fixture)
- Timeline model: ordering, cue placement, undated tray, proportional vs compact scale, clustering, gaps, ticks
- Judge name formatting: backend parser tests (`test_judge_names.py`) + case page shows normalised names
- 250-event performance (`scale.test.tsx`), command palette (`CommandPalette.test.tsx`)
- Backend: 5 table-claim tests (`test_claim_verification.py`), 4 bench-parsing tests

## 7. Screenshots

_Pending: captured with Playwright against the running backend (real data only) once the sign-in session for
screenshots is available. Before = build of `feature/temporal-evidence` at `c115f92`; after = `ui-revamp`._

## 8. Known limitations

- **Verification metrics:** the table-claim change alters Module 3 output for answers containing tables; the ablation
  (C4/C5) must be re-run and the report regenerated before quoting numbers (TODO_BACKEND A1).
- Unanswerable detection matches the backend's fixed refusal wording (TODO_BACKEND B3).
- Chat highlight links use positional event IDs, which can change after re-extraction (B2).
- Contradiction display is covered by tests only; no stored case currently has contradictions (B6).
- PDF export uses the browser's print dialog.
- Very dense timelines still need zooming to read every label; clusters keep them reachable by mouse and keyboard, and
  the Table view lists everything.
- Library, Search, Compare, Analytics and Dashboard pick up the new tokens, dark mode and palette but were not
  redesigned page by page.
