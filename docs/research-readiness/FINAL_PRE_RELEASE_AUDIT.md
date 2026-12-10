# ChronoLegal: final pre-release audit

**Scope and conditions**
- **Dates:** audit run 2026-12-09, written up 2026-12-10.
- **Code audited:** `main` at `1ee3bf1`, which is the same as `origin/main`.
- **Audit only:** no application code, configuration, data or Git state was changed. The only file written is this report.
- **Not touched:** `.env` and `.env.neon` were not opened. Every secret-like value below is redacted.

**How the audit was done**
- Five independent read-only reviews:
  1. security and backend;
  2. the retrieval and answer pipeline (RAG) and claim verification;
  3. the temporal subsystem;
  4. the frontend;
  5. the repo, Docker, CI and documentation.
- My own checks:
  - full test suites;
  - the GitHub CI run;
  - a live smoke test of the running Docker stack;
  - hashes of the frozen benchmark files;
  - independent reproduction of the most serious findings.

Every finding is marked either **CONFIRMED** (reproduced, or the code shows it beyond doubt) or **SUSPECTED** (likely, but not reproduced).

---

## Tests and checks actually run

| Check | Result |
|---|---|
| Backend `pytest tests` (local, Python 3.13) | **1201 passed, 58 skipped, 0 failed** |
| Skipped backend tests, by reason | 39 need a disposable test database (`CHRONOLEGAL_TEST_DATABASE`); 18 need bash; 1 needs `pg_dump`. **These were not run.** |
| Backend temporal tests (`test_temporal_*`) | 122 passed |
| RAG and verifier tests (`test_claim_verification`, `test_derived_claims_and_citations`, `test_rag_pipeline`) | 53 passed |
| Frontend `vitest run src` | **389 passed, 0 failed, 0 skipped** (54 files) |
| Frontend `tsc --noEmit` and `eslint --max-warnings=0` | 0 errors, 0 warnings |
| `import app.main`; `pip check` | Both pass |
| GitHub CI on `1ee3bf1` (run 48342018690) | **Failed.** Frontend, the Docker build and the Docker runtime smoke test passed. The Backend job failed at its **black** formatting step, so its tests never ran in CI. The **Compose production smoke test** failed at the frontend image build. |
| Frozen held-out files (78 questions) | sha256 of all 4 files matches `FREEZE.json`: **unchanged** |
| Live Docker stack (127.0.0.1:8180) | 3/3 containers healthy, 0 restarts. Memory: backend 1.19 GiB, web 16 MiB, redis 14 MiB. |
| Live API smoke test (throwaway non-admin account) | `/health` 200 (≈20 ms) · login 200 · `/auth/me` 200 · cases 200 (**0 visible**) · random case id → 404 · `/chat/` 200, a correct refusal in 9.3 s (the account can see no judgments) · benchmarks without a token → 401; as non-admin → 403 |
| Endpoints that query the database (live) | Median 300–460 ms per call (`/cases/count`, `/chat/conversations`). `/auth/me` median 34 ms, with a cold outlier of 1.2 s. |
| Offline verifier probes (NLI model from the local cache, no network) | Results quoted in the RAG findings below |
| Offline temporal probes (Rudul Sah fixture passages) | The rebuilt graph (18 events, 31 nodes, 34 edges) matches the committed fixture. I reproduced P0-2 independently. |

**Not tested in this audit:**
- **Not exercised:**
  - double-click launch of `START_CHRONOLEGAL.bat`;
  - Docker restart recovery and shutdown;
  - laptop reboot;
  - Groq quota exhaustion;
  - internet loss.

  The launcher's code was reviewed, and CI's runtime smoke test, which includes a restart, passed.
- **Not clicked through in a browser:** any page while signed in as the owner or an admin. The test account is not an admin and sees no judgments.
- **Not run:** the database integration tests.

---

## P0: Critical

### P0-1 · CONFIRMED · Private data published in the public GitHub repo
- **Component:** commit `1ee3bf1`, pushed to public `origin/main` on 2026-12-09.
- **Problem:** the commit includes three files that should have stayed private:
  - `docs/project-stage-1/ChronoLegal_Stage_I_Chapters_1_2.docx` and `.pdf`, which contain student names, each with a 10-character hall-ticket or ID number;
  - `docs/HANDOFF_CONTEXT.md`, which contains real user UUIDs (`PUBLIC_UPLOADER_IDS`) and a local Windows path;
  - `docs/demo-sprint/ENDORSER_BRIEFING.md`, which was still waiting for your decision.
- **Evidence:** `git ls-tree origin/main` lists all of these files. `PROJECT_COMPLETION_STATUS.md:85-95` explicitly says to *exclude* them.
- **Cause:** I staged these files in the previous session's push. I checked the files for secrets but did not check them against the project's own exclusion list. This was my error.
- **Impact:**
  - personal data of students who never agreed to publication;
  - account identifiers.

  Both are publicly visible and may already be cached or indexed.
