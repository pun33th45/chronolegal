# Temporal data validation and case knowledge graph

Date: 9 December 2026. Test case: *Rudul Sah v. State of Bihar and Another* (Supreme Court of India, 1 August 1983), a user upload of 51 indexed passages.

This report covers the corrections made to the timeline data, the separate case knowledge graph, the questions it answers, and the test results. Everything is rule-based. Nothing here has been reviewed by a lawyer. The temporal engine is **not validated** (see "Limitations").

---

## 1. Why the timeline looked wrong, and what was changed

| Reported symptom | Cause found | Change |
|---|---|---|
| Axis starts at 1968, but there is an event on 25 Mar 1967 | The 1967 event was drawn, but the axis domain ran exactly from the first to the last event. Year labels were placed only on multiples of the tick step (ceil-aligned), so the first label was 1968. | The domain is padded to whole calendar years (1 Jan 1967 to 31 Dec 1983; whole months for cases shorter than 2 years). Year ticks are counted from the case's first year. The last year is always labelled: when it is too close to the previous label, it replaces that label (never the first). |
| Axis ends at 1982, but the judgment is dated 1 Aug 1983 | Same cause: the 1983 event was drawn but not labelled. | Same fix. Tested at 300, 600, 900 and 1400 px: 1967 and 1983 are labelled every time. |
| Acquittal appears both dated and undated | **Real duplicate in the data.** Passages 9 and 10 overlap. Passage 10 repeats "…released … more than 14 years after he was acquitted", and the extractor read "after he was acquitted" as a second, undated acquittal. | The extractor (rule-1.3) treats "after/since he/she/they/it … was/had been …" as a back-reference to an event already stated, not a new event. The case now has 18 events and one acquittal (E004, 3 June 1968, passage 9). |
| Other duplicates or inconsistencies | No other duplicates of the same type and day (tested). | — |

### A discrepancy found in the source, kept in the data but not surfaced

The judgment and a document it quotes give two different events for the acquittal:

- The Court's own narrative (passage 9) says: "acquitted by the Court of Sessions, Muzaffarpur, Bihar, on June 3, 1968".
- The jailor's affidavit, quoted by the Court (passages 15–16), says that "on 30.8.68 the learned Judge passed the following order: The accused is acquitted but he should be detained in prison till further order…".

These may be the same proceeding reported differently, or two orders. Nothing in the text settles it, so **no date was changed**. Both events are kept:
- E004: Acquittal, 3 June 1968, Court of Sessions;
- E012: Order passed, 30 Aug 1968, Additional Sessions Judge.

Each event links to its own passage.

**Correction (2026-12-10, pre-release audit P1-14):** the data keeps both dates, but the conflict is **not shown anywhere in the UI**: the graph reports no contradiction, it adds a computed edge "Acquittal → Order: precedes", and "What changed" reports the gap as "88 days" (§4). Since the order's own text reads "The accused is acquitted but …", the two may be one act, so presenting them as a sequence overstates what is known. Flagging this as a possible date conflict and suppressing the computed precedence edge is being done in the current remediation.

### Other date observations (not changed)

- **E011 "received on 25.3.67"** and the other affidavit dates (10.5.74, 18.2.77, 21.2.77) are written with two-digit years. The century is inferred and the UI says so.
- **These dates come from the jailor's affidavit, as the Court quotes it.** They are a party's statements, not findings of the Court. The graph does not yet mark them as "asserted by", and the edge details label them "Stated in the judgment" at confidence 0.9, although the Court calls part of that account "an afterthought" (audit P1-15; being fixed in the current remediation). See Limitations.
- **E017 "the first week of August 1983"** is the date the Court adjourned the hearing to ("we adjourned it to the first week of August 1983"). It overlaps the judgment date (1 Aug 1983), so their order cannot be determined. Chronology and proceedings answers now say this instead of listing E017 after the judgment without comment.
- **E003 "petition … of 1982"** has only a year, so its order against 14 Oct, 16 Oct and 22 Nov 1982 is likewise marked as undeterminable.
- **E018 (14 Oct 1982)** is the Law Department's direction to release. It is an executive act, not a court order, so no court is attributed to it, and the "which court" answer says it "names Government of Bihar, not a court".
- **E002 "Arrest / custody"** comes from the headnote's summary of the detention and has no date.

## 2. Timeline interaction

All of these are in the existing **Timeline** view, which is otherwise unchanged:

