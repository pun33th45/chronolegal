"""Build the blind grading packets for the answer-quality experiment.

keys_input.json  question + its labelled relevant passages (text, case, page)
                 -> for the answer-key writer, who never sees any answer
packet.json      question + answers "A"/"B" + the numbered evidence each was
                 given -> for the blind grader (no system names)
mapping.json     which of A/B is which system (fixed seed) -> kept from the grader
Usage: python make_packets.py <eval_dir> <questions.json> <passage_export_dir>
"""
import glob, json, os, random, re, sys

eval_dir, qpath, export_dir = sys.argv[1:4]
gen = json.load(open(os.path.join(eval_dir, "generations.json"), encoding="utf-8"))
ds = {q["id"]: q for q in json.load(open(qpath, encoding="utf-8"))["questions"]}
text, page, case = {}, {}, {}
for fn in glob.glob(os.path.join(export_dir, "*.txt")):
    if fn.endswith("questions_v2.txt"):
        continue
    cur = None
    name = re.match(r"# (.*?) — case_id", open(fn, encoding="utf-8").readline()).group(1)
    for line in open(fn, encoding="utf-8"):
        h = re.match(r"=== (\S+) \(chunk (\d+), page (\S+)\) ===", line)
        if h:
            cur = h.group(1); text[cur] = ""; page[cur] = h.group(3); case[cur] = name
        elif cur:
            text[cur] += line

keys_input = []
for qid in gen["questions"]:
    q = ds[qid]
    keys_input.append({"question_id": qid, "question": q["question"], "label_notes": q.get("notes"),
                       "relevant_passages": [{"passage_id": p, "case": case[p], "page": page[p], "text": text[p].strip()}
                                             for p in q["relevant_passage_ids"]]})

rng = random.Random(20261012)
packet, mapping = [], {}
by = {(a["question_id"], a["system"]): a for a in gen["answers"]}
for qid in gen["questions"]:
    order = ["bm25", "hybrid"]
    rng.shuffle(order)
    mapping[qid] = {"A": order[0], "B": order[1]}
    item = {"question_id": qid, "question": ds[qid]["question"], "answers": {}}
    for label, system in zip("AB", order):
        a = by[(qid, system)]
        item["answers"][label] = {
            "answer": a["answer"], "generation_error": a["error"],
            "evidence": [{"n": e["n"], "case": e["case_name"], "page": e["page"], "text": e["text"].strip()} for e in a["evidence"]],
        }
    packet.append(item)

for name, obj in (("keys_input.json", keys_input), ("packet.json", packet), ("mapping.json", mapping)):
    with open(os.path.join(eval_dir, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
print("A is hybrid for", sum(1 for m in mapping.values() if m["A"] == "hybrid"), "of", len(mapping), "questions")