- **Recommended fix (your decision):**
  1. Remove the files from `main` in a new commit; they stay on your local disk.
  2. History still contains them. Removing them completely needs a history rewrite and force push (for example `git filter-repo`), which changes commit hashes for anyone who has cloned the repo.
  3. Alternatively, make the repository private temporarily.
  4. Ask GitHub support to purge cached views if needed.

### P0-2 · CONFIRMED · The temporal QA says the Supreme Court ordered Rudul Sah's release; the judgment says the Bihar Law Department did
- **Component:** `backend/app/services/temporal/graph_questions.py:235-305` (`answer_court`), and anchor matching in `reasoning.py:184-196`.
- **Reproduced:**
  - **"Which court issued the order of release?"** returns *"The source sentence names the court acting in 1 event(s): Supreme Court of India (this bench)."*
  - **"Who directed the release of the petitioner?"** returns the same answer.
- **Why it is wrong:**
  - The anchor matched E009, "We passed a specific order on that date … the release of the petitioner cannot be the end of the matter".
  - Passage 27 states that "the Law Department … directed that the petitioner should be released" (14 Oct 1982), and the judgment says the release relief "became infructuous".
  - The anchor matches on words anywhere in the sentence, not on the event's own clause.
- **Impact:** a false legal attribution is presented as a finding. These are exactly the questions a judge is likely to ask in a demo.
- **Fix:**
  - Match the anchor against the event's own clause or trigger object only.
  - Report an executive act (E018) as "an executive direction, not a court order".
  - Refuse when the match comes only from words outside the clause.
  - **Until it is fixed, keep these questions out of the demo script.**

### P0-3 · CONFIRMED (offline verifier probe) · A dissent or a counsel's argument can be presented as the Court's holding and still pass verification
- **Component:**
  - Chunk metadata has no opinion field (`chunker.py:141-147`).
  - The system prompt (`prompt_templates.py:8-59`) has no rule about opinions.
  - `verifier.py:231` keeps PARTIAL claims on word overlap alone.
- **Reproduced against the real NLI model:**
  - **Dissent:** passage "Khanna J. (dissenting): …the State has got no power to deprive a person of his life or liberty without the authority of law"; claim "The Court held that the State has no power…". Result: **SUPPORTED, entailment 0.996**.
  - **Counsel's argument:** passage "Learned counsel for the State contended that the detention was justified…"; claim "The Court held that the detention was justified". Result: **PARTIALLY_SUPPORTED, entailment 0.015**. The claim is **kept** in the answer.
- **Impact:** a minority view, or one party's argument, is shown as the binding holding, which is an incorrect legal conclusion. ADM Jabalpur is the classic example.
- **Limit of the evidence:** this was shown on the verifier. A full end-to-end chat answer making this error was not reproduced, because that would need Groq calls and a multi-opinion judgment in the corpus.
- **Fix:**
  - Tag each chunk with its opinion type and author. The detector already exists in `case_graph.py:146-159`.
  - Add a prompt rule about opinions.
  - Require "held" claims to be entailed by a passage that is neither a dissent nor a submission.
  - Drop PARTIAL claims with entailment below about 0.2.

---

## P1: High

### Demo and deployment reliability

| ID | Status | Component | Problem and evidence | Impact | Fix |
|---|---|---|---|---|---|
| P1-1 | CONFIRMED | `docker-compose.deploy.yml:84` (`TRUSTED_PROXY_HOPS: "1"`), `nginx-app.conf:30`, `rate_limit.py:106-122` | Every public request reaches the backend as `172.18.0.1` (the Docker gateway; seen in the nginx logs, `X-Forwarded-For` empty). The IP-keyed limits therefore apply to all users combined: login 10/min, register 5/min, refresh 20/min. | Ten judges signing in during the same minute, or one person mistyping a password repeatedly, causes HTTP 429 for everyone. | Trust Tailscale's `X-Forwarded-For` (2 hops for Funnel traffic), or key login limits by IP + email, or raise the auth limits for the demo. |
| P1-2 | CONFIRMED | `scripts/demo/healthcheck.sh:18,51`, `DEMO_RUNBOOK.md:24-33,91`, `DOCKER_SETUP.md:5,15`, `START_CHRONOLEGAL.bat:122-123` | All of these assume port 8080. The stack runs on 8180 because Windows reserves 8044–8143. The health check reports **"NOT READY: 2 check(s) failed"** while the demo works, and its suggested fix `tailscale funnel --bg 8080` would point Funnel at a reserved port. | Following the runbook's fix on demo day would **break the live demo**. | Make the port a single variable; update the runbook and the launcher message to 8180. |
| P1-3 | CONFIRMED | `.github/workflows/ci.yml:84-85`; `docker-compose.yml:167-176` with `frontend/vite.config.ts:12-16` | **Backend:** black would reformat 124 files, so isort, flake8, mypy and **pytest never run in CI**. Locally, isort would fail on 46 files and flake8 reports 1,523 errors. **Compose smoke:** the frontend build gets no `VITE_API_URL` build argument ("VITE_API_URL is not set"). | CI is red on `main`, which is visible to reviewers. No automated test run protects `main`. | One formatting-only commit (black + isort); relax flake8 E501; pass `build.args: VITE_API_URL` to the frontend service. |
| P1-4 | CONFIRMED | `backend/app/api/websocket.py:73-187`, mounted at `main.py:284`, proxied at `nginx-app.conf:40` | The WebSocket chat has no per-user LLM limit, no `top_k` clamp (REST allows at most 20) and no message-length cap. The token travels in the query string, so it ends up in access logs. The frontend never uses this endpoint. | Any self-registered account can drain the shared Groq quota, after which chat fails for every user during judging. | Unmount the unused route, or apply the same limits. |
| P1-5 | CONFIRMED | Live Chroma (1,362 passages) vs `heldout_2026-12-08/FREEZE.json` (1,486 passages, 6 judgments) | 124 passages, one judgment, were removed after the held-out evaluation. The system being demonstrated is not the corpus that was evaluated, and the 78-question set no longer validates against the live index. | A reviewer who re-runs the evaluation gets a mismatch, and the reported numbers can't be reproduced on the live system. | State this in the reports, or restore that judgment, or re-run the evaluation. |