- **Grouped events open as a list.** Clicking a group always opens a list. Each event shows:
  - title and date;
  - how certain the date is (Exact date / Approximate date / Month only / Year only / Date range / placed by the judgment's wording / No stated date; two-digit years flagged);
  - category and confidence %;
  - the description;
  - **Details**, which opens the event drawer;
  - **Source passage**, which opens the judgment at that passage.

  When the grouped events are on different dates, **Zoom to these** is offered.
- **Approximate dates** get a dotted ring on the marker. Month-only, year-only and range dates are drawn as bars. Undated events stay in the "Without a stated date" tray. The key below the timeline explains each mark.
- The hover card also shows date certainty, category and confidence.

## 3. The case knowledge graph (new "Case graph" view)

The Events tab now has four views: Timeline, Graph (the event-relation graph, unchanged), Table, and **Case graph**. The case graph is built by `backend/app/services/temporal/case_graph.py` and stored inside the temporal graph document (schema version 2). Older stored graphs are rebuilt automatically.

### Nodes (Rudul Sah: 31)

| Type | Source | Rudul Sah |
|---|---|---|
| Case | This judgment; later cases from the citator note; cases cited in the body | Rudul Sah v. State of Bihar and Another, plus 2 later cases |
| Court | Header (deciding court); courts named as acting in an order's sentence | Supreme Court of India, Court of Sessions, Additional Sessions Judge |
| Judge | BENCH header | Chandrachud, Y.V. (Chief Justice); Sen, Amarendra Nath; Misra Rangnath |
| Party | PETITIONER / RESPONDENT header | Rudul Sah; State of Bihar and Another |
| Order / decision | Extracted events of type order, acquittal, conviction, notice or judgment | 6 |
| Event | Other extracted events (hearings, filings, letters, release …) | 12 |
| Provision | "(Under Article 32 …)" and provisions the body discusses most | Article 32 (filed under), Article 21 |

### Edges (Rudul Sah: 34), all directed and labelled

| Edge type | Count | Basis |
|---|---|---|
| COURT_DECIDED_CASE | 1 | document header |
| PARTY_INVOLVED_IN_CASE ("petitioner in" / "respondent in") | 2 | document header |
| JUDGE_PARTICIPATED_IN | 3 | document header |
| JUDGE_AUTHORED_OPINION ("wrote the judgment of the Court") | 1 | stated in text |
| COURT_ISSUED_ORDER | 5 | 4 stated in the order's sentence; 1 from the header (the judgment itself) |
| COURT_HELD_HEARING | 1 | stated in text ("we adjourned") |
| EVENT_PRECEDES_EVENT | 16 | 15 computed from dates, 1 stated |
| EVENT_SAME_TIME_AS | 1 | stated ("on that date") |
| CASE_REFERENCES_CASE | 2 | editorial citator note (later case → this case) |
| CASE_INVOKES_PROVISION | 2 | stated in text |

Edge types the code also produces when the text supports them, but which do not occur in Rudul Sah: EVENT_DURING, EVENT_MENTIONS_PROVISION, CASE_REFERENCES_CASE stated in the body, and JUDGE_AUTHORED_OPINION for dissenting or separate opinions.

### Evidence and honesty rules

- **Every edge carries evidence:** the quoted passage text, the passage number and the page. Clicking an edge shows the quote and how it was established ("Stated in the judgment", "Computed from the stated dates", "From the judgment's header", or "Editorial citator note in the report — not part of the judgment's reasoning"), with a link to the passage. In Rudul Sah, 0 of 34 edges lack evidence (checked in the container). However, 18 evidence quotes span two passages while linking only the first, and the test that checks this compares only the first 25 characters of each quote with its passage (audit P2-21), so "the quote is in its passage" is guaranteed only for the start of each quote.
- **A court is linked to an order only when the order's own sentence names it as acting.**
  - "we" / "this Court" → the deciding court named in the header, labelled "(this bench)".
  - "the learned Judge" → the single judge named earlier in the same sentence, with a note saying so.
  - "We" inside a separate or dissenting opinion is not attributed to the Court.
- **Citations keep their direction.** "Cases cited by this judgment" (found in the body) are kept separate from "later cases that cite this judgment" (the CITATOR INFO header, which is editorial). Rudul Sah cites no case in its body; the graph's notes say so.
- **Opinions:** "Judgment of the Court was delivered by …" gives the author. Dissenting, concurring and separate-opinion markers split the text. Rudul Sah has a single opinion, and the note says so.
- The view filters by node type and by year; undated orders and events stay visible. It supports pan, Ctrl+scroll zoom, Fit, keyboard selection (Tab, then Enter), and a node's list of relationships. An empty state appears when no graph has been built yet.

## 4. Questions the graph answers (Rudul Sah, real data, in the rebuilt container)

| Question | How it is answered | Result on Rudul Sah |
|---|---|---|
| What happened before the final judgment? | Chronology engine (BEFORE) | 14 events from 25 Mar 1967 to the hearing of 26 Apr 1983, each with its passage. E017 (August 1983) is "undetermined: dates overlap at the stated precision". |
| What happened after the acquittal? | Chronology engine (AFTER) | 14 events from 30 Aug 1968 to the August 1983 listing, each with its passage. |
| Which court issued the order? | Case graph: one answer per order, none chosen arbitrarily | E004 Court of Sessions; E012 Additional Sessions Judge ("the learned Judge", explained); E007 and E009 Supreme Court of India (this bench). E018 is explained as "names Government of Bihar, not a court". **Known error (audit P0-2, P1-16):** "Which court issued the order of release?" and "Who directed the release of the petitioner?" answer "Supreme Court of India (this bench)", but passage 27 says the Law Department directed the release; "Which court decided the case?" lists several courts instead of the header court. Being fixed in the current remediation. |
| What was the sequence of proceedings? | Chronology restricted to proceedings (filings, hearings, orders, affidavits, decisions) | 11 proceedings in date order, with courts where stated. Two are marked as not orderable at their stated precision ("of 1982"; "the first week of August 1983"). 6 non-proceeding events are counted as left out. |
| Which earlier cases were cited? | Case graph references | None found in the body ("does not prove no case is cited"). Shown separately: 2 later cases from the citator note (1986 SC 494, followed; 1987 SC 1086, referred to). |
| What changed between two decisions? | Consecutive dated decisions, and the dated events between each pair | 4 decisions, 3 segments: acquittal → order of 30.8.68 (88 days; **caution:** these may be two accounts of one act, and the date conflict is not flagged, see §1 correction); → Law Department direction of 14.10.82 (4 events between); → judgment of 1.8.83 (5 events between). **It says it does not compare what the decisions held.** |

All answers list passage numbers. The UI shows a "View source passage" link for each event.

## 5. Test results (actual runs, 9 December 2026)

| Check | Result |
|---|---|
| Backend unit suite (`pytest tests/unit`) | **1190 passed**, 18 skipped |
| New backend tests (`test_temporal_case_graph.py`, on the 51 real Rudul passages plus small synthetic texts for separate opinions and body citations) | 30 tests, all passing: one acquittal; date range 1967–1983; no duplicates; quoted text present in its passage (first 25 characters only; see §3); header relations; author and single opinion; court only where the sentence says so; "this bench" named from the header; judgment linked to the header court; precedence edges point forward in time; citation direction; Article 32 filed under; every edge's evidence starts in its passage (only the first 25 characters are checked; 18 quotes span two passages); separate opinions not attributed to the Court; the six questions; month/year-only dates marked as not orderable |
| Frontend type check (`tsc --noEmit`) | clean |
| Frontend tests (`vitest run src`) | **381 passed** in 53 files |
| New frontend tests | `TemporalKG.integration.test.tsx` (19): axis covers 1967 and 1983 at 4 widths; group list shows certainty, category, confidence, Details and Source passage; approximate marker; 31 nodes and 34 edges with all 7 node types; edge details show basis, quote and passage link; header and citator edges labelled; node details and filters; notes and empty state; the change, cited and orders answers. `GraphExplorer.integration.test.tsx`: Case graph view opened from the URL; the six questions offered in the Events tab. |
| ESLint (temporal feature) | clean |
| Docker rebuild (`START_CHRONOLEGAL.bat rebuild`, port 8180) | All launcher checks OK: containers healthy; website and `/health` OK; database migration 0003; Redis; vector index 1362 passages. The served bundle contains the Case graph view and a separate `KnowledgeGraphView` chunk. |
| In-container rebuild of the Rudul Sah graph from Chroma | extractor rule-1.3, schema 2: 18 events, 1 acquittal, dates 1967-03-25 to 1983-08-01, 31 nodes, 34 edges, 0 edges without evidence. All six questions answered as in section 4. |
| Through HTTP | `/api/v1/temporal/{case}/graph` returns 401 without sign-in. A throwaway test account gets 404 for this judgment because uploads are owner-only. **A signed-in click-through of the Case graph view on your own account has not been done yet.** |
| Public `/health` through Tailscale Funnel | 200 |

### Extraction accuracy after the extractor change

| Set | Before (rule-1.2) | After (rule-1.3) |
|---|---|---|
| Development set: lenient event F1 | 0.935 | **0.947** (one false positive removed, likely the Rudul duplicate; Rudul is in the development set, so this is in-sample) |
| Development set: relation accuracy and QA | 0.849 / 0.850 | unchanged |
| Held-out judgment | Recorded: 0.308 F1, relations 1/6 | The held-out judgment is not in the current index. On a re-chunked copy, 1.2 and 1.3 give identical output (F1 0.200, relations 0/6, QA 0.5). This is **not comparable** to the recorded figures. |

The extractor change does not affect the held-out result, and the held-out result is still poor. The recorded held-out figures (event F1 0.308, relation accuracy 1/6, QA 0.5; Hussainara only, n = 6; `benchmark_results/research_2026-12-01_final/RESULTS.md`) have **not been re-evaluated** with the rule-1.3 extractor or the case graph, so **no improvement may be claimed**.

## 6. Limitations (only some of these are stated in the UI)

- **Not validated.** Held-out relation accuracy is 1/6 and lenient event F1 is 0.308. In-domain figures do not carry over. Nothing has been reviewed by a lawyer.
- **The graph is rule-based and covers one judgment at a time.**
  - Case-to-case edges come only from body citations the rules recognise, and from the citator note.
  - It is not a corpus-wide citation graph.
  - Later cases appear only as their citation strings, not as linked judgments.
- **Statements are not attributed to who made them.** Dates from the jailor's affidavit are shown as events, the same way as the Court's own findings, and the edge details label them "Stated in the judgment" (being fixed in the current remediation).
- **The acquittal date conflict is not surfaced** (3 June 1968 vs the affidavit's order of 30.8.68); the UI shows them as a sequence 88 days apart (see §1; being fixed).
- **Court-attribution answers can be wrong:** release-order and "which court decided" questions credit the wrong court (see §4; being fixed). Keep them out of the demo until fixed.
- **Evidence quotes can span two passages;** the test checks only the first 25 characters of each quote.
- **Opinion detection relies on explicit markers** ("delivered by", "dissenting", "I have had the advantage…"). An unmarked separate opinion would be missed.
- **Court attribution reads one sentence at a time.**
  - A court named only in an earlier sentence is not attributed. The answer says "does not name a court" rather than guessing.
  - The deciding court comes from the report header; for JUDIS judgments that is the page banner "SUPREME COURT OF INDIA".
- **"What changed" compares dates and intervening events, not legal reasoning or holdings.** Its "decisions" include executive directions typed as orders (E018), which are shown without a court.
- **Undated orders (E007, E009) are not placed on the axis.** E009 is placed by "on that date"; E007 stays in the undated tray.

## 7. Demo path (on 8180)

1. Open Rudul Sah, then the **Events & Graph** tab, in the Timeline view. The axis now runs 1967 to 1983. Click the 1982–83 group: each event shows its date certainty, confidence and a Source passage link.
2. Switch to **Case graph**.
   - Click the arrow Court of Sessions → Acquittal: "Stated in the judgment", with the quote and a link to passage 9.
   - Click 1986 SC 494 → this case: "Editorial citator note".
   - Turn off Judges, or set the years to 1983.
3. Ask:
   - "Which court issued the order?" (four orders, plus one explained as not a court). Do not ask about the order **of release** or "which court decided the case" until the attribution fix lands (§4);
   - "What was the sequence of proceedings?" (August 1983 marked as not orderable);
   - "Which earlier cases were cited?" (none in the body; later citing cases shown separately).

## 8. Files

**Backend**
- `app/services/temporal/case_graph.py` (new)
- `graph_questions.py`: proceedings and change answers, deciding court for "we", header judgment, `mark_unordered`
- `event_extractor.py` (rule-1.3)
- `knowledge_graph.py` (schema 2)
- `store.py`
- `tests/unit/test_temporal_case_graph.py` and `tests/unit/fixtures/rudul_sah_1983_passages.json` (new)

**Frontend**
- `features/temporal/KnowledgeGraphView.tsx` (new)
- `TimelineView.tsx`, `timelineModel.ts`, `eventModel.ts`, `EventsPanel.tsx`, `TemporalAnswerView.tsx`
- `types/index.ts`
- `TemporalKG.integration.test.tsx` (new)
- Fixtures regenerated from backend output

Status update (2026-12-10): this work was committed and pushed to `main` in `1ee3bf1` (2026-12-09). Environment files and retrieval flags are unchanged.
