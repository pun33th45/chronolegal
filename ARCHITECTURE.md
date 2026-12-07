# ChronoLegal Architecture — Temporal & Evidence-Grounded QA

## End-to-end workflow

```mermaid
flowchart TD
    U[Upload judgment] --> P[Text extraction + LegalChunker]
    P --> N[NER, judgment date, metadata]
    P --> E[LegalBERT embeddings] --> C[(Chroma passages)]
    N --> PG[(PostgreSQL)]
    C --> X[Module A: event extraction<br/>stitched passages, triggers, dates, cues]
    X --> G[Temporal knowledge graph<br/>NetworkX, JSON file per case]
    Q[Question] --> R[Rewrite → dense + BM25 → RRF → cross-encoder]
    C --> R
    Q --> I{Temporal intent?}
    I -- yes --> TR[Module B: anchor resolution +<br/>happens-before reasoning on the graph]
    G --> TR
    TR --> EV[Event passages + computed analysis<br/>added to context as cited documents]
    R --> CTX[Context]
    EV --> CTX
    CTX --> GATE{Evidence gate:<br/>rerank ≥ 0.6 or graph evidence}
    GATE -- no --> INS[Insufficient-evidence answer]
    GATE -- yes --> LLM[LLM answer with citations]
    LLM --> V[Module C: claim extraction → NLI + key facts<br/>→ SUPPORTED / PARTIAL / UNSUPPORTED]
    V --> OUT[Verified answer + claim table + citations<br/>+ temporal analysis → UI, saved in messages.metadata]
```

## Module A — Legal event extraction & temporal knowledge graph (`backend/app/services/temporal/`)

| File | Responsibility |
|---|---|
| `temporal_expressions.py` | Dates in Indian judgment formats → normalised value **at its own precision** (day/month/year/range); two-digit years flagged; approximate qualifiers ("first week of August 1983"); relative/anaphoric cues ("thereafter", "on that date", "in pursuance of that order"); citation/statute years excluded |
| `sentences.py` | Abbreviation-aware sentence splitter (No., Art., Vs., J., initials, numbered paragraphs) |
| `event_extractor.py` | Stitches overlapping passages, finds legal action triggers (19 types), assigns each trigger its nearest date, adds generic dated events, resolves cue antecedents, scopes cited-precedent narratives, removes restatements, computes a transparent confidence (feature score). Every event: `event_id, event_type, event_description (verbatim), event_date, date_precision, temporal_expression, entities, source_document, source_passage {chunk_id, chunk_index, page, sentence}, confidence, narrative_scope, cue` |
| `relations.py` | Interval logic (BEFORE/AFTER/SIMULTANEOUS/INCLUDES/DURING/OVERLAP or *undetermined*), cue relations, contradiction detection (cue vs date, conflicting dates, cycles, procedural step after judgment) |
| `knowledge_graph.py` | NetworkX `MultiDiGraph`: event nodes, entity nodes, temporal edges (with basis + evidence), INVOLVES edges; node-link JSON |
| `store.py` | One JSON file per case under `TEMPORAL_DATA_DIR`; rebuilt when the extractor version changes; path-safe ids |

## Module B — Temporal reasoning (`temporal/reasoning.py`)

* `classify_intent`: SEQUENCE, BEFORE, AFTER, BETWEEN, ORDER (incl. yes/no), GAP, WHEN.
* `resolve_anchor`: event-type keywords (word-initial) + word overlap with the event's sentence;
  "first/initial" → earliest, "final/last" → latest; a date named in the phrase must be compatible.
* `_Order`: happens-before DiGraph from every determinable date comparison and every cue;
  SIMULTANEOUS cue pairs merged (an undated "order passed on that date" inherits the hearing's
  date as an *inferred* date, flagged). Answers by reachability.
* Gaps: exact days only when both dates are day-precise; otherwise min/max bounds with the reason.
* Output includes the contradictions touching the events used, the events excluded as cited
  precedents, and the passage ids (`evidence_chunk_ids`) behind the answer.

## Module C — Claim-level verification (`backend/app/services/verification/`)

1. `claims.py` — sentences/bullets → claims, `[n]`/`【n】` markers recorded as cited documents,
   questions/headings/meta statements skipped, "the judgment does not state…" kept but not scored.
2. `verifier.py` — candidate windows (1–3 sentences) from every retrieved passage → lexical
   pre-ranking → NLI cross-encoder (`nli.py`) → key-fact coverage (dates inside the claim's date,
   numbers, provisions, names) → status:
   * SUPPORTED: entailment ≥ 0.5 and all key facts present
   * PARTIALLY_SUPPORTED: entailed but a fact missing, or not entailed while most words/facts are
     present without contradiction
   * UNSUPPORTED: otherwise
   `support_score = 0.6·entailment + 0.25·fact coverage + 0.15·content coverage`; not a calibrated
   probability. `citation_correct` = a cited passage is among the passages that entail the claim.
3. `correct_answer` — removes UNSUPPORTED claims, marks PARTIAL ones, appends a note; if nothing
   survives, returns the insufficient-evidence answer. The draft is kept in the record.

## Integration points

| Where | What changed |
|---|---|
| `services/ai/rag_pipeline.py` | `PipelineFeatures` (graph / reasoning / verification switches); `_temporal_analysis`, `_add_temporal_evidence`, `_verify`; evidence gate also opens on graph evidence for temporal questions; stream emits `temporal`, `status: verifying`, `verification` |
| `api/v1/endpoints/chat.py` | saves the verified answer; `messages.metadata = {temporal, verification}` |
| `api/v1/endpoints/temporal.py`, `verification.py` | new routers `/temporal/*`, `/verify/` |
| `services/ai/document_processor.py` | graph built after indexing (best effort) |
| `api/v1/endpoints/cases.py` | graph file deleted with the case |
| `main.py` | NLI model warmed at startup |
| Frontend | Case Viewer "Events & Graph" tab (`features/temporal/*`), chat `VerificationPanel` and temporal card |

## Configuration (`app/core/config.py`)

`TEMPORAL_DATA_DIR`, `TEMPORAL_REASONING_ENABLED`, `TEMPORAL_MAX_EVIDENCE_PASSAGES`,
`CLAIM_VERIFICATION_ENABLED`, `VERIFIER_USE_NLI`, `VERIFIER_NLI_MODEL`, `VERIFIER_CORRECT_ANSWER`.