### Legal answer reliability

| ID | Status | Component | Problem and evidence | Impact | Fix |
|---|---|---|---|---|---|
| P1-6 | CONFIRMED (probe) | `verifier.py:348-388, 452, 466-503` | Verification takes support from *any* retrieved passage. `citation_correct=False` is reported but never acted on. Probe: "The State was ordered to pay Rs. 30,000 [2]", where [2] is about the arrest, comes out SUPPORTED and keeps `[2]`. Measured held-out draft citation correctness: **0.417**. | A judge clicks `[2]` and the passage does not say what the answer claims. | When the cited passage does not entail the claim, re-point the marker to the supporting passage, or downgrade the claim. |
| P1-7 | CONFIRMED (probe) | `claims.py:37-41`, `verifier.py:580-582` | Sentences like "X does not provide …" are skipped as "absence" statements. Probe: "Article 21 does not provide a remedy of compensation in writ proceedings [1]" is **never verified** and reaches the user unchanged. | Unverified, wrong legal statements get through. | Skip only sentences whose subject is the sources themselves ("the retrieved passages do not …"). |
| P1-8 | CONFIRMED (probe) | `verifier.py:80, 326` (`MAX_CLAIMS = 15`) | Claim 16 onward is never checked but stays in the answer. Probe: a fabricated "Rs. 9,00,000 to the petitioner's wife" claim survived. | Long answers can carry unchecked fabrications. | Verify every claim (batched), or remove the unchecked ones. |
| P1-9 | CONFIRMED (probe) | `nli.py:246-248`, `verifier.py:84` | If the NLI model fails to load, verification quietly switches to a lexical method that treats "not" as a stop word. Probe: "The petitioner was **not** acquitted" → **SUPPORTED** (coverage 1.0). The NLI model itself handles this correctly. | A silent fallback reverses meaning. | Treat negation as a key fact; show a visible banner or fail closed when the method is lexical; health-check the model at startup. |
| P1-10 | CONFIRMED (probe and measured) | NLI on "The Court held/directed …" framing | Correct paraphrases are rejected, sometimes as *contradicted*. Examples: "The petitioner was released" against "set at liberty forthwith" is contradicted at 0.862 and the whole answer becomes a refusal; "The Court awarded compensation" against "must pay Rs. 30,000" is contradicted at 0.996. On the held-out set, 14 of 16 correct answers carried "partly supported" marks. | Correct answers turn into refusals or carry warnings in front of judges. | Strip "The Court held that" framing before NLI. Don't declare "contradicted" from one small-NLI score alone. |
| P1-11 | CONFIRMED (code) / SUSPECTED (end-to-end) | `chat.py:57-73`, `rag_pipeline.py:318, 596, 663-666` | A question that names a case is not scoped to that case unless the UI passes `case_id`. Case detection exists only in an uncommitted worktree. The temporal analysis uses the top passage's case and **skips the 0.6 evidence threshold**. | A temporal question about case X could be answered from case Y's timeline. This was not reproduced. | Require the temporal case to match the case named in the question, and keep the evidence threshold. |
| P1-12 | CONFIRMED | `rag_pipeline.py:768-770, 481-483`, `chat.py:249-253` | The streamed draft is shown before verification. If verification raises an exception, the unverified draft is saved with no verification record. The held-out evaluation used `run()`, not the streaming path the UI uses. | Unverified text is shown and stored; the measured path differs from the demoed path. | Hold the final text until verification completes, or label the draft clearly; evaluate the streaming path. |
| P1-13 | CONFIRMED (measured) | Refusal logic (score threshold 0.6, prompt, verifier) | Held-out results: **10 of 33 answerable questions refused (30%)**. In 5 of the 6 refusals caused by the score threshold, the correct passage had been retrieved. The threshold stopped only 2 of 12 unanswerable questions; 1 of 12 got a fabricated answer (hrc-16), whose 2 claims passed as PARTIAL. | Unnecessary refusals during the demo; one fabrication slipped through. | Calibrate the threshold on development data; stop passing PARTIAL claims on word overlap alone. |

