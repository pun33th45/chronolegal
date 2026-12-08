# Visual identity revamp: Midnight & Brass

Branch `visual-revamp`. A styling pass only: no feature, data-flow, API or backend
changes. Every colour now comes from a design token in
`frontend/src/styles/globals.css` (exposed through `frontend/tailwind.config.ts`),
so light and dark mode are two deliberate sets of values, not an inversion.

The palette was picked from three candidates on the dev-only `/dev/themes` page
(see [Choosing the palette](#choosing-the-palette)).

## Palette tokens

Values are what the CSS variables hold (as hex). Contrast figures are WCAG ratios
against the surface the colour is used on, checked by
`frontend/scripts/palette_tokens.py` (44 pairs per mode, all pass AA).

### Surfaces and text

| Token | Light | Dark | Use |
|---|---|---|---|
| `--background` | `#F7F7F4` | `#0B1220` | Page |
| `--card` | `#FFFFFF` | `#121C2B` | Cards, panels, top bar |
| `--popover` | `#FFFFFF` | `#192538` | Menus, toasts, elevated cards |
| `--surface-sunken` | `#F0F0EB` | `#152030` | Wells, inputs, table heads |
| `--accent` | `#EEF1F2` | `#1C2A3D` | Neutral hover tint |
| `--border` | `#E1E2DC` | `#243248` | Hairlines |
| `--input` | `#8A8C84` | `#647590` | Form borders, graph node outlines (3:1) |
| `--foreground` | `#0F172A` | `#E6EAF0` | Body text, headings |
| `--muted-foreground` | `#475569` | `#9DAABD` | Secondary text, eyebrows |

### Accents

| Token | Light | Dark | Use |
|---|---|---|---|
| `--primary` (brass) | `#C9A227` | `#D2B04F` | Filled primary button, active-nav bar, logo, one stat tile |
| `--primary-foreground` | `#0F1B2D` | navy | Text on brass (7.2:1 light) |
| `--primary-ink` | `#7A5D0C` | `#DCBD62` | Brass used as text (6.2:1 light) |
| `--interactive` (teal) | `#0E7C7B` | `#2A9F9C` | Selection, toggles, citation chips, graph focus |
| `--interactive-ink` | `#0B6B6A` | `#56C4C0` | Links (6.3:1 light) |
| `--ring` | `#0E7C7B` | `#56C4C0` | Focus rings, stated-order graph edges |
| `--destructive` | `#B42318` | `#F07167` | Delete, errors |

### Structure (the navy sidebar and brand areas)

| Token | Light | Dark |
|---|---|---|
| `--structure` | `#0F1B2D` | `#08101C` |
| `--structure-raised` | `#16263D` | a step lighter |
| `--structure-foreground` | `#E8EDF4` | `#E6EAF0` |
| `--structure-muted` | `#9BA9BD` | slightly dimmer |
| `--structure-border` | `#22334C` | darker |
| `--structure-accent` | `#1C2D47` (active/hover row) | darker |
| `--structure-indicator` | brass (active bar) | brass |
| `--structure-ring` | `#56C4C0` (focus on navy) | `#56C4C0` |

### Meaning colours (unchanged roles)

| Token | Light | Dark |
|---|---|---|
| `--verify-supported` | `#146C37` | `#5CC98A` |
| `--verify-partial` | `#9F4A06` | `#EDB25E` |
| `--verify-unsupported` | `#B91C1C` | `#F58A8A` |
| `--verify-unknown` | `#576274` | `#97A3B6` |
| `--event-filing` | `#3280DD` | `#4087DE` |
| `--event-court` | `#65389F` | `#C9ADFD` |
| `--event-judgment` | `#C05296` | `#C35C9B` |
| `--event-record` | `#768B09` | `#C5DF66` |
| `--event-custody` | `#8D3700` | `#F78955` |
| `--event-other` | `#64748B` | `#8F9BAE` |

The verification colours are one step darker than before in light mode so text
passes on its own 10% tint. The event colours were re-picked with a colour-blind
separation check (every pair) and kept away from the accent and verification hues.
Chart series colours are unchanged.

## Colour-usage rules

1. **Brass is rare.** At most one or two uses per screen: the filled primary
   action (Sign in, Start researching, New Research, Send, Research in Chat), the
   active-nav bar, the logo, and the one "key" stat tile. Never for links, focus or
   selection.
2. **Teal means "you can act on this" or "this is selected".** Links
   (`.link` or `text-interactive-ink`, underline on hover), focus rings, toggles,
   citation chips, the selected or hovered graph node, the active tab underline.
3. **Navy is structure.** The sidebar, the login brand panel, the landing closing
   CTA, the floating chat button. Text on navy uses the `structure-*` tokens.
4. **Badges are neutral or semantic.** Status is a dot plus text ("● Indexed").
   Coloured badges are for meaning only (verification states).
5. **Meaning colours are reserved.** Verification and event colours are never used
   for decoration; event colour sits on marks (dots, bars), and their labels use
   text tokens.
6. **Text wears text tokens.** `foreground`, `muted-foreground`, or an `-ink` step.
   A fill colour is never used for small text.
7. **Eyebrows** use `.eyebrow` (muted slate, tracked uppercase).
   **Serif** (Playfair) is for page titles only. **Numbers** in stats are
   `tabular-nums`.
8. **One brand treatment.** `.brand-surface` (navy with faint brass and teal
   glows and a fine grid) for brand moments; `.hero-band` is its light-surface
   counterpart for the dashboard greeting and landing hero.
9. **Motion.** `.card-lift` (1px lift and shadow on hover), `active:scale` press
   states, a 200 ms colour transition when the theme is toggled, skeleton
   shimmer. All respect `prefers-reduced-motion`.

## What changed, by area

- **Tokens and primitives:** new surface, interactive and structure roles;
  `legal-*` names kept as aliases of tokens. Button gains an `accent` variant,
  the secondary button is a bordered card, destructive is solid. Badge default is
  neutral. Inputs get a 3 px teal focus halo. Layered shadows.
- **Sidebar and top bar:** navy sidebar with a light logo variant, brass active
  bar on a subtle tint; clean card-coloured top bar with a hairline border.
- **Dashboard:** greeting in a hero band; the search card is the focal point;
  neutral chips with teal hover; stat cards with large tabular numbers and tinted
  icon tiles; new "Explore a timeline" card filled from the existing
  recently-indexed list (no new requests).
- **Library:** stronger rows (name, then court · year · status dot); Research and
  Open visible; Compare, Indexed passages and Delete in a "⋯" menu, Delete in red
  with the existing confirmation and permission rule; grid cards share the layout.
- **Login and register:** navy brand panel with light logo, grid motif and the
  Q&A card visibly labelled **Example**; white form side, filled brass submit,
  bordered secondary Google button.
- **Landing:** hero band; brass limited to the main CTA and the serif highlight;
  navy closing CTA; light logo in dark mode.
- **Chat:** teal citation chips, evidence highlight, progress and scope banner;
  neutral message bubbles; "Temporal" kind badge neutral.
- **Events & Graph:** 24 px grid on the graph canvas; selected and hovered node in
  teal; neutral lane separators on the timeline; teal tab underline.
- **Compare, Analytics, Search, Upload, Profile, Settings, Index inspector,
  Source viewer:** token pass (links, focus, eyebrows, icons). Analytics KPI cards
  match the dashboard stat cards.
- **Floating chat button:** navy with a brass hover; sits inside the page's bottom
  padding so it does not cover the last row.

### A bug fixed along the way

`GraphView` and `TimelineView` used fixed SVG ids (`g-arrow-cue`, `tl-plot`, …).
With two instances on one page (chat renders one timeline per temporal answer)
arrowheads and clip paths could resolve to the other instance's definitions. Ids
are now derived from `useId`.

## Screenshots

Before and after, light and dark, at 1440×900, captured from a local copy of the
data (no production access) with `frontend/e2e/visual-revamp.mjs`.

Click a thumbnail for the full image. The chat screens reopen saved answers (no new model calls); the compare screen is one real comparison.

| Screen | Before (light) | After (light) | Before (dark) | After (dark) |
|---|---|---|---|---|
| Landing | [![Landing](screenshots/visual-revamp/before/landing-light.png)](screenshots/visual-revamp/before/landing-light.png) | [![Landing](screenshots/visual-revamp/after/landing-light.png)](screenshots/visual-revamp/after/landing-light.png) | [![Landing](screenshots/visual-revamp/before/landing-dark.png)](screenshots/visual-revamp/before/landing-dark.png) | [![Landing](screenshots/visual-revamp/after/landing-dark.png)](screenshots/visual-revamp/after/landing-dark.png) |
| Login | [![Login](screenshots/visual-revamp/before/login-light.png)](screenshots/visual-revamp/before/login-light.png) | [![Login](screenshots/visual-revamp/after/login-light.png)](screenshots/visual-revamp/after/login-light.png) | [![Login](screenshots/visual-revamp/before/login-dark.png)](screenshots/visual-revamp/before/login-dark.png) | [![Login](screenshots/visual-revamp/after/login-dark.png)](screenshots/visual-revamp/after/login-dark.png) |
| Dashboard | [![Dashboard](screenshots/visual-revamp/before/dashboard-light.png)](screenshots/visual-revamp/before/dashboard-light.png) | [![Dashboard](screenshots/visual-revamp/after/dashboard-light.png)](screenshots/visual-revamp/after/dashboard-light.png) | [![Dashboard](screenshots/visual-revamp/before/dashboard-dark.png)](screenshots/visual-revamp/before/dashboard-dark.png) | [![Dashboard](screenshots/visual-revamp/after/dashboard-dark.png)](screenshots/visual-revamp/after/dashboard-dark.png) |
| Library (list) | [![Library (list)](screenshots/visual-revamp/before/library-list-light.png)](screenshots/visual-revamp/before/library-list-light.png) | [![Library (list)](screenshots/visual-revamp/after/library-list-light.png)](screenshots/visual-revamp/after/library-list-light.png) | [![Library (list)](screenshots/visual-revamp/before/library-list-dark.png)](screenshots/visual-revamp/before/library-list-dark.png) | [![Library (list)](screenshots/visual-revamp/after/library-list-dark.png)](screenshots/visual-revamp/after/library-list-dark.png) |
| Library (grid) | [![Library (grid)](screenshots/visual-revamp/before/library-grid-light.png)](screenshots/visual-revamp/before/library-grid-light.png) | [![Library (grid)](screenshots/visual-revamp/after/library-grid-light.png)](screenshots/visual-revamp/after/library-grid-light.png) | [![Library (grid)](screenshots/visual-revamp/before/library-grid-dark.png)](screenshots/visual-revamp/before/library-grid-dark.png) | [![Library (grid)](screenshots/visual-revamp/after/library-grid-dark.png)](screenshots/visual-revamp/after/library-grid-dark.png) |
| Chat (temporal answer) | [![Chat (temporal answer)](screenshots/visual-revamp/before/chat-temporal-light.png)](screenshots/visual-revamp/before/chat-temporal-light.png) | [![Chat (temporal answer)](screenshots/visual-revamp/after/chat-temporal-light.png)](screenshots/visual-revamp/after/chat-temporal-light.png) | [![Chat (temporal answer)](screenshots/visual-revamp/before/chat-temporal-dark.png)](screenshots/visual-revamp/before/chat-temporal-dark.png) | [![Chat (temporal answer)](screenshots/visual-revamp/after/chat-temporal-dark.png)](screenshots/visual-revamp/after/chat-temporal-dark.png) |
| Chat (factual answer) | [![Chat (factual answer)](screenshots/visual-revamp/before/chat-factual-light.png)](screenshots/visual-revamp/before/chat-factual-light.png) | [![Chat (factual answer)](screenshots/visual-revamp/after/chat-factual-light.png)](screenshots/visual-revamp/after/chat-factual-light.png) | [![Chat (factual answer)](screenshots/visual-revamp/before/chat-factual-dark.png)](screenshots/visual-revamp/before/chat-factual-dark.png) | [![Chat (factual answer)](screenshots/visual-revamp/after/chat-factual-dark.png)](screenshots/visual-revamp/after/chat-factual-dark.png) |
| Events & Graph | [![Events & Graph](screenshots/visual-revamp/before/events-graph-light.png)](screenshots/visual-revamp/before/events-graph-light.png) | [![Events & Graph](screenshots/visual-revamp/after/events-graph-light.png)](screenshots/visual-revamp/after/events-graph-light.png) | [![Events & Graph](screenshots/visual-revamp/before/events-graph-dark.png)](screenshots/visual-revamp/before/events-graph-dark.png) | [![Events & Graph](screenshots/visual-revamp/after/events-graph-dark.png)](screenshots/visual-revamp/after/events-graph-dark.png) |
| Compare | [![Compare](screenshots/visual-revamp/before/compare-light.png)](screenshots/visual-revamp/before/compare-light.png) | [![Compare](screenshots/visual-revamp/after/compare-light.png)](screenshots/visual-revamp/after/compare-light.png) | [![Compare](screenshots/visual-revamp/before/compare-dark.png)](screenshots/visual-revamp/before/compare-dark.png) | [![Compare](screenshots/visual-revamp/after/compare-dark.png)](screenshots/visual-revamp/after/compare-dark.png) |
| Analytics | [![Analytics](screenshots/visual-revamp/before/analytics-light.png)](screenshots/visual-revamp/before/analytics-light.png) | [![Analytics](screenshots/visual-revamp/after/analytics-light.png)](screenshots/visual-revamp/after/analytics-light.png) | [![Analytics](screenshots/visual-revamp/before/analytics-dark.png)](screenshots/visual-revamp/before/analytics-dark.png) | [![Analytics](screenshots/visual-revamp/after/analytics-dark.png)](screenshots/visual-revamp/after/analytics-dark.png) |

## Choosing the palette

`/dev/themes` (dev builds only; excluded from production) renders the real
components in three candidate palettes with a live contrast table. Palette A,
Midnight & Brass, was chosen; B and C were dropped because their primary accents
clashed with the verification colours.

![Theme preview overview](screenshots/visual-revamp/theme-preview/overview.png)

Panels: [A light](screenshots/visual-revamp/theme-preview/panel-a-light.png) ·
[A dark](screenshots/visual-revamp/theme-preview/panel-a-dark.png) ·
[B light](screenshots/visual-revamp/theme-preview/panel-b-light.png) ·
[B dark](screenshots/visual-revamp/theme-preview/panel-b-dark.png) ·
[C light](screenshots/visual-revamp/theme-preview/panel-c-light.png) ·
[C dark](screenshots/visual-revamp/theme-preview/panel-c-dark.png)

## Verification

- **Unit tests:** 321 of 321 pass (`npx vitest run`). Library and dashboard tests
  were updated for the overflow menu and the new timeline card. Their behaviour
  checks (confirmation before delete, delete disabled with the reason shown when
  not allowed) are unchanged.
- **Lint and types:** `npm run lint` (zero warnings) and `tsc --noEmit` are clean.
  The production build passes, and the build output contains no trace of the
  `/dev/themes` page.
- **Palette contrast:** `scripts/palette_tokens.py` checks 44 text and non-text
  pairs per mode. All meet AA.
- **axe (WCAG 2.1 A/AA), light and dark:**
  - The `e2e/specs/a11y.e2e.ts` views pass (24 of 26): landing, dashboard, chat
    answer, events timeline, graph, table and drawer, library, search, compare,
    analytics and the command palette. The two failures are the evidence-panel
    view, which cannot open with the local data (see Remaining issues).
  - Pages outside that spec pass in both modes in a separate axe run: login,
    register, privacy, upload, profile, settings, case page, index inspector,
    source viewer, library grid, and the evidence panel opened from a factual
    answer.
  - Three issues found along the way are fixed:
    - The chat scope pill measured 4.49:1.
    - Links inside sentences relied on colour alone. They now always carry an
      underline (`.link-inline`).
    - The Settings definition list had invalid markup. This predates the revamp.
- **Non-text contrast:** `e2e/specs/contrast.e2e.ts` passes in both modes.

## Remaining issues

- **Landing page images** (`public/landing/*.jpg`) are real screenshots of the
  previous beige UI. They are accurate content, but they no longer match the new
  palette. Retaking them from the current UI is a separate asset change.
- **The axe "chat evidence panel" test** opens a citation in the saved *temporal*
  answer. In the local QA data that answer has no inline citation chips, in the
  old build as well as the new one, so the test cannot open the panel. The panel
  itself passes axe from a factual answer. With production-like data, where the
  temporal answer carries citations, the test runs as written.
- **Benchmark pages** (admin-only) still use the legacy `legal-gold` and
  `legal-navy` class names. Those now resolve to tokens and pass contrast, but the
  pages were not restyled for accent discipline.
- **Remaining hex values** are all deliberate:
  - Google's multicolour "G" in the sign-in button.
  - The stylesheet of the standalone HTML export in chat.
  - The benchmark charts' fixed series colours.
- **Floating chat button:** at the very end of a page it sits in the reserved
  bottom padding. While scrolling, it can pass over the right-column cards, as
  any floating button does.
