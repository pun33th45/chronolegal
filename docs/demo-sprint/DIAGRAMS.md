# ChronoLegal diagrams (as implemented, 2026-12-04)

These describe the code as it is today. PNG exports are in `diagrams/`.

## 1. System architecture

```mermaid
flowchart TB
  UI["<b>Browser: React 19 + TypeScript</b><br/>Dashboard · Library · Research Chat · Search · Compare · Upload<br/>Case Viewer: Judgment · Entities · Timeline · Events &amp; Graph · Summary<br/>Analytics · Benchmarks"]
  API["<b>FastAPI backend (Python, async)</b><br/>Ingestion: extract · chunk · NER · embed<br/>RAG pipeline: rewrite · hybrid retrieval · rerank · evidence gate · answer<br/>Temporal module: event extraction · knowledge graph · reasoning<br/>Claim verifier: NLI + key-fact checks<br/>Case services: summary · timeline · compare · search · analytics · auth"]
  M["<b>Local models (CPU)</b><br/>LegalBERT embeddings (768-d)<br/>Cross-encoder reranker<br/>NLI model (DeBERTa-v3-small)"]
  ST[("<b>Storage</b><br/>PostgreSQL: users · cases · passages · conversations<br/>ChromaDB (embedded): passage vectors<br/>Disk: uploads · event graphs<br/>Redis (optional): cache · token denylist")]
  LLM["<b>Groq API</b><br/>openai/gpt-oss-20b<br/>answers · rewrite · NER ·<br/>summary · timeline · compare"]
  UI -->|"HTTPS: JSON + streamed answers (SSE)"| API
  API --> M
  API --> ST
  API --> LLM
```

## 2. Question answering (retrieval, generation and verification)

```mermaid
flowchart TD
  Q["User question<br/>(+ earlier turns of the conversation)"] --> RW["Query rewrite (LLM)<br/>resolves follow-ups; deterministic fallback"]
  RW --> D["Dense search<br/>LegalBERT → Chroma"]
  RW --> B["BM25 keyword search"]
  D --> F["Reciprocal Rank Fusion"]
  B --> F
  F --> R["Cross-encoder rerank<br/>(top 5 passages)"]
  R --> G{"Evidence gate<br/>best score ≥ 0.6?"}
  G -- no --> X["Refuse:<br/>'corpus does not contain sufficient evidence'"]
  G -- yes --> T["Temporal analysis<br/>(if the question is about time)"]
  T --> L["LLM answer from numbered passages<br/>with [n] citations"]
  L --> V["Claim-level verification"]
  V --> A["Verified answer streamed to the UI<br/>citations · evidence check · temporal panel"]
```

## 3. Temporal reasoning

```mermaid
flowchart TD
  J["Judgment passages"] --> E["Rule-based event extraction (rule-1.2)<br/>~15 legal event types: filing, arrest, acquittal,<br/>order, hearing, release, judgment …"]
  E --> DT["Date normalisation at stated precision<br/>day / month / year / unknown<br/>e.g. '10.5.74' → 1974-05-10"]
  E --> SRC["Source sentence + passage id<br/>kept for every event"]
  DT --> G["Temporal knowledge graph (NetworkX)"]
  SRC --> G
  G --> QC["Question classifier<br/>WHEN · BEFORE · AFTER · BETWEEN ·<br/>ORDER · GAP · SEQUENCE"]
  QC --> AN["Anchor matching<br/>question words → events"]
  AN --> RS["Deterministic reasoning<br/>order from dates and cue words;<br/>exact day gaps only for day-precise dates"]
  RS --> OUT["Answer + evidence events<br/>status: answered / anchor not found /<br/>insufficient dates / contradiction …"]
  OUT --> UIQ["Events & Graph tab (no LLM)"]
  OUT --> CHAT["Research Chat: result and passages<br/>added to the LLM prompt"]
```

## 4. Temporal knowledge graph (structure)

```mermaid
flowchart LR
  E1["E004 Acquittal<br/>1968-06-03 (day)"] -- BEFORE --> E2["E013 Order passed<br/>1968-08-30 (day)"]
  E2 -- BEFORE --> E3["E014 Communication (letter)<br/>1974-05-10 (day)"]
  E3 -- BEFORE --> E4["E005 Release<br/>1982-10-16 (day)"]
  E4 -- BEFORE --> E5["E001 Judgment delivered<br/>1983-08-01 (day)"]
  Y["A year-precision event: 1982<br/>(illustrative)"] -. INCLUDES .-> E4
  S1["Sentence: 'acquitted … on June 3, 1968'"] -. source .-> E1
  S2["Sentence: 'released from the jail on October 16, 1982'"] -. source .-> E4
```

Node: an event with a type, a date at its stated precision, a verbatim
description and the passage it came from. Edge: BEFORE, AFTER, SIMULTANEOUS,
INCLUDES or OVERLAP. Each edge comes from dates or from the judgment's
ordering words, and contradictions are flagged. Example from *Rudul Sah v.
State of Bihar*: GAP(acquittal, release) = 5,248 days (14 y, 4 m, 13 d).

## 5. Claim-level verification

```mermaid
flowchart TD
  A["Generated answer"] --> S["Split into claims<br/>(sentences / list items; headings and<br/>meta sentences skipped)"]
  S --> C["For each claim"]
  C --> N["NLI: does any cited / retrieved passage<br/>entail the claim? (nli-deberta-v3-small)"]
  C --> K["Key facts: dates, numbers, provisions,<br/>names must appear in the evidence"]
  N --> L{"Label"}
  K --> L
  L -- entailed + facts present --> SUP["SUPPORTED"]
  L -- partly --> PAR["PARTIALLY SUPPORTED<br/>(marked in the answer)"]
  L -- not entailed / contradicted --> UNS["UNSUPPORTED<br/>(removed from the answer)"]
  SUP --> CC["Citation correctness:<br/>does the cited passage support it?"]
  PAR --> CC
  CC --> OUT["Verified answer + summary<br/>support rate · citation correctness ·<br/>original draft kept"]
  UNS --> OUT
  OUT --> R{"Anything left?"}
  R -- no --> REF["Refuse instead of answering"]
```

## 6. Deployment (as configured in the repository)

```mermaid
flowchart LR
  U["User's browser"] --> FE["Frontend: static React build<br/>(Vercel / any static host)"]
  U --> BE["Backend: FastAPI on Render<br/>(render.yaml: 'standard' plan, Singapore,<br/>1 worker, 1 GB persistent disk)"]
  BE --> DISK[("Persistent disk /var/data<br/>embedded Chroma index · uploads")]
  BE --> NEON[("Neon PostgreSQL<br/>(TLS)")]
  BE --> GROQ["Groq API (LLM)"]
  BE -.-> REDIS[("Redis: optional, not configured;<br/>in-memory fallback")]
  subgraph Local["Local alternative"]
    DC["docker-compose.deploy.yml:<br/>backend + Redis + nginx (one origin)"]
  end
```

Deployment status: this diagram shows the configuration in `render.yaml` and
`docker-compose.deploy.yml`. A live production deployment was not checked
during the demo sprint. `render.yaml` still needs `DATABASE_URL` and
`DATABASE_SSL` set in the Render dashboard (see the Stage B plan).
