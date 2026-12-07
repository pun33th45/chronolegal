# ChronoLegal — UI Audit (Phase 0)

Date: 2026-12-04 · Branch audited: `feature/temporal-evidence` (with uncommitted work in progress)
Scope: frontend presentation only. Findings come from reading the source, the recorded real API
fixtures in `frontend/src/features/temporal/__fixtures__/` (Rudul Sah v. State of Bihar), and the
three screenshots supplied with the brief (landing, temporal chat answer, Events & Graph tab).
The backend was not running during the audit (`127.0.0.1:8000` not listening), so a live click-through
of every page is still outstanding — see "Audit limitations" at the end.

---

## 1. Stack summary

| Area | What is used |
|---|---|
| Framework | React 19 + TypeScript 5.7, Vite 6 (`npm run dev` → :5173, `vite preview` → :4173), proxy `/api` → `localhost:8000` |
| Routing | react-router-dom 6 (`src/App.tsx`), protected routes wrapped in `AppLayout` |
| Data | @tanstack/react-query 5, axios (`src/services/api.ts`); chat streams via `fetch` + SSE parser (`src/lib/sse.ts`) |
| State | zustand (`authStore`, `chatStore`) |
| Styling | Tailwind 3.4 + HSL CSS variables (`src/styles/globals.css`), `@tailwindcss/typography`, `class-variance-authority`, `tailwind-merge` |
| Components | Hand-rolled kit in `src/components/ui/` (Avatar, Badge, Button, Card, EmptyState, ErrorState, Input, MetricCard, Modal, PageHeader, Select, Skeleton, Spinner, Tooltip) over Radix primitives (dialog, dropdown, select, tabs, tooltip, switch, slider, scroll-area, progress) |
| Icons / motion | lucide-react, framer-motion 11 |
| Markdown | react-markdown 9 + **remark-gfm 4 (already installed and already configured** in `src/lib/markdown.tsx`) |
| Charts | recharts 2 (Analytics, Benchmarks, lazy-loaded) |
| Graph | Custom SVG (`src/features/temporal/TemporalGraph.tsx` + `layout.ts`); no graph-layout library |
| Lists | react-window + react-virtualized-auto-sizer (installed) |
| Toasts | react-hot-toast |
| PDF | pdfjs-dist (Source viewer, lazy) |
| Tests | vitest 2 + Testing Library + jsdom. Baseline: **34 files / 233 tests pass**, `tsc --noEmit` clean |
| E2E | **No Playwright** (neither npm nor Python) |
| Fonts | Inter (sans), Playfair Display (serif), JetBrains Mono (mono) |
| Dark mode | Tailwind `darkMode: ['class']` is set, many components carry `dark:` classes, **but no `.dark` token set exists in `globals.css` and there is no theme toggle** — dark mode is effectively unsupported |

## 2. Page map (routes → page → main API calls)

| Route | Page | Main API calls |
|---|---|---|
| `/` | LandingPage | none |
| `/login`, `/register`, `/auth/google/callback` | Login / Register / GoogleCallback (AuthLayout) | `auth/*` |
| `/dashboard` | DashboardPage | cases stats, recent conversations, knowledge-base summary |
| `/knowledge-base` | KnowledgeBasePage ("Browse Library") | `GET /cases` (filters, pagination) |
| `/knowledge-base/:caseId/chunks` | IndexInspectorPage | case chunks |
| `/chat`, `/chat/:conversationId` (`?case=&name=`) | ChatPage | `GET /chat/conversations`, `GET /chat/conversations/:id`, `POST /chat/stream` (SSE), `GET /cases/:id/summary` (scope), `POST /feedback` |
| `/search` | SearchPage | `POST /search` (hybrid) |
| `/compare` | ComparePage | `POST /compare` |
| `/upload` | UploadPage | `POST /documents/upload`, processing status |
| `/cases/:caseId` (`?tab=`) | CaseViewerPage — tabs Judgment · Entities · Timeline · Events & Graph · Summary | `GET /cases/:id`, NER, `timeline`, `temporal/graph` (+ re-extract), `summary`, similar cases |
| `/cases/:caseId/source` (`?passage=`) | SourceViewerPage | case text / PDF |
| `/analytics` | AnalyticsPage | `analytics/*` |
| `/benchmarks`, `/benchmarks/:runId/present`, `/highlights` | Benchmarks pages | `benchmarks/*` |
| `/admin`, `/settings`, `/profile`, `/privacy`, `/terms` | misc | — |

Shell: `AppLayout` = `Sidebar` (Research / Documents / Insights groups + user menu) + `Header`
(search field with a "Ctrl K" hint — this focuses a search box; **it is not a command palette**) + `ChatFab`.

