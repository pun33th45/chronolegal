# ChronoLegal demo runbook

**For:** whoever presents or records the demo. It extends
`docs/demo-sprint/DEMO_SCRIPT.md`, `DEMO_READINESS.md` and `VIDEO_SCRIPT.md`;
it doesn't replace them.

**Setup:**
- **Frontend:** Vercel (`https://chronolegal.vercel.app`).
- **Backend:** runs on the presenter's laptop in Docker and is published
  through Tailscale Funnel (`https://puneeth.tailf0ac95.ts.net`).
- **LLM:** Groq, which needs internet access. Its daily quota is shared with
  the live site.

**If the laptop sleeps, loses internet or Docker stops, the live site stops
answering.** This runbook is about making that unlikely and recovering fast
if it happens.

## 1. Startup (T−60 min)
1. **Power:** plug in the charger. Set *Settings → System → Power → Screen
   and sleep* to **Never** while plugged in. Turn off automatic Windows
   Update restarts for the day.
2. **Docker + stack:** double-click `START_CHRONOLEGAL.bat` in the
   repository root. If needed it starts Docker Desktop. It then starts the
   stack on `127.0.0.1:8180` (its default `APP_PORT`), waits until it is
   healthy, checks the database, Redis and the vector index, and opens
   http://localhost:8180. Wait for **READY** (about 1 minute; see
   `DOCKER_SETUP.md`). Don't use a plain `docker compose … up` without
   `APP_PORT=127.0.0.1:8180`: that would publish port 8080 to the whole
   network — and 8080 is inside a Windows-reserved range on this laptop.
3. **Local site:** http://localhost:8180 now serves the current UI (rebuilt
   2026-12-08). It's a second way to run the demo if the Vercel site is
   unavailable. It still needs internet for the database and Groq.
4. **Funnel:** if `tailscale funnel status` doesn't show *Funnel on* →
   `proxy http://127.0.0.1:8180`, run `tailscale funnel --bg 8180` (or the
   port you set in `APP_PORT`). **Never `tailscale funnel --bg 8080` on this
   laptop:** Windows reserves 8044–8143, nothing listens on 8080, and the
   public demo breaks.
5. **Check:** run `bash scripts/demo/healthcheck.sh` (it uses port 8180;
   for another port: `APP_PORT=127.0.0.1:<port> bash scripts/demo/healthcheck.sh`) and wait until it prints
   **READY**. Every failed check prints its fix.
6. **Warm up:** in the browser, sign in on the Vercel site with the demo
   account and ask one practice question that isn't in the script. This loads
   the models and the caches. Open Rudul Sah's Timeline and Summary once, so
   they are cached (see `DEMO_READINESS.md` §4). **Don't restart the backend
   after this.**
7. **Fallback tabs:** keep these open in the background:
   - the recorded demo video (§5), on the local disk;
   - `docs/demo-sprint/screenshots/`.

## 2. Availability checklist (T−10 min)
- [ ] `healthcheck.sh` prints **READY**.
- [ ] Signed in on the Vercel site; the Library shows **6 judgments**.
- [ ] The practice question answered with citations in under ~20 s.
- [ ] Laptop on the charger; sleep is off; no pending update restart.
- [ ] A phone hotspot is ready as backup internet. Funnel works on any
      network; re-run `healthcheck.sh` after switching.
- [ ] The Groq quota hasn't been spent: no evaluation runs or heavy rehearsal
      today. The answer evaluation uses the same key.
- [ ] The video file and the screenshots folder are open in background tabs.

## 3. Frontend ↔ backend connectivity check
`healthcheck.sh` steps 4–6 cover the full path from the browser to the
backend:
- the public backend's `/health` answers;
- the CORS preflight allows `https://chronolegal.vercel.app`;
- the deployed bundle contains the backend host.

If only step 6 fails, the Vercel build points at a different backend URL.
Don't change it on demo day without approval; use the fallback.

## 4. Demo sequence (strongest existing capabilities)
Only the questions below were checked live. Ask them exactly as written.

