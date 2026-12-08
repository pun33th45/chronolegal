# Layout & navigation redesign

Branch `layout-redesign`, built on `visual-revamp` (palette A, "Midnight & Brass").
The layout changed: the app shell, navigation and the page layouts. The palette did not.

- **Routes:** unchanged. Every URL that worked before still works; **no redirects were needed**.
- **Backend:** no changes. Items the UI would use but the API doesn't provide are listed in
  [TODO_BACKEND.md](TODO_BACKEND.md) (B13–B18 were added during this work).
- **Dependencies:** none added. Uses Radix (Dialog, Select, DropdownMenu, Tooltip),
  framer-motion and the existing chart code.

## Navigation map

```
Sidebar (dark navy, collapsible to a 64 px icon rail; "[" toggles; choice remembered per browser)
├─ [ + New research ]                    brass, the shell's one primary action
├─ RESEARCH
│  ├─ Dashboard                          /dashboard
│  ├─ Legal AI Chat                      /chat
│  │   └─ Recent (up to 3 real threads)  /chat/:id   (collapsible)
│  ├─ Search                             /search
│  └─ Compare                            /compare
├─ LIBRARY
│  └─ Library  [count]  [+]              /knowledge-base   (+ = /upload; also active on /cases/*)
├─ INSIGHTS
│  ├─ Analytics                          /analytics
│  └─ Benchmarks            admin only   /benchmarks
├─ ADMIN                    admin only
│  └─ Admin Panel                        /admin
└─ User card → Settings · Theme (light / dark / system) · Sign out

Top bar (sticky, translucent): breadcrumb · Ctrl K command palette · page actions (e.g. Upload on Library)
Phones: sidebar becomes a drawer; bottom tab bar = Dashboard · Chat · Library · Search
Floating chat button: hidden on /chat; scroll areas pad the bottom so it never covers content
```

Admin visibility uses the existing `user.is_admin` field. The Benchmarks API is admin-only, so the
nav item is admin-only too. Non-admins who open the URL see an explanation, not an error.

## What changed, page by page

| Page | Before | After |
|---|---|---|
| Shell | Flat equal-weight list, theme toggle in the top bar, "Collapse sidebar" row | Grouped nav, brass active bar, icon rail, user menu with theme, recent chats, breadcrumb top bar, phone tab bar |
| Dashboard | Single column | Hero search, then a grid: library stats, a timeline spotlight from a real case's extracted events, recent research, recently indexed judgments |
| Chat | Evidence pane always open, even when empty | Full-width conversation; evidence opens as a drawer from a citation or claim marker and can be pinned; history panel can be hidden; 2×2 starter cards (one temporal, from a real case); elevated composer with a scope chip |
| Library | Stats band and a filter row that scrolls away; row cards by default; Upload as a page button | Sticky toolbar under the top bar (search, Radix court and sort selects, view toggle); grid of cards by default, Research the main action, Compare / Passages / Delete in the "⋯" menu (Delete confirmed); list view is a table sortable by name, passages and date; Upload in the top bar |
| Benchmarks | Opened on an empty "No results shown yet" card | Opens on a summary of the latest completed run (date, dataset, Recall@10 for ChronoLegal vs BM25) with "View full results"; Radix selects in the suites; non-admins get an explanation |
| Compare | Two native selects | Two picker cards with searchable comboboxes (name, court, year, judges), a VS badge holding the swap, a summary of each pick, 3 suggested questions, and a **"Not verified"** label on the written comparison |
| Search | Inline filters row | Search hero; a filter panel on the left (a sheet on phones): court, year range, judgment, result count; result cards with a passage reference, highlighted terms, a three-step relevance meter, and "Open passage" / "Ask about this" |
| Upload | One column | Dropzone on the left; a "What happens to your judgment" stepper on the right that follows the backend's real stage while processing; your recent uploads with status |
| Admin | Rainbow numbers, primary "Re-index All" | Standard page header; neutral tiles grouped as Corpus / Usage / Performance; Re-index All is secondary and confirmed in a dialog that says what it does |
| Case page | Header card scrolls away; sidebar stacked under the text on small screens | Sticky header (name, court, date, bench, Compare / Research in Chat) with the tabs under it; sticky right rail on wide screens, behind a "Case details" toggle below `lg` |

**Polish across pages:**
- Page transitions are 180 ms fades.
- Tiles and cards enter with a stagger.
- Cards lift 2 px on hover, and buttons press to a 0.98 scale.
- Empty states use an icon in a tinted circle.
- All motion respects `prefers-reduced-motion`.

## Honesty notes (where the UI shows less than it could)