## 3. API response shapes the UI consumes

### 3.1 Chat stream — `POST /api/v1/chat/stream` (SSE, one JSON object per event)

```
{type:"status", content:"understanding"|"retrieving"|"reranking"|"generating"|"verifying"}   ← real stage signals
{type:"citation", citations: Citation[]}          ← sent once, after the evidence gate
{type:"text", content:"…token…"}                  ← answer tokens (draft)
{type:"temporal", temporal: TemporalAnswer|null}  ← graph-based temporal reasoning, when the question is temporal
{type:"verification", verification: VerificationRecord|null}
{type:"done", conversation_id}
{type:"error", error}
```

Persisted message (`GET /chat/conversations/:id` → `messages[]`):
`{ id, role, content, citations: Citation[]|null, latency_ms, analysis: { temporal?, verification? } }`
— `content` is the **post-verification text** (`verified_answer`, see 3.3).

`Citation`: `{ case_id, case_name, chunk_id, content, chunk_text?, similarity_score, relevance_score?, rank,
page_number, court, date, acts, source_type }`. Answer markers `[n]` refer to `citations[n-1]`
(`normalizeCitationMarkers` also maps the `【n】` form).

### 3.2 Temporal answer (`analysis.temporal`)

`{ intent:{kind, anchors, asserted_relation}, status, case_id, case_name, anchors[], events: TemporalEventSummary[],
undetermined[], relation, gap:{computable, exact, days, breakdown{years,months,days}, min_days, max_days, reason},
contradictions[], explanation, evidence_chunk_ids[], citation_map{chunk_id→n} }`

`TemporalEventSummary`: `{ event_id, event_label, event_type, event_date, date_precision, temporal_expression,
event_description, chunk_id, chunk_index, sentence, inferred_date?, inference_note? }` — **structured events are
available**, so a temporal answer can be drawn as a real timeline, not only as the LLM's markdown table.

### 3.3 Claim verification (`analysis.verification`)

`{ claims: ClaimVerification[], skipped_statements[], summary:{total_claims, supported, partially_supported,
unsupported, support_rate, citation_correctness, method, model, latency_ms, claims_truncated},
original_answer, verified_answer, corrected, changes:{removed, marked} }`

`ClaimVerification`: `{ claim_id, claim, verification_status: SUPPORTED|PARTIALLY_SUPPORTED|UNSUPPORTED,
supporting_passage, closest_passage, document_reference{doc_number, case_id, case_name, chunk_id},
confidence, scores{…}, missing_facts[], contradicted, cited_documents[], citation_correct, method,
claim_type, derivation?, span:[start,end] }`

- `span` is a character range **in `original_answer`**. The backend sends it, but the TS type omits it.
- **Everything needed for claim-level UI already exists in the payload.** No new backend data is needed
  to draw per-claim markers, the summary bar or the removed-claims note.

### 3.4 Temporal graph — `GET /api/v1/temporal/cases/:id/graph`

`{ extractor_version, extraction_method, case_id, case_name, events: LegalEvent[], relations: TemporalRelation[],
contradictions[], graph{nodes, edges(incl. INVOLVES→entity)}, stats{events, dated_events, day_precision_events,
cited_case_events, relations{BEFORE:n,…}, entities, contradictions} }`

`LegalEvent`: `{ event_id, event_type, event_label, event_description, trigger, event_date ("1968-06-03" | "1983-08" |
"1982" | "a/b"), event_date_end, date_precision (day|month|year|range|unknown), date_qualifier, temporal_expression,
entities{persons, parties, courts, organizations, legal_provisions}, source_passage{chunk_id, chunk_index, page_number,
sentence}, confidence, narrative_scope (this_case|cited_case), doc_position, cue{text, relation, antecedent}|null,
also_stated_in[], extraction_method }`

`TemporalRelation`: `{ source, target, relation (BEFORE|AFTER|SIMULTANEOUS|INCLUDES|DURING|OVERLAP),
basis (date_comparison|textual_cue), cue, evidence, evidence_chunk_id, confidence }`

Rudul Sah real data: 19 events, 15 dated (13 to the day), 4 undated, 17 relations
(15 BEFORE / 1 SIMULTANEOUS / 1 AFTER), 12 entities, 0 contradictions, span 1967-03-25 → 1983-08-01.
`event_label` is a **type label** ("Acquittal", "Order passed", "Hearing / listing"); there is no per-event
human title field. A readable title can be composed deterministically from real fields
(label + main court/person/organisation entity, e.g. "Acquittal · Court of Sessions"); a true LLM-written
short title would be a backend addition (→ TODO_BACKEND).

