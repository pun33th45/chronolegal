# ChronoLegal: submission checklist

Status on 2026-12-10. ✅ done and verified · ⬜ needs the project owner · ⚠️ decision needed.

## What is known about the submission

- A college nominates the project for an IEEE award; the project team does not self-nominate.
- The deadline recorded in project notes is 15 December 2026.
- The organisers' official brief (required formats, page limits, whether a ZIP, video or live URL is required) is **not in this repository**. Nothing below assumes any requirement that is not written down.

**Information needed from the brief:**
1. Required documents, file formats and page or word limits.
2. Whether a live demo URL, a video, source code, or a ZIP archive is expected.
3. Whether the repository must be public, and by which date.
4. Who submits (the college or the team) and through which portal.
5. Rules on AI-assisted work and on stating evaluation provenance.

## Deliverables

| Item | Status | Location |
|---|---|---|
| Project report | ✅ | `docs/submission/PROJECT_REPORT.md` |
| Architecture | ✅ | `docs/submission/ARCHITECTURE.md` |
| Setup guide | ✅ | `docs/submission/SETUP_GUIDE.md` |
| Known limitations | ✅ | `docs/submission/KNOWN_LIMITATIONS.md` |
| Demo script (4 min, with backup plan) | ✅ | `docs/submission/DEMO_SCRIPT.md` |
| Presentation (12 slides, editable; opens in PowerPoint) | ✅ | `docs/submission/ChronoLegal_Presentation.pptx` |
| Fresh screenshots of the 12-10 temporal answers | ⬜ | Needs a signed-in capture as the uploader (see below) |
| Competition form and documentation | ⚠️ | Private, in `competition/output/`; see "Metric consistency" |

## Before submitting

- ⬜ **Check the metrics in the competition form.** The form uses Recall@10 0.604 vs 0.486 (MRR 0.844 vs 0.776). Those come from an earlier 90-question development benchmark (`artifacts/ADDITIONAL_BENCHMARKS_REPORT.md`). The current headline figures are from the frozen held-out set: Recall@10 0.643 vs 0.562, +0.081 [95% CI +0.039, +0.125]. Use one set consistently and name its source.
- ⬜ **Signed-in click-through as the account that uploaded Rudul Sah:**
  - one chat question with verification off, then on;
  - the temporal questions in `DEMO_SCRIPT.md`.
- ⬜ **Recapture screenshots** after the click-through:
  - Events graph: the current `events-graph.png` shows the old computed "Acquittal → Order" edge, fixed on 12-10;
  - Events timeline (now 18 events);
  - a temporal answer showing "not a court" and the date conflict.
- ⬜ Run `bash scripts/demo/healthcheck.sh` on the day of the demo.
- ⚠️ **Publishing the held-out result files** (`benchmark_results/heldout_2026-12-08/`, untracked). The report cites them, and reviewers cannot check the numbers without them. They contain AI-written labels and public judgment text; check them for personal data before committing.
- ⚠️ **Pushing the local commits to GitHub.** Needs your approval.
- ⬜ Decide whether to make the formatting commit (it turns the CI lint job green).

## Claims to avoid

- Lawyer validation, legal advice, or replacing lawyers.
- "Every claim is verified": only the first 15 claims are checked, and the streamed draft appears before verification.
- Evaluation numbers presented as live-system numbers. The live index has 5 judgments; the evaluated snapshot has 6.
- Any held-out improvement in temporal extraction.

## Excluded from any submission package

`.env` files, API keys, database credentials, `competition/` (private forms), the student documents in `docs/project-stage-1/`, `docs/HANDOFF_CONTEXT.md`, `docs/demo-sprint/ENDORSER_BRIEFING.md`, user data, logs, and the reviewer ZIP in `benchmark_results/`.
