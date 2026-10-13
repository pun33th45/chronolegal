"""Unblind the grades (mapping.json), check them, and write summary.json for
the dashboard + per_question.csv for the report. Usage: python summarize_answers.py <eval_dir>"""
import csv, json, os, sys
from datetime import datetime, timezone

d = sys.argv[1]
load = lambda n: json.load(open(os.path.join(d, n), encoding="utf-8"))  # noqa: E731
gen, grades, mapping, keys = load("generations.json"), load("grades_blind.json"), load("mapping.json"), load("answer_keys.json")
LABELS = ("correct", "partially_correct", "incorrect", "abstained", "failed")
problems = []
stats = {s: {"answers": 0, **{l: 0 for l in LABELS}, "required_points_covered": 0.0, "required_points_total": 0,
             "citations_total": 0, "citations_supported": 0, "citations_partially_supported": 0, "citations_unsupported": 0,
             "citations_invalid": 0, "claims_total": 0, "claims_supported": 0, "abstained_with_sufficient_evidence": 0}
         for s in ("bm25", "hybrid")}
rows = []
gen_by = {(a["question_id"], a["system"]): a for a in gen["answers"]}
graded_q = {g["question_id"] for g in grades["grades"]}
if graded_q != set(gen["questions"]):
    problems.append(f"graded questions differ from generated: {sorted(set(gen['questions']) ^ graded_q)}")
for g in grades["grades"]:
    qid = g["question_id"]
    for label, ans in g["answers"].items():
        system = mapping[qid][label]
        s = stats[system]
        s["answers"] += 1
        if ans["label"] not in LABELS:
            problems.append(f"{qid}/{label}: unknown label {ans['label']}")
            continue
        s[ans["label"]] += 1
        s["required_points_covered"] += float(ans["required_points_covered"])
        s["required_points_total"] += int(ans["required_points_total"])
        cits = ans.get("citations", [])
        counts = {v: sum(1 for c in cits if c.get("verdict") == v) for v in ("supported", "partially_supported", "unsupported", "invalid")}
        if len(cits) != ans["citations_total"] or counts["supported"] != ans["citations_supported"]:
            problems.append(f"{qid}/{label}: citation tallies disagree with per-citation verdicts")
        for k in ("total", "supported", "partially_supported", "unsupported", "invalid"):
            s[f"citations_{k}"] += int(ans[f"citations_{k}"])
        s["claims_total"] += int(ans["claims_total"])
        s["claims_supported"] += int(ans["claims_supported"])
        if ans["label"] == "abstained" and ans.get("abstention_evidence_sufficient") == "yes":
            s["abstained_with_sufficient_evidence"] += 1
        g_ans = gen_by[(qid, system)]
        if ans["label"] == "failed" and not g_ans.get("error"):
            problems.append(f"{qid}/{label}: graded failed but generation succeeded")
        rows.append({"question_id": qid, "system": system, "blind_label": label, "label": ans["label"],
                     "required_points": f"{ans['required_points_covered']}/{ans['required_points_total']}",
                     "citations_supported": f"{ans['citations_supported']}/{ans['citations_total']}",
                     "citations_partial": ans["citations_partially_supported"], "citations_unsupported": ans["citations_unsupported"],
                     "claims_supported": f"{ans['claims_supported']}/{ans['claims_total']}",
                     "relevant_passages_in_evidence": len(g_ans["relevant_in_evidence"]),
                     "would_abstain_in_production": g_ans.get("would_abstain_in_production"),
                     "abstention_evidence_sufficient": ans.get("abstention_evidence_sufficient"),
                     "material_errors": " | ".join(str(e) for e in ans.get("material_errors", []))[:400]})
for s in stats.values():
    s["required_points_covered"] = round(s["required_points_covered"], 1)

n = len(gen["questions"])
summary = {
    "status": "evaluated" if not problems else "failed",
    "label": "AI-graded (blind: system identities hidden from the grader); answer keys written by AI from labelled source passages; human review pending",
    "created_at": datetime.now(timezone.utc).isoformat(),
    "retrieval_run": gen["retrieval_run"],
    "sample": {"questions": n, "question_ids": gen["questions"],
               "selection": "fixed before generation: the first three questions of each judgment in dataset order"},
    "protocol": {
        "evidence": "top 5 passages each system ranked in the linked retrieval run (same corpus, same questions)",
        "generation": gen["generation"],
        "answer_key": "answer_keys.json — key points with verbatim source quotes, written from the labelled passages without seeing any answer",
        "grading": "grades_blind.json — answers shown as A/B in a fixed random order (mapping.json withheld from the grader); rubric: correctness vs key, per-citation support against the cited passage, per-claim support against the answer's own evidence",
        "abstentions": "counted in every rate's denominator (an abstention is not correct); production's rerank-score abstention gate recorded, not applied",
    },
    "systems": stats,
    "human_review": "pending",
    "limitations": [
        f"Small sample: {n} questions (24 answers); differences of one or two answers are within noise.",
        "Answer keys and grades are by an AI model (Claude), not yet reviewed by a person.",
        "One generation per answer (temperature 0); the LLM's own variability was not measured.",
        "The evaluated prompts are the ones in prompt_templates.py at generation time (hashes in protocol.generation); they were changed later the same day.",
    ],
    "consistency_problems": problems,
}
json.dump(summary, open(os.path.join(d, "summary.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
with open(os.path.join(d, "per_question.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader(); w.writerows(sorted(rows, key=lambda r: (r["question_id"], r["system"])))
print("problems:", problems or "none")
for s, v in stats.items():
    print(s, v)