### 3.5 Timeline tab — `GET /api/v1/timeline/:caseId` (existing Timeline tab; unchanged by the graph)

## 4. Issues

Severity: **P0** breaks content or misleads · **P1** major UX · **P2** polish.

### 4.1 Chat / answer (`/chat/...`)

| # | Sev | Issue | Root cause (verified in code) |
|---|---|---|---|
| C1 | P0 | Markdown table renders as one paragraph of `| … |` text | **Not** a renderer or newline problem — remark-gfm is wired in. `verifier.correct_answer()` (backend `services/verification/verifier.py:311`) appends ` *(only partly supported by the cited passages)*` **after the claim span**; `claims.extract_claims()` treats every table row, **including the header row** `| Date | Event | Source |`, as a claim. The marker lands after the header's last pipe → header has 4 cells, delimiter row 3 → GFM rejects the table → the block is one paragraph and soft line breaks become spaces. If a header row were judged UNSUPPORTED it would be **deleted**, also destroying the table. |
| C2 | P0 | "(only partly supported by the cited passages)" repeated inside the answer body | Same as C1: verification is written into `verified_answer` text, which is what is saved as `message.content`. Also a trailing `*Evidence check: N statement(s)… removed*` paragraph is appended as text. |
| C3 | P1 | Citations `[6]`, `[3]` are plain text | `normalizeCitationMarkers` only rewrites the marker form; nothing makes them interactive. Sources are a separate list of 3 cards below the answer. |
| C4 | P1 | "ANSWER" label clipped at top of scroll area | Messages container is `overflow-y-auto p-6` and auto-scrolls with `scrollIntoView` to the bottom on every streamed token; long answers end up with the label under the scope bar edge; no `scroll-padding`/`scroll-margin`. |
| C5 | P1 | Wall of text; answer, evidence and verification not separated | Answer, VerificationPanel (collapsed one-liner), TemporalCard (collapsed) and Sources stack in one column with the same weight; `legal-prose` has no table styling. |
| C6 | P1 | No per-claim markers in the body; verification lives in a collapsed list | `VerificationPanel` lists claims separately; claim `span` data is unused. |
| C7 | P1 | No question-type indication (factual / temporal / unanswerable) | Derivable from real data: `analysis.temporal` present → temporal; evidence-gate/verification "insufficient" text → unanswerable. |
| C8 | P1 | Unanswerable answers look like ordinary answers (or errors) | Backend returns a fixed `_INSUFFICIENT` text; UI has no distinct state. |
| C9 | P2 | Temporal reasoning shown as collapsed "Temporal reasoning used" with internal IDs (`[E004]`) | `TemporalAnswerView` prints `event_id`s and raw status strings. |
| C10 | P2 | Only Copy / 👍 / 👎 per answer; no export, regenerate, "view in graph" | — |
| C11 | P2 | Empty-state starters lack temporal prompts in global mode; starters are full-width rows | `SUGGESTED` / `CASE_STARTERS`. |
| C12 | P2 | Copy copies the text with inline verification markers | `copyContent` uses `message.content`. |
| C13 | P2 | Retrieval scores are not shown at all; no "which claims used this passage" | `CitationCard` shows passage + relevance label only. |
| C14 | P2 | Conversation delete button is hover-only (`opacity-0 group-hover`) → not keyboard/touch discoverable | ChatPage sidebar. |

### 4.2 Case page → Events & Graph tab

| # | Sev | Issue | Root cause |
|---|---|---|---|
| G1 | P1 | Event IDs (E012) overlap lane labels | Lane labels drawn inside the scrolling SVG at `x=10`, first column at `MARGIN.left=150`, labels up to ~190 px wide; node ID text at `y=-12` collides. |
| G2 | P1 | Empty lanes waste the canvas | `LANES` always drawn (5 × 96 px), regardless of content. |
| G3 | P1 | Graph overflows right, cut off, no zoom/pan/fit | Fixed `COL_W=132` per distinct date in an `overflow-x-auto` box; no transform controls. |
| G4 | P0 | Time axis evenly spaced across dates years apart | One column per distinct date (ordinal scale): 1967 → 1968 occupies the same width as 1977-02-18 → 1977-02-21. Misrepresents durations. |
| G5 | P1 | Tiny labels (9–9.5 px) showing internal IDs instead of event names | `TemporalGraph` renders `event_id` above and a 21-char truncated type label below. |
| G6 | P2 | Jargon header "19 events · 15 dated (13 to the day) · 15 BEFORE, 1 SIMULTANEOUS, 1 AFTER" | `EventsPanel.tsx:71`. |
| G7 | P2 | Legend line styles hard to tell apart | 2 px strokes in similar light colours; dash patterns 5-3 / 2-3 / 6-2 are near-identical at that size. |
| G8 | P1 | All relation edges always drawn → spaghetti on larger cases | No hover/selection-only mode. |
| G9 | P1 | Undated events placed at fractional columns next to an antecedent, or on the far right "undated (document order) →" — visually on the date axis | `layoutGraph` assigns `anteCol ± 0.5`. |
| G10 | P2 | No table view, no search, single-select type filter, no export | `EventsPanel`. |
| G11 | P2 | Hex colours hard-coded (`LANE_COLORS`, `RELATION_STYLE`); not theme-aware, no shared event-type palette with timeline/chat | — |
| G12 | P2 | Performance: every hover sets state on the whole SVG; layout memoised but edges re-render on each hover | `hoverEdge` state in `TemporalGraph`. |

