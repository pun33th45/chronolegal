# API Documentation — new and changed endpoints

Base path `/api/v1`. All endpoints require `Authorization: Bearer <access token>` (same auth as the
rest of the API). Existing endpoints are documented in `docs/api/`.

## Temporal knowledge graph

### `GET /temporal/{case_id}/graph`
Builds (first call) or loads the judgment's event graph. 404 unknown case, 409 no indexed passages.

```json
{
  "schema_version": 1, "extractor_version": "rule-1.2", "case_id": "upload_…_054fdf15", "case_name": "Rudul Sah v. …",
  "events": [{
    "event_id": "E004", "event_type": "ACQUITTAL", "event_label": "Acquittal",
    "event_description": "Though the petitioner was acquitted by the Court of Sessions, Muzaffarpur, Bihar, on June 3, 1968 he",
    "event_date": "1968-06-03", "event_date_end": null, "date_precision": "day", "date_qualifier": null,
    "temporal_expression": "June 3, 1968", "trigger": "was acquitted",
    "entities": {"courts": ["Court of Sessions"], "parties": ["petitioner"], "persons": [], "organizations": [], "legal_provisions": []},
    "source_document": {"case_id": "…", "case_name": "…"},
    "source_passage": {"chunk_id": "…__chunk_9", "chunk_index": 9, "page_number": 2, "sentence": "…"},
    "confidence": 0.9, "confidence_basis": {"trigger": 0.55, "date_precision": 0.3, "trigger_date_proximity": 0.05, "scope_penalty": 0.0},
    "narrative_scope": "this_case", "cue": null, "extraction_method": "rule"
  }],
  "relations": [{"source": "E004", "target": "E006", "relation": "BEFORE", "basis": "date_comparison",
                 "cue": null, "evidence": "1968-06-03 (day) vs 1968-08-30 (day)", "confidence": 0.9}],
  "contradictions": [],
  "graph": {"nodes": [...], "edges": [...]},
  "stats": {"events": 18, "dated_events": 15, "day_precision_events": 13, "cited_case_events": 0,
            "relations": {"BEFORE": 15, "SIMULTANEOUS": 1, "AFTER": 1}, "entities": 12, "contradictions": 0}
}
```
`date_precision`: `day | month | year | range | unknown`. `relation`: `BEFORE | AFTER | SIMULTANEOUS | INCLUDES | DURING | OVERLAP`
(edges are a readable subset; reasoning derives the rest). `contradictions[].type`:
`RELATION_CONFLICT | DATE_CONFLICT | CYCLE | CHRONOLOGY_ANOMALY`.

### `GET /temporal/{case_id}/events`
`{case_id, case_name, events, contradictions, stats, extractor_version}`.

### `POST /temporal/{case_id}/extract`
Rebuilds the graph from the indexed passages; returns the graph document.

### `POST /temporal/{case_id}/query`
Body `{"question": "How long was it between the acquittal and the release?"}` (3–1000 chars).
Deterministic graph reasoning, no LLM.

```json
{
  "intent": {"kind": "GAP", "anchors": ["acquittal", "release"], "asserted_relation": null},
  "status": "answered",
  "anchors": [{"phrase": "acquittal", "event_id": "E004", "score": 0.55, "event_label": "Acquittal", "event_date": "1968-06-03"}, …],
  "events": [ {event summary with chunk_id, sentence, inferred_date?, inference_note?}, … ],
  "undetermined": [], "relation": null,
  "gap": {"computable": true, "exact": true, "days": 5248, "breakdown": {"years": 14, "months": 4, "days": 13}, "from": "1968-06-03", "to": "1982-10-16"},
  "excluded_cited_events": 0, "contradictions": [], "explanation": "From Acquittal (1968-06-03) to Release (1982-10-16): 5248 days …",
  "evidence_chunk_ids": ["…__chunk_9"]
}
```
`status`: `answered | answered_with_conflicts | answered_empty | undetermined | insufficient_dates | anchor_not_found | no_events | not_temporal`.
For imprecise dates `gap` is `{"exact": false, "min_days": …, "max_days": …, "reason": …}`.

## Claim verification

### `POST /verify/`
```json
{"answer": "The petitioner was released on October 16, 1985 [1].",
 "passages": [{"doc_number": 1, "text": "…released from the jail on October 16, 1982…", "case_id": "…", "chunk_id": "…__chunk_9"}],
 "correct": true, "use_nli": true}
```
Response (one entry per claim):
```json
{"claims": [{"claim_id": "C1", "claim": "The petitioner was released on October 16, 1985.",
   "verification_status": "UNSUPPORTED", "supporting_passage": null, "closest_passage": "…October 16, 1982…",
   "document_reference": {"doc_number": 1, "case_id": "…", "case_name": "", "chunk_id": "…__chunk_9"},
   "confidence": 0.85, "support_score": 0.15,
   "scores": {"entailment": 0.001, "contradiction": 0.993, "max_contradiction": 0.994, "fact_coverage": 0.0, "content_coverage": 1.0},
   "missing_facts": ["date 'October 16, 1985'"], "contradicted": true, "cited_documents": [1], "invalid_citations": [],
   "supporting_documents": [], "citation_correct": false, "method": "nli"}],
 "skipped_statements": [], "summary": {"total_claims": 1, "supported": 0, "partially_supported": 0, "unsupported": 1,
   "support_rate": 0.0, "citation_correctness": 0.0, "method": "nli", "model": "cross-encoder/nli-deberta-v3-small", …},
 "original_answer": "…", "verified_answer": "The retrieved passages do not establish …", "corrected": true}
```

## Changed endpoints

### `POST /chat/stream` (SSE)
New event types, in this order around the existing ones:
`status(understanding|retrieving|reranking)` → `citation` → **`temporal`** (temporal questions only;
`{"type":"temporal","temporal":{…same as /temporal/query…}}`) → `status(generating)` → `text…` →
**`status(verifying)`** → **`verification`** (`{"type":"verification","verification":{…same as /verify…}}`) → `done`.
The saved assistant message contains the **verified** answer.

### `POST /chat/`
`ChatResponse` gains `temporal` and `verification` (nullable); `answer` is the verified answer.

### `GET /chat/conversations/{id}`
Each message gains `analysis: {"temporal": …, "verification": …} | null` (from `messages.metadata`).
