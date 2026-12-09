# Case-detection experiment: development vs held-out

**For:** the project owner, who decides whether to enable it.

**Status:**
- **Code:** on branch `exp/retrieval-context`, in the separate
  `chronolegal-exp` folder. Not merged, not committed.
- **Production:** both flags default to **off**.

## What it does
1. **`CASE_DETECTION`:**
   - **Trigger:** a question that names exactly one indexed judgment by its
     first party ("…in Arnesh Kumar", "D.K. Basu", "the Hussainara Khatoon
     case").
   - **Effect:** retrieval is scoped to that judgment, as if the user had
     selected it. That reuses the existing case-scoped path: up to 200 dense
     candidates, with the top 60 reranked.
   - **When it doesn't trigger:** generic parties ("State of …", "Union of
     India"), questions naming two judgments, and an explicit case filter
     all leave retrieval unchanged.
   - **Code:** `app/services/ai/case_detection.py`, plus
     `RAGPipeline._detect_filters`.
2. **`RERANK_CASE_HEADER`:** the cross-encoder scores `<case name>\n<passage>`
   instead of the bare passage. Section titles were left out, because the
   index's `section_header` metadata is mostly sentence fragments.

**Tests:** 15 unit checks in `tests/unit/test_case_detection.py`, all
passing. pytest isn't installed on the host or in the production image, so
they were run with a small stand-in runner. Run them with pytest in CI
before any merge.

## Results
| | Development set (30 q, tuned on) | Held-out set (78 q, frozen) |
|---|---|---|
| Control Recall@10 / MRR@10 | 0.664 / 0.844 | 0.643 / 0.854 |
| Detection: change in Recall@10 | +0.025 [+0.000, +0.067] | **+0.043 [+0.004, +0.089]**; 9 better, 3 worse |
| Detection + case name: change in Recall@10 | +0.035 [−0.013, +0.110] | **+0.067 [+0.029, +0.109]**; 16 better, 1 worse |
| Detection + case name: change in MRR@10 | +0.037 | −0.017 [−0.054, +0.014] (not distinguishable from 0) |
| Median / P95 latency | 230 / 815 ms vs 229 / 339 | 428 / 936 ms vs 303 / 578 |

Held-out detection accuracy:
- **Coverage:** detection triggered on 31 of 78 questions.
- **Accuracy:** it picked the correct judgment **31 of 31** times, with no
  false triggers. That includes questions that name *another* case discussed
  inside an indexed judgment ("Punjab Province v. Daulat Singh, as discussed
  in R.C. Poudyal").
- **Misses:** 2 of the 33 questions that name their case went undetected
  (see failure case 1).

## Failure cases found
1. **Surname-only mentions are missed.** "The Poudyal case" doesn't match
   the alias "rc poudyal" (hrc-05, hrc-10). A surname-only alias would catch
   them, but it raises false triggers for common surnames. **Not changed:**
   changing it now would be tuning on the held-out set. Validate a fix on
   new questions first.
2. **The scoped rerank cap drops evidence in long judgments.** With a case
   scope, only the top 60 fused passages are reranked (`TOP_K_RERANK_SCOPED`).
   In hdk-12, a relevant D.K. Basu passage fell outside the 60, and
   candidate recall went 1.00 → 0.50. The same cap already applies when a
   user selects a case in the UI.
3. **Hard scoping can exclude the answer when a question names one case but
   its answer is in another.** Example: "Was Arnesh Kumar relied on in a
   later case?". No held-out question was of this kind, so the risk is
   unmeasured. A softer design (add the scoped pool to the unscoped one
   instead of replacing it) would remove it.
4. **Name collisions.** A party name such as "Prakash Singh" can also belong
   to an unrelated person or case. With six judgments this didn't occur.
   With a larger library the "exactly one match" rule helps but isn't
   enough. Consider requiring "v." or "case", or a year.
5. **Latency.** Scoped questions rerank up to 60 passages instead of about
   15: on held-out, +125 ms median and +360 ms at P95. That's small next to
   LLM generation (about 2–3 s).

## Is the latency justified?
On retrieval evidence, yes for detection with the case name:
- **Gain:** +0.067 Recall@10 on unseen questions, an interval that excludes
  zero, with 16 of 17 changed questions improving.
- **Cost:** about 0.1 s median.

But:
- **No first-hit gain:** MRR doesn't improve.
- **Answer quality not yet measured:** the effect on final answers hasn't
  been tested with these flags on.
- **Unmeasured risk:** failure case 3.

## Recommendation
- **Keep both flags off for the competition demo.** The demo path was
  checked with the current settings, and the gain doesn't justify changing a
  verified demo a week before the deadline.
- **For the report:** present it as a **validated improvement awaiting
  integration**. It's the only change in this work that was designed on
  development data and then confirmed on a frozen held-out set.
- **To enable it later:**
  1. Port the code to a fresh branch from the current backend; don't merge
     `exp/retrieval-context`.
  2. Run the unit tests under pytest.
  3. Implement the soft-scope variant (failure case 3) and test it on the
     development set only.
  4. Run the answer evaluation with the flags on.
  5. Then get your approval.
