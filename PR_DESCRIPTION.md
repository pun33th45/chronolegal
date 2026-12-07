# UI revamp: chat evidence, temporal explorer, app shell, accessibility

`ui-revamp` → `main` · 56 commits since `c115f92` · 172 files (+13,067 / −1,839)

> **Read first: this branch also contains backend work, and the screenshots were taken against a
> backend that had uncommitted changes.** See [For the reviewer](#for-the-reviewer) before
> approving.

## Summary

A redesign of the research UI, built on the existing API. There is no mocked data: every value shown
comes from the backend.

- **Chat answers you can check.** Inline `[n]` citation chips and per-claim support markers open an
  evidence panel with the passage highlighted. The panel is a right pane on desktop and a bottom
  sheet on phones. A claim-verification summary can filter claims by status. Answers are tagged
  factual, temporal or "not enough evidence", and can be exported as Markdown or PDF.
- **Temporal explorer** on the case page (Events tab):
  - timeline, relation graph (dagre layout) and table views;
  - an event drawer with the source sentence;
  - deep links (`?event=`, `?highlight=` from "View in graph" in chat);
  - date precision shown exactly as the judgment states it;
  - PNG, SVG and JSON export.
- **App shell:** a new sidebar (collapse it with `[`), a Ctrl+K command palette (cases, events,
  pages, "Ask"), light and dark themes, a landing page with real screenshots, and redesigned
  Library, Search, Compare and Analytics pages.
- **Review and hardening:** an independent review of the frontend diff found 12 bugs, and all 12
  are fixed with regression tests. An accessibility and cross-browser pass found 7 problems, all
  fixed. Details: [REVIEW_FINDINGS.md](REVIEW_FINDINGS.md). Design notes:
  [UI_CHANGES.md](UI_CHANGES.md), [UI_AUDIT.md](UI_AUDIT.md).

## Screenshots

`docs/screenshots/before/` = `c115f92`; `docs/screenshots/after/` = this branch. All captures are
1440×900 against the real backend and real data (`frontend/e2e/screenshots.mjs`, log in
`after/capture-log.txt`).

| View | Before | After |
|---|---|---|
| Landing | [before](docs/screenshots/before/landing.png) | [after](docs/screenshots/after/landing.png) |
| Chat: factual answer (D.K. Basu) | [before](docs/screenshots/before/chat-factual.png) | [after](docs/screenshots/after/chat-factual.png) |
| Chat: temporal answer (Rudul Sah) | [before](docs/screenshots/before/chat-temporal.png) | [after](docs/screenshots/after/chat-temporal.png) |
| Chat: unanswerable | [before](docs/screenshots/before/chat-unanswerable.png) | [after](docs/screenshots/after/chat-unanswerable.png) |
| Chat, dark | [before](docs/screenshots/before/dark-chat-temporal.png) | [after](docs/screenshots/after/dark-chat-temporal.png) |
| Events: timeline | [before](docs/screenshots/before/events-timeline.png) | [after](docs/screenshots/after/events-timeline.png) |
| Events: timeline, dark | [before](docs/screenshots/before/dark-events-timeline.png) | [after](docs/screenshots/after/dark-events-timeline.png) |
| Events: graph | — (new) | [after](docs/screenshots/after/events-graph.png) |
| Events: table | — (new) | [after](docs/screenshots/after/events-table.png) |
| Event drawer | [before](docs/screenshots/before/events-drawer.png) | [after](docs/screenshots/after/events-drawer.png) |
| Case page sidebar | [before](docs/screenshots/before/case-sidebar.png) | [after](docs/screenshots/after/case-sidebar.png) |
| Library | [before](docs/screenshots/before/library.png) | [after](docs/screenshots/after/library.png) |
| Search | [before](docs/screenshots/before/search.png) | [after](docs/screenshots/after/search.png) |
| Compare | [before](docs/screenshots/before/compare.png) | [after](docs/screenshots/after/compare.png) ¹ |
| Analytics | [before](docs/screenshots/before/analytics.png) | [after](docs/screenshots/after/analytics.png) |

¹ `compare.png` was not recaptured after the contrast fixes, because capturing it runs a real LLM
comparison. Its field borders and focus ring are therefore the old, lighter ones. Everything else was
recaptured on 2026-12-05, after all fixes, by reopening saved conversations (no chat LLM calls).

Repository weight added by this branch: `docs/screenshots/before/` 3.0 MB and `after/` 3.9 MB (the
two `docs/screenshots/analytics-*.png`, 0.6 MB, predate the branch), plus `frontend/public/landing/`
0.45 MB. No other binaries were added.

## Dependencies

The only runtime dependency added is `@dagrejs/dagre`. The other two are dev-only. `package.json`
changes nothing else.

| Package | Kind | Why |
|---|---|---|
| `@dagrejs/dagre` ^3.1.4 | runtime | Layered layout for the relation graph (events ordered left to right, with edges routed between them). It is a small, dependency-free layout engine; writing one would be more code to maintain. It is **lazy-loaded** with the graph view, so it is not in the entry chunk. |
| `@playwright/test` ^1.65.2 | dev | Before/after screenshots and the e2e checks below, against the running app. |
| `@axe-core/playwright` ^4.14.1 | dev | Automated WCAG 2.1 A/AA rules for every main view in both themes. The lockfile gains only this package and `axe-core`. It is not shipped. |

## Test results

All of these were run on 2026-12-05. Frontend checks ran on a clean worktree of the branch head, not
on the shared working tree.

| Check | Result |
|---|---|
| `npm run type-check` | clean |
| `npm run lint` (max-warnings 0) | clean |
| `npx vitest run` | 47 files, 311 tests passed |
| `vite build` | passes. `VITE_API_URL` must be set: `vite.config.ts` refuses to build without it (a deployment guard), so a placeholder origin was used |
| Backend `pytest` (committed head, CI-style throwaway `SECRET_KEY`, no database) | 1080 passed, 58 skipped (the skips are DB-marked tests that need an isolated test database) |
| axe-core, 13 views × light/dark (`e2e/specs/a11y.e2e.ts`) | 26/26, 0 serious or critical |
| Non-text contrast: focus rings, field borders, placeholders, icons, graph edges and nodes, timeline marks (`contrast.e2e.ts`) | pass, light and dark |
| Keyboard-only walkthrough (`keyboard.e2e.ts`) | pass in **Chromium, Firefox and WebKit** |
| 390 / 768 px layouts (`layout.e2e.ts`) | pass in **Chromium, Firefox and WebKit** |
| Forced colors (light and dark) and reduced motion (`forced-colors.e2e.ts`) | pass (Chromium emulation) |

The e2e specs need the backend and `npm run dev` running, plus a signed-in test session. See the
header of `frontend/playwright.config.ts`. The session file and saved-conversation links live
**outside** the repository (`AUTH_STATE`, `CONV_FILE`). By default the specs make no LLM calls.
`KB_ASK=1` submits one real question, in Chromium only. That path ran once and the answer rendered.

### Bundle size (production build, JS minified, gzip in brackets)

| | Entry chunk | All JS |
|---|---|---|
| Before the revamp (`c115f92`) | 670 KB (205) | 1,961 KB (588) |
| This branch, before this pass | 1,034 KB (318) | 2,327 KB (701) |
| **This branch** | **788 KB (239)** | 2,323 KB (701) |

This pass moved two things out of the entry chunk:
- `react-dom/server`: 185 KB (57 KB gzipped), needed only by the PDF export;
- the graph view with dagre: 57 KB (20 KB gzipped).

Chunks over 500 KB: only the entry chunk, and it was already over 500 KB before the revamp. Most of
the remaining +118 KB is the new chat and temporal code, which loads with eagerly imported routes
(Chat, Case, Library, Search, Compare). The next step would be route-level `lazy()` for those pages;
that was not done here. Other large chunks are lazy and unchanged: Recharts (`BarChart`, 376 KB) and
`SourceViewerPage` (363 KB).

## Known limitations

From [REVIEW_FINDINGS.md](REVIEW_FINDINGS.md). These are minor, with no wrong data:

- **C4:** a chip clicked while an answer is still streaming shows "No source selected" once the
  stream ends. Clicking again works.
- **C5:** a claim that starts at punctuation inside bold text shows literal `**`.
- **C6:** if the full passage fails to load, the evidence panel silently falls back to the
  500-character preview.
- **T5b:** Ctrl+wheel zoom on the graph stops working after the graph remounts from an empty state.
  The zoom buttons still work.
- **T8:** Previous/Next in the event drawer ignore the table's sort, and show "0 / N" for a filtered-out
  event.
- **T10:** with the theme set to "system", the toggle's label lags behind an OS theme switch.
- **T11:** resizing resets the graph's pan and zoom.
- **T12:** when all events fall on one date, the axis labels overprint.
- **N1–N4:** cosmetic.
- **A10:** on desktop, the evidence pane's Close button is about 19 Tab presses from the chip, and
  Escape doesn't close the pane. Focus does return to the chip.
- **A11:** the analytics provision graph's grey links and gold shared-provision links are below 3:1
  in light mode. The same data is in the chart's table view. Changing this is a design decision.

What was **not** verified:
- real screen readers (NVDA, JAWS, VoiceOver, TalkBack);
- real Windows High Contrast themes (only Chromium's emulation was used);
- physical phones and tablets (viewport emulation only);
- Safari on macOS/iOS (only Playwright's WebKit on Windows was used).

## Needs backend work

From [TODO_BACKEND.md](TODO_BACKEND.md). The UI works around or hides each of these.

- **A1. Re-run the verification metrics.** `63ec3a6` changes claim extraction for markdown tables.
  Re-run `run_research_eval.py ablation` and then `report`, and mark the earlier ablation C4/C5
  numbers as "pre-fix" until then. This was not run on this branch.
- **A2. Judge names.** Still raw in `get_distinct_judges()` (filter dropdown) and `get_top_judges()`.
  These need a normalisation pass or a reviewed backfill. The production DB was not touched.
- **B1.** A side-effect-free read of the temporal graph. Today, `GET …/graph` extracts when no graph
  is cached.
- **B2.** Event ids that stay stable across re-extraction. Today's positional `E001…` ids can break
  "View in graph" links.
- **B3.** An explicit `answer_kind`. "Unanswerable" is currently inferred from refusal wording.
- **B4.** Clean answer `content` without the verifier's inline notes.
- **B5.** A structured bench with designation (CJ).
- **B6.** Event-level contradictions are untested on live data (no stored case has any).
- **B7.** Optional: `chunk_index` on citations.
- **B8.** Search highlights and page numbers.
- **B9.** Compare returned as structured topics.
- **B10.** One stored judge name with a "Bench:" prefix. It is cleaned for display on the client.
- **B11.** CORS for other local origins (informational only).
- **B12.** `GET /chat/conversations/{id}` drops `rank`, `source_type` and `selected_for` from
  citations. The UI numbers saved citations by stored order.

## For the reviewer

1. **This branch contains backend commits, not only UI.** 23 backend files (+2,456 / −41):
   - Revamp backend fixes, both small with tests: `63ec3a6` (verification: markdown tables) and
     `985c632` (bench-line parser).
   - Answer-accuracy and privacy work committed to this branch by a separate work session:
     `a8d5b3e` (Phase 2), `f73095e` (Phase 2b) and `62bec11` (Phase 1B legacy citation privacy).
     These have their own notes in `docs/research/PHASE_2*.md`. They should be reviewed as backend
     changes in their own right, or split into their own PR.
2. **The screenshots and the e2e runs used a backend with uncommitted changes.** While they were
   taken, the backend process ran from a working tree with another session's uncommitted edits to
   chat, RAG, verification and auth files. Some of those edits were later committed as the Phase
   commits above. At the time of writing the working tree again holds uncommitted backend changes
   (auth/session, rate limiting, deployment files) and two frontend files (`SettingsPage.tsx`,
   `services/api.ts`). **None of those are part of this PR.** What this means in practice:
   - The answer text, claim counts and retrieved passages in the chat screenshots reflect that
     backend state. A reviewer who asks the same questions against `main`'s backend, or against this
     branch alone, may get different wording and verification results.
   - The UI behaviour shown (chips, markers, evidence panel, timeline, graph) depends only on API
     fields that exist in the committed backend. See "Fields shown vs backend" in
     REVIEW_FINDINGS.md.
   - Frontend checks were re-run on a clean worktree of the committed head to rule out the
     uncommitted files.
3. **Test account visible in the screenshots.** The sidebar shows the test account's display name
   ("UI Screenshots") and a truncated email prefix. That is a dedicated test account; no password or
   token appears anywhere in the repository.
4. **Production database.** Nothing on this branch migrates, backfills or re-extracts. The e2e
   specs read cached data only (Rudul Sah's timeline is already extracted).

🤖 Generated with [Claude Code](https://claude.com/claude-code)