### 4.3 Case sidebar

| # | Sev | Issue | Root cause |
|---|---|---|---|
| S1 | P1 | Judicial panel shows "Y.V. ((cj) Bench: Chandrachud", "Y.V. ((cj) Sen", "Amarendra Nath (j) Misra Rangnath" | (Inferred from the displayed fragments; to confirm against the stored row once the backend is up.) Header is Indian Kanoon's surname-first form `BENCH: CHANDRACHUD, Y.V. ((CJ)) SEN, AMARENDRA NATH (J) MISRA RANGNATH` (sometimes with a duplicated `BENCH:`). `case_metadata.extract_bench` splits on `,` → fragments straddle two judges; `clean_judge_name` doesn't know `((CJ))`. Expected: **Y.V. Chandrachud (CJ) · Amarendra Nath Sen · Rangnath Misra**. `Bench` is normalised by a response-schema validator, so a parser fix also repairs already-stored cases on read. |
| S2 | P2 | Sidebar cards have inconsistent spacing / heading weights; "Similar cases" not clearly clickable | CaseViewerPage `SidebarSection`. |

### 4.4 Landing page

| # | Sev | Issue |
|---|---|---|
| L1 | P2 | "How it works" icons ~48 px with one-word captions; low impact |
| L2 | P2 | Large dead space between hero and steps; no differentiators section; no footer content beyond legal links |

### 4.5 Cross-cutting

| # | Sev | Issue |
|---|---|---|
| X1 | P1 | No dark mode token set or toggle (only scattered `dark:` classes) |
| X2 | P1 | No design-token layer for spacing scale, type scale, shadows, z-index, semantic verification colours or event-type palette |
| X3 | P2 | Missing primitives: Drawer/SidePanel, Tabs wrapper, Toast wrapper, segmented control (Badge/Card/Tooltip/Skeleton/EmptyState/ErrorState exist) |
| X4 | P2 | `prefers-reduced-motion` not respected (framer-motion entrance animations everywhere) |
| X5 | P2 | "Ctrl K" is a search-field focus, not a command palette across pages / cases / events |
| X6 | P2 | `ChatPage.tsx` (1025 lines) and `CaseViewerPage.tsx` (772 lines) are monoliths — the redesign should split them into `features/chat/*` and `features/case/*` |

## 5. Audit limitations

- Backend not running at audit time → no live click-through yet. To be done before/while implementing
  (requires starting `backend` with its `.env`: Neon DB + Groq).
- Playwright is not installed → scripted before/after screenshots need it added as a devDependency
  (or screenshots taken manually).
- The working tree of `feature/temporal-evidence` has 62 modified + ~17 untracked files of uncommitted
  work, including `ChatPage.tsx`, `CaseViewerPage.tsx`, `Sidebar.tsx`, `api.ts`, `types/index.ts`
  — the files this redesign rewrites.

## 6. Corrections after implementation started

- **X4 was wrong:** `AppLayout` already wraps the app in `<MotionConfig reducedMotion="user">`, so framer-motion respects
  `prefers-reduced-motion`. Kept as is.
- **Found during work (not in the original list):**
  - `index.html` hard-coded `class="dark"` on `<html>`, so every `dark:` variant was active in the light theme (fixed in `5980ad0`).
  - `text-primary` (gold on white) measured **2.8 : 1**, failing WCAG AA for text; text uses a darker `--primary-ink` token now (≥ 4.5 : 1 in both themes).
  - The temporal graph endpoint is a GET with a side effect (extraction) — see TODO_BACKEND B1.
- **S1 confirmed** against stored rows (read-only query): two cases had Kanoon bench fragments; fixed on read by `985c632`.
- Resolution of every item is in `UI_CHANGES.md`.
