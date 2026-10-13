"""Merge the readers' label files, verify every label against the passage
text, and (with --write <dir>) write the v2 dataset + audit CSV.

Checks: passage ID exists in the exported corpus; the quote is an exact
substring of that passage (whitespace-normalised); question ID is known.
Prints questions with no labels and every failed label."""
import csv, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
norm = lambda s: re.sub(r"\s+", " ", s or "").strip()  # noqa: E731

# Passage texts from the exported files.
text, case_of, page_of, chunk_of = {}, {}, {}, {}
for fn in glob.glob(os.path.join(HERE, "*.txt")):
    if fn.endswith("questions_v2.txt"):
        continue
    cur, buf = None, []
    head = open(fn, encoding="utf-8").readline()
    m = re.match(r"# (.*?) — case_id (\S+)", head)
    case_name, case_id = m.group(1), m.group(2)
    for line in open(fn, encoding="utf-8"):
        h = re.match(r"=== (\S+) \(chunk (\d+), page (\S+)\) ===", line)
        if h:
            if cur:
                text[cur] = "".join(buf)
            cur, buf = h.group(1), []
            case_of[cur], chunk_of[cur], page_of[cur] = (case_id, case_name), int(h.group(2)), h.group(3)
        elif cur:
            buf.append(line)
    if cur:
        text[cur] = "".join(buf)

questions = [l.rstrip("\n").split("\t", 1) for l in open(os.path.join(HERE, "questions_v2.txt"), encoding="utf-8") if l.strip()]
qids = [q for q, _ in questions]

labels, failures, reads = [], [], {}
# Reviewed and removed (only imply the parties; neither names them nor gives the composition rule).
EXCLUDE = {("rc01", "upload_c27d8f9d-bde1-464a-a187-26d10e837385_6b976662__chunk_370"), ("rc01", "upload_c27d8f9d-bde1-464a-a187-26d10e837385_6b976662__chunk_374")}
for fn in sorted(glob.glob(os.path.join(HERE, "labels_*.json"))):
    data = json.load(open(fn, encoding="utf-8"))
    reads[os.path.basename(fn)] = data.get("passages_read")
    for lab in data.get("labels", []):
        pid, qid, quote = lab.get("passage_id"), lab.get("question_id"), lab.get("quote", "")
        problem = None
        if qid not in qids:
            problem = "unknown question id"
        elif pid not in text:
            problem = "unknown passage id"
        elif norm(quote) not in norm(text[pid]):
            problem = "quote not found in passage"
        if (qid, pid) in EXCLUDE:
            continue
        rec = {**lab, "source_file": os.path.basename(fn)}
        (failures if problem else labels).append({**rec, "problem": problem} if problem else rec)

print("label files:", reads)
print(f"verified labels: {len(labels)}; failed: {len(failures)}")
for f in failures:
    print("  FAIL", f["source_file"], f["question_id"], f["passage_id"], "-", f["problem"], "|", f.get("quote", "")[:80])

by_q = {q: [] for q in qids}
for lab in labels:
    if lab["passage_id"] not in [x["passage_id"] for x in by_q[lab["question_id"]]]:
        by_q[lab["question_id"]].append(lab)
for q in qids:
    ids = by_q[q]
    cases = sorted({case_of[x["passage_id"]][1] for x in ids})
    print(f"{q}: {len(ids)} passages {sorted(chunk_of[x['passage_id']] for x in ids)} {cases}")
empty = [q for q in qids if not by_q[q]]
print("questions with no verified label:", empty)

if "--write" in sys.argv:
    out = sys.argv[sys.argv.index("--write") + 1]
    os.makedirs(out, exist_ok=True)
    YEARS = {"Prakash Singh": "2006", "R.C. Poudyal": "1993", "Arnesh Kumar": "2014", "D.K. Basu": "1996"}
    def label_case(name):
        y = next((v for k, v in YEARS.items() if name.startswith(k)), "")
        return f"{name} ({y})" if y else name
    qs = []
    for q, question in questions:
        ids = sorted(by_q[q], key=lambda x: (case_of[x["passage_id"]][0], chunk_of[x["passage_id"]]))
        srcs = sorted({case_of[x["passage_id"]] for x in ids})
        qs.append({
            "id": q, "question": question,
            "relevant_passage_ids": [x["passage_id"] for x in ids],
            "case_id": None,
            "source_case_ids": [c for c, _ in srcs],
            "source_cases": [label_case(n) for _, n in srcs],
            "notes": "Verified against passage text: " + "; ".join(
                f"#{chunk_of[x['passage_id']]}: {x['why']}" for x in ids),
        })
    dataset = {
        "name": "chronolegal-retrieval-2026-10-12-v2",
        "version": "2",
        "description": (
            "30 legal research questions written by the ChronoLegal team over the four judgments in the library "
            "(Prakash Singh 2006, R.C. Poudyal 1993, Arnesh Kumar 2014, D.K. Basu 1996; 1,311 passages). "
            "Relevance labels were assigned by Claude (AI assistant) reading every passage of all four judgments "
            "in order, independently of any retrieval run; no system ranking or keyword search was used to choose "
            "labels. Every label carries a verbatim quote that was checked against the passage text "
            "(labels_audit.csv). A passage is relevant if it contains a substantive part of the answer; passages "
            "overlap, so an answer split across a boundary marks both. Questions about what a named judge or the "
            "majority held are labelled only with passages from that opinion. All questions search the whole "
            "corpus (case_id null). Labels should be reviewed by a human before the results are relied on."),
        "questions": qs,
    }
    with open(os.path.join(out, "questions.json"), "w", encoding="utf-8") as f:
        json.dump(dataset, f, indent=1, ensure_ascii=False)
    with open(os.path.join(out, "labels_audit.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "passage_id", "case", "chunk", "page", "quote", "why", "reader_file"])
        for q in qids:
            for x in by_q[q]:
                pid = x["passage_id"]
                w.writerow([q, pid, case_of[pid][1], chunk_of[pid], page_of[pid], x["quote"], x["why"], x["source_file"]])
    print("written to", out)