| # | Shows | Action | What to say |
|---|---|---|---|
| 1 | Question answering with citations | Chat → New Research → "What safeguards must the police follow when arresting a person?" | Every statement cites a passage of D.K. Basu (1996). |
| 2 | Hybrid retrieval and reranking | Expand the sources panel and point at the relevance scores | Passages come from LegalBERT and keyword (BM25) search, fused, then reranked by a cross-encoder. |
| 3 | Citation-grounded verification | Expand *Claim-level evidence check* → *Show original draft* | Each sentence was checked against its passages by an NLI model; unsupported sentences were removed before display. |
| 4 | Source traceability | Source [1] → *View Source* | The citation opens the exact page of the judgment. |
| 5 | Temporal reasoning | Library → Rudul Sah → Events & Graph; then ask "How long was it between the acquittal and the release?" | Events are extracted by rules, each with its source sentence; the interval is computed, not generated. |
| 6 | Case analytics | Analytics page | Six judgments, 1979–2014, and provision overlap between them. |
| 7 | Refusal | "What did the Supreme Court decide in Navtej Singh Johar v. Union of India?" | That judgment isn't in the library, so ChronoLegal declines instead of answering from memory. |
| 8 | User-specific access | Sign out; sign in as a second test account | It sees only its own uploads plus the public judgments; another user's upload isn't visible or citable. |

**Don't:**
- claim lawyer validation or legal advice;
- quote evaluation numbers other than those in
  `docs/research-readiness/FINAL_READINESS_REPORT.md`;
- click the empty chat page's *Research starters* (they refer to cases that
  aren't in the library).

## 5. Fallback plan
| Symptom | First action (≤ 1 min) | If still broken |
|---|---|---|
| The site loads but answers fail or spin | Run `healthcheck.sh`; apply the printed fix (often: Docker restarted, Funnel off, or the network changed) | Switch to the recorded video and narrate it live |
| No internet at the venue | Phone hotspot → re-run `healthcheck.sh` | **Offline mode:** run `VITE_API_URL=http://localhost:8180 npm run dev -- --port 5174` in `frontend/` and open `http://localhost:5174`. Search, Library, Timeline graph, Analytics and cached summaries work; **chat answers don't** (Groq needs internet). Then show the video for chat. **Unverified (2026-12-08):** the database is hosted (Neon), so sign-in and every database-backed page also need internet. Test this offline before relying on it; otherwise go straight to the video. |
| Groq rate limit or quota hit ("rate limited") | Wait 60 s and retry once | Show the video for chat; continue live with the non-LLM features |
| Laptop failure | — | Video plus screenshots from another device |

**Record the video in advance** (§6) on a day with unused quota, following
`docs/demo-sprint/VIDEO_SCRIPT.md`'s rules: one sitting, no edited outputs,
cut only the waiting. Keep the file locally and on a USB stick.

## 6. Three-minute recording script
| Time | On screen | Narration |
|---|---|---|
| 0:00–0:15 | Dashboard | "Indian judgments are long, and legal questions are about evidence and time: what the court held, and when. ChronoLegal answers from the judgments themselves, with citations you can check." |
| 0:15–0:30 | Architecture diagram (`docs/demo-sprint/diagrams/`) | "Passages are found by combining LegalBERT embeddings with keyword search, then reranked by a cross-encoder. Every answer is checked sentence by sentence against its sources." |
| 0:30–1:10 | Demo step 1, then the sources panel (step 2) | "Each statement carries a citation to D.K. Basu, 1996. These are the passages it used, with their relevance scores." |
| 1:10–1:35 | Step 3, then step 4 | "Unsupported sentences are removed before you see the answer; the original draft stays inspectable. Each citation opens the exact page." |
| 1:35–2:05 | Step 5 | "Dates and events come from the judgment's own sentences, and the interval is computed, not guessed by the language model." |
| 2:05–2:20 | Step 7 | "When the library doesn't contain the answer, ChronoLegal says so instead of answering from memory." |
| 2:20–2:35 | Step 8 (cut between the two accounts) | "Each user sees only their own uploads and the public judgments." |
| 2:35–2:55 | Results slide | Read the held-out numbers from `FINAL_READINESS_REPORT.md` exactly as written there, including their limitations sentence. |
| 2:55–3:00 | Dashboard | "ChronoLegal: grounded, verifiable, time-aware legal research." |
