# IEEE CS AI Rising Stars Award: final submission checklist

Prepared 5 Dec 2026. Nothing has been sent or submitted. Every outward step needs your explicit approval.

## 1. Official requirements (verified 5 Dec 2026)

**Sources:**
- Official award page: https://www.computer.org/volunteering/awards/ai-rising-stars. It refuses automated fetches (HTTP 403), so its content was read through search-engine extracts of that page.
- IEEE awards portal: https://ieee.secure-platform.com/a/page/society_awards/computersocietyawards, fetched directly.

**Open the official page in a browser once before submitting, and tick each row against it.**

| Requirement | What the sources say | Status for ChronoLegal |
|---|---|---|
| Who is eligible | Students currently enrolled in, or graduated within the last 6 months from, an undergraduate or equivalent programme, worldwide | Team in 4th year, batch 2023–27: **confirm each member** |
| Team | Individuals, or teams of **up to 4 students**, plus **up to 2 mentors or advisors**. Mentors cannot receive money. | 4 students: **names and hall tickets are needed in the portal only, not in this repository** |
| Membership | **No** IEEE or IEEE CS membership required | — |
| Timing of the work | Substantially completed within the **24 months** before the deadline. Ongoing projects qualify with measurable, verifiable results. | Work from Jul–Dec 2026: OK |
| Nomination | A completed nomination form in the IEEE awards portal (login required) | **Your college nominates** (stated by you on 4 Dec). The sources found say nothing about self-nomination for this award: **confirm in the portal** |
| Endorsements | **At least 2 letters** from a recognised authority. **At least 1 endorser not affiliated with the students' current institution.** A third letter is encouraged. | **Not yet arranged.** Endorsers write their own letters. |
| Required materials | Nomination form; a proposed **citation of ≤ 25 words**; a comprehensive description of the technical achievements and impact | Drafts: `docs/demo-sprint/IEEE_SUBMISSION.md` §1–§7 |
| Optional materials | Video of about **3–5 min**, technical documentation, impact statement, personal statement | Video script: `VIDEO_SCRIPT.md`, IEEE_SUBMISSION §9. Report: `PROJECT_REPORT.md`. |
| Judging | Innovation and originality **40%**; impact and applicability **30%**; technical rigour **20%**; expository excellence **10%**. Two stages: preliminary panel, then the Award Committee. Not double-blind. | — |
| Conflicts | Current award-committee members and franchised CS Board of Governors members cannot nominate, endorse or receive the award | Check the nominator and endorsers |
| **Deadline** | **15 Dec 2026, 11:59 PM.** The official page says EST; the portal says EDT. | **Submit by 14 Dec 2026** to avoid the ambiguity. 11:59 PM EST is 10:29 AM IST on 16 Dec, but do not rely on that. |
| Submission | IEEE awards portal (secure-platform), by the nominator's login | — |

## 2. Package status

| Item | File | Status |
|---|---|---|
| Citation (≤ 25 words) | `IEEE_SUBMISSION.md` §1 | Drafted; **you pick one** |
| Description: problem, solution, originality, method, impact, evaluation, limitations | `IEEE_SUBMISSION.md` §2–§7 | Updated 5 Dec for Phase 1/1B/2/2b; **check against the portal's length limit** |
| Evidence summary, by evidence type | `RESEARCH_EVIDENCE.md` §1, §6 | Done |
| Technical documentation | `PROJECT_REPORT.md`, `docs/research/*`, `docs/security/*` | Done (uncommitted; awaiting approval) |
| Diagrams | `docs/demo-sprint/diagrams/*.png` (6) | Exist; **inspect each before upload** |
| Screenshots | `docs/demo-sprint/screenshots/*.png` (20) | 2 of 20 inspected (QA account only). **Inspect all 20.** `19_limitation_which_judgment_refused.png` shows behaviour from before Phase 2: label it as such or drop it. |
| Demo script | `DEMO_SCRIPT.md` | Done; rehearse once after the Phase 2 changes |
| Video (optional) | `VIDEO_SCRIPT.md` | **Not recorded** |
| Endorser briefing | `ENDORSER_BRIEFING.md` | Limitations updated 5 Dec (attribution, F3/F4, privacy); **read once before sending** |
| Impact or personal statement (optional) | — | **Not written; needs your input** |

## 3. Needed from you (never invented by Claude)

1. Each nominee's full name, year of study, institution and confirmation of undergraduate status. Enter these in the portal only.
2. Mentors or advisors (up to 2), if any.
3. Nominator: name, role, and confirmation that they will submit. They must not be on the award committee.
4. Endorsers: at least 2, with at least 1 **outside your institution**. Confirm each has agreed, and send them the briefing **after your approval**.
5. The citation choice and the final description text.
6. Whether to record the video.
7. Whether any person has reviewed the gold labels. Until then every evaluation is stated as "AI-drafted labels, not human-reviewed".

## 4. Claims rules for every submitted text

- **Allowed:**
  - working prototype;
  - locally verified;
  - the evidence types and sample sizes in `RESEARCH_EVIDENCE.md` §6.
- **Not allowed:**
  - lawyer validation;
  - human-validated accuracy;
  - deployment with real users;
  - production readiness;
  - an accuracy *improvement* from Phase 2/2b (the gold set is unchanged).
- **Always disclose:** held-out temporal F1 0.31, verifier recall 0.77, small live spot checks (n = 5, n = 7), and F3/F4.

## 5. Final review steps (in order)

1. Open the official page and confirm §1 row by row.
2. Choose the citation; paste the description into the portal and check its length.
3. Inspect every screenshot and diagram that will be uploaded.
4. Endorsers confirm their letters are uploaded, or will be.
5. One person who did not write the text reads it against §4.
6. The nominator submits by **14 Dec 2026**; save the confirmation email or PDF.