### Temporal subsystem

| ID | Status | Component | Problem and evidence | Impact | Fix |
|---|---|---|---|---|---|
| P1-14 | CONFIRMED | `relations.py:208-235` | The acquittal date conflict (3 June 1968 vs the affidavit's order of 30.8.68) is shown **nowhere**: `contradictions == []`. Instead the graph has the computed edge "Acquittal → Order: precedes", and "What changed" reports "88 days". The order's own text says "The accused is acquitted but …", so the two may be one act. The report claims the conflict is "kept as found". | Two accounts of one event are shown as a sequence; the report overstates what the UI does. | Flag a *possible* date conflict and suppress the computed precedence edge between them. |
| P1-15 | CONFIRMED | Events E011–E015, `KnowledgeGraphView.tsx:50` | Statements from the jailor's affidavit are labelled "Stated in the judgment" at confidence 0.9. The Court in fact calls part of that story "an afterthought". `_dedupe` also merges a party's denial into the asserted fact. | A party's assertion is presented as a finding of the Court. | Tag quoted affidavit sentences and sentences after "alleged / contended / denied" as `asserted_by`; exclude them from same-day deduplication. |
| P1-16 | CONFIRMED (reproduced) | `graph_questions.py:247-252` | "Which court decided the case?" lists the Additional Sessions Judge, the Court of Sessions and the Supreme Court across 6 events, instead of the case-level `COURT_DECIDED_CASE` edge. | A muddled answer to the most basic question. | Route "decided the case" to the header court. |
| P1-17 | CONFIRMED | `reasoning.py:184-196` | Undated events get no penalty when the question names a date, and the score is capped before ties are broken. "Order of 30.8.68" resolves to E009 (31 Mar 1983, score 1.0), so "How long between the order of 30.8.68 and the release?" answers **166 days, the second event earlier**. | A wrong duration stated confidently. | Penalise undated anchors when the question names a date; return "ambiguous" on ties. |
| P1-18 | CONFIRMED | Extractor triggers | The operative outcome is not extracted: the Rs 30,000 compensation order, "Petition allowed", the 1 Aug 1983 hearing. "When was compensation ordered?" honestly returns `anchor_not_found`. | The case's key holding is missing from the graph. | Add triggers for "must pay / shall be paid / order of compensation / petition allowed". |
| P1-19 | CONFIRMED (synthetic) | `case_graph.py:146-159` | Dissent markers written with an em dash, or as "J.: I am unable to agree", are missed, so a dissent's "we" is attributed to the Court. "MAJORITY OPINION. ANAND, J." creates a judge called "Majority Opinion. Anand". Rudul Sah has a single opinion and is **not affected**. | Any multi-opinion upload is at risk. | Accept em and en dashes and "I"-openings; strip heading words from names. |

### Requirements, evidence and claims

| ID | Status | Component | Problem and evidence | Impact | Fix |
|---|---|---|---|---|---|
| P1-20 | CONFIRMED | `EvidencePanel.tsx:113-131`, `AnswerNotes.tsx:112-115` | **Verification is not fully hidden by default.** Inline claim marks are correctly gated, but clicking any citation chip opens the Evidence panel, which shows "Supported / Removed from the answer" labels and C1/C2 claim IDs whatever the "Show verification" setting is. | Breaks the stated requirement. | Pass `showVerification` to the evidence panel and hide claim labels when it is off. |
| P1-21 | CONFIRMED | `EXECUTIVE_SUMMARY.md:4-5, 12-13` | It says "every claim is checked against those passages before the user sees it" and "checks each claim against the cited passages and removes unsupported claims". Not true for the streamed draft (P1-12), claims beyond 15 (P1-8), "absence" claims (P1-7), or support taken from non-cited passages (P1-6). The held-out fabrication was not removed. | Overclaims a judge could expose. | Reword with exact scope and limits. |
| P1-22 | CONFIRMED | Tracked docs vs untracked `benchmark_results/heldout_2026-12-08/…`, `suites/ablation/…` | The committed reports cite result files that are not in Git. The IEEE draft says "Everything below can be checked against the repository". | Reviewers cannot verify the headline numbers. | Commit the frozen held-out dataset, results and build script (no personal data). |
| P1-23 | CONFIRMED | `docs/demo-sprint/IEEE_SUBMISSION.md:273-286` (draft dated 12-04) | It still uses the older 30-question figures (Recall@10 0.587 vs 0.457) and contains an open placeholder "[This section will be updated…]". It never mentions the 78-question held-out evaluation (Recall@10 0.643, CI +0.081 [+0.039, +0.125]) or the 45-question answer evaluation. | The submission omits its strongest, properly frozen evidence and contains a placeholder. | Update §6 with the held-out results, the confidence intervals and the "AI-annotated, not lawyer-validated" caveat. |

---

## P2: Medium

**Security and backend**
- **P2-1 (CONFIRMED, no caps):** upload processing has no page, character, chunk or concurrency limit (`document_processor.py:433-472, 59-72`); the only limit is 50 MB of input. A 50 MB text file, or a compressed PDF or DOCX that expands to many times its size, can stall or crash the single backend worker.
  - Fix: cap pages, characters and chunks; process one upload at a time; upgrade pypdf to 6.x.
- **P2-2 (versions CONFIRMED, exploitability SUSPECTED):** outdated pins with published advisories:
  - starlette 0.41.3: Range-header DoS on `FileResponse` (served at `/cases/{id}/file`), and multipart handling that blocks the event loop;
  - pypdf 5.1.0: decompression DoS;
  - python-jose 3.3.0: CVE-2024-33663/33664, low impact here because the algorithms are pinned;
  - cryptography 43.0.3;
  - torch and transformers are unpinned (`>=`).
- **P2-3 (CONFIRMED):** `POST /search/` and `POST /cases/{id}/retrieve` call the LLM query rewrite without `@llm_limit`, so a user can drain the Groq quota through search.
- **P2-4 (SUSPECTED):** no `pool_timeout` or command timeout on the database (Neon), and Groq is called with up to 2 retries at a 120 s timeout. A Neon or Groq outage can make requests hang for 60–300 s instead of failing quickly.
- **P2-5 (CONFIRMED, live):** each database-backed endpoint takes 300–460 ms (remote Neon round-trips). Pages that make several such calls feel slow.
- **P2-6 (CONFIRMED):** following the compose file's own header comment (`docker-compose.deploy.yml:5-6, 113`) binds the site on `0.0.0.0` (LAN-exposed). The launcher correctly uses 127.0.0.1.

**Docker and repo**
- **P2-7 (CONFIRMED):** temporal graphs are stored at `/app/temporal_data` with no volume, so they are lost on every rebuild and the first demo view of each case is slow. `backend/.dockerignore` also lacks `temporal_data/`, so a graph derived from a user upload is baked into the image.
- **P2-8 (CONFIRMED):** the case-detection experiment (+0.067 Recall@10, cited in the executive summary) exists only as uncommitted changes in the `../chronolegal-exp` worktree.
- **P2-9 (CONFIRMED):** CI never builds the stack actually used for the demo (`docker-compose.deploy.yml`).
- **P2-10 (CONFIRMED):** no environment template covers the settings the demo depends on. 33 settings are undocumented, including `PUBLIC_UPLOADER_IDS`, `TRUSTED_PROXY_HOPS`, `RATE_LIMIT_*`, `VERIFIER_*` and `TEMPORAL_DATA_DIR`.
- **P2-11 (CONFIRMED):** there is no guide for reproducing the benchmarks; the held-out pipeline's script is untracked.
- **P2-12 (CONFIRMED):**
  - `PROJECT_COMPLETION_STATUS.md` is stale: it says the branch is `ui-revamp`, that the file is "not committed", and gives 1,108 tests.
  - The headers of `BENCHMARK_THREE_WAY_REPORT.md:3` and `TEMPORAL_GRAPH_AND_VERIFICATION_TOGGLE.md:3` still say "not committed".
- **P2-13 (CONFIRMED):** about 20 backend packages are never imported (FlagEmbedding, datasets, celery, langchain meta-package, pandas, nltk, aioredis and others). They make the image larger and slow the build.

**Answer pipeline**
- **P2-14 (CONFIRMED, measured):** query rewriting does not help retrieval.
  - Recall@10 by setting:

    | Run | Rewrite off | Rewrite only | Original + rewrite (production) |
    |---|---|---|---|
    | v1 | 0.674 | 0.603 | 0.693 |
    | v2 | 0.628 | — | 0.595 |

  - Median latency, v2: 417 ms with rewrite off, 1,490 ms with it on. Each figure is a single, non-deterministic sample.
  - Within the candidate pool, BM25 and the fusion step rank by the *rewritten* query only, which was never measured.
- **P2-15 (CONFIRMED in code):** passages from different judgments can be mixed in one answer, and verification accepts support from any judgment. Measured: 38/38 held-out citations stayed within the right judgment, but the corpus has only 6 judgments.
- **P2-16 (CONFIRMED, probe):** judgments with the same name (two "D.K. Basu v. State of West Bengal") are not told apart. A wrong date passed via the other judgment.
- **P2-17 (CONFIRMED):** invented provisions are mostly caught (an invented "Section 482 CrPC" and a wrong "Article 22" were removed). However:
  - an entailed claim with a missing provision is kept as PARTIAL;
  - the provision pattern misses "Order XXXIX Rule 1", clauses, schedules and act-name mismatches (IPC vs BNS).
- **P2-18 (CONFIRMED):**
  - no token budget, and a cut-off answer (2,048 tokens) is not detected;
  - long judgments are under-retrieved (R.C. Poudyal: Recall@10 0.443);
  - scanned PDFs yield no text, because there is no OCR.
- **P2-19 (CONFIRMED):**
  - citation ranges like `[1-3]` are not expanded on the chat path, so the claim is treated as uncited;
  - out-of-range markers are deleted without notice, leaving "Held .";
  - the user sees only the first 500 characters of a cited passage, while the model saw the whole passage.

**Temporal subsystem**
- **P2-20 (CONFIRMED):**
  - The hearing edge for E017 quotes the 26 April hearing but is dated August.
  - E006, E008 and E016 have no hearing edges.
  - E002, from the headnote, is typed "Arrest" although no arrest is described.
- **P2-21 (CONFIRMED):**
  - E005's passage link does not contain the release date, which is in the next passage.
  - 18 evidence quotes in the graph span two passages.
  - The test meant to guarantee this checks only the first 25 characters, so the report's "every edge's evidence is in its passage" overstates it.
- **P2-22 (CONFIRMED):** `store.load` does not check `CASE_GRAPH_VERSION`, so case graphs saved before a rule change are reused.
- **P2-23 (CONFIRMED):** the Law Department's direction (E018) is listed under court "decisions" and "proceedings".

**Frontend**
- **P2-24 (CONFIRMED):** saved conversations lose citation fields (`source_type`, `acts`, `selected_for`), because `schemas/conversation.py` uses a shorter Citation schema. The "Uploaded copy · not verified" badge disappears after reload.
- **P2-25 (CONFIRMED):**
  - Items in the chat history are clickable `<div>`s with no keyboard access.
  - The delete button only appears on hover, so it is invisible on touch screens.
- **P2-26 (SUSPECTED):** switching conversations while an answer is streaming is not aborted, so the stream keeps rendering in the other conversation, and a new chat's "done" event navigates the user back.
- **P2-27 (CONFIRMED):** upload status polling gives up after one failed request and keeps going after you leave the page.

**Benchmarks**
- **P2-28 (CONFIRMED):** the benchmark pages are admin-only on the server. The presentation and highlights routes are not admin-gated in the UI and show a generic error to non-admins. The demo must be run from an admin account.

---

## P3: Low

**Security**
- The prompt-injection filter blocks real questions: "Was the jailbreak from Tihar jail treated as escape under IPC 224?" returns 400, and it is trivially bypassed (`middleware/security.py`).
- No CSP, HSTS or Referrer-Policy headers.
- Tokens are kept in `localStorage`, including a 30-day refresh token. No XSS was found.
- Reuse of a refresh token is rejected, but the whole token family is not revoked.
- Changing a password has no rate limit and a weaker strength rule than registration.
- Feedback inputs have no length limits, and an unknown `message_id` returns a 500.
- The JWT secret strength check only rejects known default values.
- `npm audit`: 2 high (follow-redirects, react-router ReDoS) and 4 moderate. The open-redirect variants are already mitigated in `lib/returnTo.ts`.
- `redis` receives the whole backend `.env` through `env_file`.
- No container CPU or memory limits.
- The dev compose override publishes Postgres, Redis and Chroma on `0.0.0.0`.
- `chromadb:latest` and `ollama:latest` are unpinned images in the dev stack.

**Repo and CI**
- `origin/master` is 147 commits behind and still triggers CI.
- `competition/` (16 MB, personal data) and the reviewer zip are not gitignored, so an accidental `git add .` would publish them.
- Dead backend modules (`app/utils/*`, the empty `repositories/`).
- `recreate_tables.py` bypasses Alembic.
- Node 20 in CI, while `@axe-core/playwright` needs 22 or later.

**Frontend**
- Dead components: the old `layout/AppLayout`, `Header` and `Sidebar`; `MessageInput` (which has the only "coming soon" button), `chatStore`, several hooks and unused API functions.
- About 10 unused npm dependencies.
- Two cache keys for search filters, so the court filter is stale for up to 5 minutes.
- Unknown routes send signed-in users to the landing page.
- Gold text written as a raw hex value (`#8A6A1F`) has low contrast in dark mode on two benchmark pages.
- `aria-controls` points to an element that may not exist.
- Every graph node is a tab stop.
- `/api/v1/health` is 404; the real health endpoint is `/health`.

**Temporal**
- A year-only date ("of 1982") sorts as 1 January in the table.
- A stale UI note says dissents are not told apart.
- `POST /temporal/{id}/extract` carries an LLM rate limit although it uses no LLM.
- Two separate "timeline" features exist: an LLM-based "AI chronology" and the rule-based temporal graph. They can disagree, and nothing in the UI explains why.

**Answer pipeline**
- The answer cache (1 hour) can serve an answer from before a re-index.
- The chunker splits on any line beginning "N. ".

---

## Assessments

**1. Overall project health: good engineering, with real correctness gaps at the legal edge.**

| Area | State |
|---|---|
| Tests | 1,201 backend + 389 frontend, all passing; type and lint checks clean |
| Authorization | Sound |
| Docker | Containers healthy |
| Research process | Frozen data, errata, confidence intervals |
| Main risks | The private data already published (P0-1); a handful of confirmed wrong-attribution paths in legal reasoning; red CI; demo runbook drift |

**2. Security: no IDOR or privilege-escalation path found.**
- **Working as intended:**
  - every case, chunk, chat, temporal, compare and analytics route checks access, including the vector-store filter;
  - admin rights are checked on the server;
  - session invalidation via credential stamps;
  - refresh rotation fails closed when Redis is down;
  - hardened Google OAuth (state, PKCE, nonce);
  - no SQL injection and no XSS sinks;
  - the backend runs as a non-root user.
- **Real exposure:**
  - the data published to the public repo (P0-1);
  - Groq quota exhaustion via the WebSocket and search routes (P1-4, P2-3);
  - the shared rate-limit bucket (P1-1);
  - unbounded upload processing (P2-1);
  - outdated parser and framework pins (P2-2).
- **GitGuardian's three "Generic Password" findings:** all are test fixtures; each flagged line was inspected:
  - `test-account.mjs:49` generates a random password at runtime;
  - `test_session_invalidation.py:263` uses the literals "wrong" and "New-pass-12" against a mocked function;
  - `test_redis_sessions.py:376` uses `test-only-non-default-…` values.
- **History scan:** no real API keys, private keys or database passwords; every connection string is a placeholder.

**3. Legal answer reliability: good at refusing, weak at attribution and citation precision.**
- **Measured (held-out, AI-graded):**
  - 16 of 23 answered questions correct (70%, CI 49–84%);
  - 11 of 12 unanswerable questions declined, 1 fabricated;
  - 30% unnecessary refusals;
  - passage-level citation correctness 0.417.
- The verifier is a real NLI check, not just word matching. It correctly catches negation, reversed holdings and invented provisions. But it:
  - credits any passage, not the cited one (P1-6);
  - can be fooled by dissents and counsel's arguments (P0-3);
  - skips "absence" claims (P1-7);
  - does not check claims beyond 15 (P1-8);
  - rejects correct paraphrases (P1-10);
  - falls back to a lexical method that ignores negation (P1-9).

**4. Retrieval and benchmarks: sound and honestly reported.**
- **The three-way benchmark:**
  - BM25, Semantic Search and ChronoLegal use identical questions, corpus, labels, k = 10 and timing;
  - failed retrievals are counted;
  - Quick (6 questions) is labelled a demonstration sample with "not statistically tested";
  - Extended (30 questions) is still available;
  - metrics are checked against hand-computed values in tests.
- **Held-out evaluation:** frozen and unchanged (hashes verified); Recall@10 0.643, a gain of +0.081 [+0.039, +0.125] over BM25.
- **Caveats:**
  - the live index differs from the evaluated corpus (P1-5);
  - the 30-question labels were made by Claude over 2 of the now 5 indexed judgments;
  - query rewriting does not help (P2-14);
  - the run list still takes about 0.35 s per poll once cached.

**5. Temporal subsystem: the best-engineered part, with confirmed attribution errors.**
- **Working correctly:**
  - extraction is rule-based and deterministic, with no LLM;
  - the chronological order is right;
  - date precision (exact, month-only, approximate) is honoured, and no day counts are given from imprecise dates;
  - duplicate events are merged;
  - the axis is correct;
  - citation direction is correct;
  - all 34 Rudul Sah edges carry evidence, and most are fully supported.
- **Wrong:**
  - the court-attribution answers (P0-2, P1-16, P1-17);
  - the invisible acquittal date conflict (P1-14);
  - affidavit statements shown as findings (P1-15);
  - the missing operative outcome (P1-18).
- **Held-out temporal numbers** (relation accuracy 1/6, event F1 0.308, from `research_2026-12-01_final`) have **not been re-evaluated** since the rule-1.3 extractor or the case graph. **No improvement can be claimed.**

**6. Docker deployment: works.**
- **Working:**
  - healthchecks and `service_healthy` dependencies;
  - `exec uvicorn` with a 30 s stop grace period;
  - models baked into the image;
  - non-root backend;
  - only 127.0.0.1:8180 published;
  - Redis with AOF and `noeviction`;
  - the STOP script uses `compose stop` only, which is safe;
  - the launcher detects Docker Desktop and reserved ports.
- **Gaps:**
  - runbook and health-check port drift (P1-2);
  - non-persistent temporal graphs (P2-7);
  - CI's compose build is broken (P1-3);
  - the demo stack is never CI-tested (P2-9).

**7. Performance.**

| Operation | Time |
|---|---|
| Quick benchmark | 4.5 s warm |
| Extended benchmark | 16 s |
| Chat answer | About 9 s even for a refusal |
| Each database-backed call | 300–460 ms (Neon round-trips) |
| First temporal-graph view after a rebuild | Slow, because graphs are not persisted |

- Model warm-up happens at startup.
- The LLM rewrite adds about 1 s per question and brings no measured benefit.
- Single points of failure:
  - Groq: quota or network loss stops answers, though temporal pages keep working;
  - the internet link to Neon: losing it stops everything.

**8. Competition readiness: demonstrable, if the script avoids the known-bad paths.** All ten capabilities exist and are backed by real data:

| Capability | Status |
|---|---|
| Ingestion | Works |
| Hybrid retrieval | Works |
| Grounded answers | Work |
| Claim verification | Works (behind a toggle) |
| Timeline | Works |
| Interactive case graph | Works |
| Temporal reasoning | Works |
| Compare | Works |
| Analytics | Works |
| Three-way benchmark | Works (admin account only) |

Before judging:
- Fix or avoid P0-2 and P1-16/17.
- Rehearse with the owner or admin account; a fresh user sees an empty library.
- Fix the runbook (P1-2) and the rate-limit bucket (P1-1).
- Make CI green (P1-3).
- Correct the overclaims (P1-21) and the IEEE draft (P1-23).

A three-minute demo is feasible: about 9 s per answer and 4.5 s for the Quick benchmark.

---

## Top 10 fixes, in priority order

1. **P0-1:** remove the student documents, `HANDOFF_CONTEXT.md` and `ENDORSER_BRIEFING.md` from public `main`. Decide on a history purge or making the repo private, and add `competition/` and the reviewer zip to `.gitignore`.
2. **P0-2, P1-16, P1-17:** fix how temporal questions pick the event they ask about and the court they credit with it. Until then, remove "which court / who directed" questions from the demo script.
3. **P1-2:** correct `healthcheck.sh`, `DEMO_RUNBOOK.md` and the launcher message to port 8180, so nobody runs the `funnel --bg 8080` "fix" on demo day.
4. **P1-1, P1-4, P2-3:** trust the forwarded client IP (or key login limits by email), unmount the unused WebSocket route, and rate-limit search rewrites. Together these protect login and the Groq quota during judging.
5. **P1-3:** a formatting-only black + isort commit, plus the `VITE_API_URL` build argument, to turn CI green and make the tests actually run in CI.
6. **P0-3, P1-6:** use the opinion type during verification, and act on `citation_correct`.
7. **P1-21, P1-22, P1-23, P2-12:** correct the overclaims in the executive summary, commit the frozen held-out evidence, update the IEEE draft with the held-out results, and fix the stale status headers.
8. **P1-14, P1-15:** show the acquittal date conflict, and label the affidavit statements as assertions.
9. **P1-20:** hide claim labels in the Evidence panel when "Show verification" is off.
10. **P1-7, P1-8, P1-9:** verify "absence" claims and every claim beyond 15, and fail visibly when the NLI model is unavailable.

---

## Already working: do not change

- **Authorization model** (`services/legal/access.py`): one rule applied consistently in Python, the ORM, raw SQL and the vector store. Its 404-on-unreadable behaviour was confirmed live.
- **Authentication:** bcrypt, pinned JWT algorithms, credential-stamp session invalidation, atomic refresh rotation that fails closed, and the Google OAuth flow.
- **Benchmark integrity:** frozen held-out files (hashes verified), errata process, confidence intervals, the "AI-annotated, not lawyer-validated" disclosures, and the three-way benchmark's fairness controls and failure counting.
- **Temporal reasoning arithmetic:** day counts only from exact dates, ranges for imprecise ones, "undetermined" when the order can't be known, and the "between / before / after" answers verified on Rudul Sah.
- **Timeline:** chronology, precision marks, undated-events tray and axis padding.
- **Rule-based temporal extraction:** no LLM dependency, so the temporal pages keep working when Groq is down.
- **Verifier strengths:** catches negation, reversed holdings, invented sections, wrong articles and wrong decision dates (via metadata).
- **Docker:** healthchecks, `exec uvicorn` with grace period, non-root backend, localhost-only publishing, and the safe STOP script.
- **Frontend:**
  - real data on every page (no mock metrics in production code);
  - loading, empty and error states with retry;
  - one shared token refresh across concurrent 401s;
  - query cache cleared when the user changes;
  - Radix dialogs with focus traps;
  - per-message verification toggle state.
- **Prompt-injection hardening** of passage text (`provenance.py`).

---

## Notes

- This audit changed nothing apart from writing this report.
- A reviewer briefly wrote two scratch files into `backend/` and moved them out within a minute. A later `git status` confirmed no stray files.
- No fixes have been applied; every item above waits for your approval.