- **Compare:** the comparison has no claim verification yet, so it is labelled "Not verified" (B13).
- **Upload:** events are not extracted during upload. The stepper says so and links to the Events
  tab once the judgment is added. It never shows an "Events" step as running.
- **Search:** the API cannot filter by judgment. "Judgment" narrows the results already returned,
  and the panel says so (B15). Each search makes one LLM call for the query rewrite (B16).
- **Admin:** the API's "searches today" figure is all-time, so it is labelled that way. Fields the
  API returns as fixed zeros (active users today, cache hit rate, storage) are not shown (B17).
- **Library and Dashboard:** the cases list has no event data, so there is no event strip on
  cards (B14).

## Verification

- **Type-check, lint, unit tests and build:** clean.
  - Type-check: `tsc --noEmit`.
  - Lint: `eslint src`.
  - Unit tests: `vitest run`, 51 files and 351 tests.
  - Build: `vite build`.
- **New tests:**
  - sidebar collapse and persistence
  - admin-only nav
  - evidence drawer open, close and pin
  - Compare combobox (filtering, keyboard, the other side excluded)
  - Library "⋯" menu and delete confirmation
  - Search year range and judgment filter
  - Upload live stepper
  - Admin re-index confirmation
  - case page rail
- **axe-core** (WCAG 2.0/2.1 A + AA) found **no violations** across 18 pages and states (dashboard;
  chat empty, with an answer, and with evidence open; library grid and list; compare empty and
  with the picker open; search with and without filters; upload; benchmarks; admin with and
  without the dialog; analytics; case page; settings; profile). Each was checked at desktop and
  mobile, light and dark.

## Screenshots

Real pages and real data from the local QA database, captured with Playwright. Every view below has
four files per side: desktop 1440 and mobile 390, each in light and dark. Files are named
`{desktop|mobile}-{view}-{light|dark}.png` in
[docs/screenshots/layout/before](docs/screenshots/layout/before) (the `visual-revamp` head)
and [docs/screenshots/layout/after](docs/screenshots/layout/after).

| View | Before (desktop, light) | After (desktop, light) |
|---|---|---|
| Dashboard | ![](docs/screenshots/layout/before/desktop-dashboard-light.png) | ![](docs/screenshots/layout/after/desktop-dashboard-light.png) |
| Chat, empty | ![](docs/screenshots/layout/before/desktop-chat-empty-light.png) | ![](docs/screenshots/layout/after/desktop-chat-empty-light.png) |
| Chat, with answer | ![](docs/screenshots/layout/before/desktop-chat-answer-light.png) | ![](docs/screenshots/layout/after/desktop-chat-answer-light.png) |
| Library, grid | ![](docs/screenshots/layout/before/desktop-library-grid-light.png) | ![](docs/screenshots/layout/after/desktop-library-grid-light.png) |
| Library, list | ![](docs/screenshots/layout/before/desktop-library-list-light.png) | ![](docs/screenshots/layout/after/desktop-library-list-light.png) |
| Compare, empty | ![](docs/screenshots/layout/before/desktop-compare-empty-light.png) | ![](docs/screenshots/layout/after/desktop-compare-empty-light.png) |
| Compare, two selected | ![](docs/screenshots/layout/before/desktop-compare-selected-light.png) | ![](docs/screenshots/layout/after/desktop-compare-selected-light.png) |
| Search | ![](docs/screenshots/layout/before/desktop-search-light.png) | ![](docs/screenshots/layout/after/desktop-search-light.png) |
| Upload | ![](docs/screenshots/layout/before/desktop-upload-light.png) | ![](docs/screenshots/layout/after/desktop-upload-light.png) |
| Benchmarks | ![](docs/screenshots/layout/before/desktop-benchmarks-light.png) | ![](docs/screenshots/layout/after/desktop-benchmarks-light.png) |
| Admin | ![](docs/screenshots/layout/before/desktop-admin-light.png) | ![](docs/screenshots/layout/after/desktop-admin-light.png) |
| Case page | ![](docs/screenshots/layout/before/desktop-case-light.png) | ![](docs/screenshots/layout/after/desktop-case-light.png) |

**Not captured:** Search with results and a finished Compare. Each would make LLM calls (the
search query rewrite; the comparison itself), so they wait for approval of the LLM quota.

## Known limitations

- On phones, the case page's "Case details" toggle comes after the judgment text.
- The main JS bundle is 850 kB (256 kB gzipped); Vite warns about chunks over 500 kB. Route-level
  code splitting is not part of this work.
- The old shell (`components/layout/AppLayout`, `Header`, `Sidebar`) is no longer used by the app;
  only the theme preview page still imports `Sidebar`. It can be removed in a cleanup commit.
- The dashboard hero's court filter is still a native `<select>`.
