"""Tables and charts from the evaluation outputs — nothing here computes or
alters a result; every number is read from the JSON/CSV files in the run
directory. Charts are plain SVG (no plotting dependency)."""

from __future__ import annotations

import csv
import json
from html import escape
from pathlib import Path

PALETTE = ["#2563eb", "#0d9488", "#d97706", "#7c3aed", "#dc2626"]


def bar_chart(title: str, groups: list[str], series: dict[str, list[float | None]], ymax: float = 1.0,
              fmt: str = "{:.2f}") -> str:
    """Grouped bar chart as an SVG string."""
    w, h, left, bottom, top = 760, 340, 56, 70, 40
    plot_w, plot_h = w - left - 20, h - bottom - top
    n_series = len(series)
    gw = plot_w / max(1, len(groups))
    bw = min(34, (gw - 16) / max(1, n_series))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="sans-serif" font-size="11">',
             f'<rect width="{w}" height="{h}" fill="white"/>',
             f'<text x="{w / 2}" y="22" text-anchor="middle" font-size="14" font-weight="600">{escape(title)}</text>']
    for i in range(6):
        v = ymax * i / 5
        y = top + plot_h - plot_h * i / 5
        parts.append(f'<line x1="{left}" x2="{w - 20}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        parts.append(f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end" fill="#6b7280">{fmt.format(v)}</text>')
    for gi, g in enumerate(groups):
        x0 = left + gi * gw + (gw - bw * n_series) / 2
        for si, (name, vals) in enumerate(series.items()):
            v = vals[gi]
            if v is None:
                continue
            bh = plot_h * min(v, ymax) / ymax
            x = x0 + si * bw
            parts.append(f'<rect x="{x:.1f}" y="{top + plot_h - bh:.1f}" width="{bw - 3:.1f}" height="{bh:.1f}" fill="{PALETTE[si % 5]}"/>')
            parts.append(f'<text x="{x + bw / 2 - 1.5:.1f}" y="{top + plot_h - bh - 4:.1f}" text-anchor="middle" font-size="9">{fmt.format(v)}</text>')
        parts.append(f'<text x="{left + gi * gw + gw / 2:.1f}" y="{top + plot_h + 16}" text-anchor="middle">{escape(g)}</text>')
    lx = left
    for si, name in enumerate(series):
        parts.append(f'<rect x="{lx}" y="{h - 26}" width="10" height="10" fill="{PALETTE[si % 5]}"/>')
        parts.append(f'<text x="{lx + 14}" y="{h - 17}">{escape(name)}</text>')
        lx += 14 + 7 * len(name) + 18
    parts.append("</svg>")
    return "\n".join(parts)


def _table(headers: list[str], rows: list[list]) -> str:
    def cell(v):
        if v is None:
            return "—"
        return f"{v:.3f}" if isinstance(v, float) else str(v)

    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows]
    return "\n".join(out)


_GOLD_TITLES = {"event_gold.json": "Events + relations (development)", "heldout_gold.json": "Held-out (Hussainara)",
                "temporal_qa_gold.json": "Temporal questions", "claims_gold.json": "Claims",
                "qa_benchmark.json": "End-to-end questions"}


def label_review_section(data_dir: Path | None = None) -> list[str]:
    """Markdown describing how far the gold labels have been human-reviewed.
    Read from the gold files at report time; 'uncertain' is never counted as reviewed."""
    from benchmarks.research.review import label_status

    st = label_status(data_dir)
    tot = {k: sum(r[k] for r in st.values()) for k in
           ("total", "ai_drafted", "confirmed", "corrected", "uncertain", "unreviewed", "disputed")}
    validated = tot["total"] > 0 and tot["confirmed"] + tot["corrected"] == tot["total"]
    if validated and tot["disputed"]:
        verdict = (f"Every gold label has a human verdict, but reviewers disagree on {tot['disputed']} label(s); "
                   "results are preliminary until those are resolved.")
    elif validated:
        verdict = "Every gold label has been confirmed or corrected by a human reviewer."
    elif tot["confirmed"] + tot["corrected"] + tot["uncertain"] == 0:
        verdict = ("No gold label has been human-reviewed: every result below is measured against AI-drafted "
                   "labels and is preliminary.")
    else:
        verdict = (f"Human review is incomplete: {tot['confirmed'] + tot['corrected']} of {tot['total']} labels are "
                   f"confirmed or corrected; {tot['uncertain']} are marked uncertain and {tot['unreviewed']} are "
                   "unreviewed. Results are preliminary until every label is confirmed or corrected.")
    rows = [[_GOLD_TITLES.get(f, f), r["total"], r["ai_drafted"], r["confirmed"], r["corrected"], r["uncertain"],
             r["unreviewed"], r["disputed"]] for f, r in st.items()]
    rows.append(["**All**", *[tot[k] for k in ("total", "ai_drafted", "confirmed", "corrected", "uncertain",
                                                "unreviewed", "disputed")]])
    return ["## Gold label review status", "", verdict, "",
            _table(["Label set", "Labels", "AI-drafted", "Human-confirmed", "Corrected", "Uncertain", "Unreviewed",
                    "Reviewers disagree"], rows), "",
            "AI-drafted = labels originally written by an AI assistant. Human-confirmed = a reviewer's latest verdict "
            "is `correct`. Corrected = a reviewer marked the label `incorrect` and supplied the fix now in the gold file. "
            "Uncertain = the reviewer could not decide from the evidence; these are not treated as reviewed. "
            "Unreviewed = no human verdict yet. This table shows the gold files as they are when the report is "
            "generated; each result section states the label status recorded when that result was computed.", ""]


def build_report(run_dir: Path, data_dir: Path | None = None) -> Path:
    charts = run_dir / "charts"
    charts.mkdir(parents=True, exist_ok=True)
    md: list[str] = [f"# Research evaluation results — {run_dir.name}",
                     "", "Generated by `scripts/run_research_eval.py report` from the files in this directory.", ""]
    md += label_review_section(data_dir)

    agg = run_dir / "retrieval_baselines" / "aggregate_metrics.csv"
    if agg.exists():
        rows = list(csv.DictReader(agg.open(encoding="utf-8")))
        md += ["## Retrieval (30 questions, 4 judgments' labelled passages, whole-corpus search)", "",
               _table(["System", "Recall@5", "Recall@10", "MRR@10", "nDCG@10", "Median latency (ms)"],
                      [[r["system"], float(r["recall@5"]), float(r["recall@10"]), float(r["mrr@10"]),
                        float(r["ndcg@10"]), float(r["latency_ms_median"])] for r in rows]), ""]
        names = [r["system"] for r in rows]
        (charts / "retrieval.svg").write_text(bar_chart(
            "Retrieval quality by system", ["Recall@5", "Recall@10", "MRR@10", "nDCG@10"],
            {n: [float(r[k]) for k in ("recall@5", "recall@10", "mrr@10", "ndcg@10")] for n, r in zip(names, rows)}),
            encoding="utf-8")
        md += ["![retrieval](charts/retrieval.svg)", ""]

    for name, label in (("temporal_eval_run1.json", "run 1 (before fixes)"), ("temporal_eval.json", "final")):
        p = run_dir / name
        if not p.exists():
            continue
        t = json.loads(p.read_text(encoding="utf-8"))
        r, s = t["real_judgments"], t["synthetic"]

        def row(name, x):
            return [name, x["extraction_micro"]["lenient"]["precision"], x["extraction_micro"]["lenient"]["recall"],
                    x["extraction_micro"]["lenient"]["f1"], x["extraction_micro"]["strict"]["f1"],
                    x["relations"]["accuracy"], x["relations"]["macro_f1"], x["qa"]["accuracy"], x["qa"]["n"]]

        rows = [row("real, development (3 judgments)", r)]
        if "held_out" in t:
            rows.append(row("real, held out (Hussainara)", t["held_out"]))
        rows.append(row(f"synthetic ({s['documents']} docs, seed {s['seed']})", s))
        md += [f"## Temporal modules — {label}", "",
               "Label status when this run was computed: development "
               f"{r.get('annotation_status', 'not recorded')}; held out "
               f"{t.get('held_out', {}).get('annotation_status', 'not recorded')}.", "",
               _table(["Set", "Extraction P (lenient)", "R", "F1", "F1 strict", "Relation acc.", "Relation macro-F1",
                       "Temporal QA acc.", "QA n"], rows), ""]
        md += ["Temporal QA accuracy by question type (real judgments):", "",
               _table(["Type", "n", "Accuracy"], [[k, v["n"], v["accuracy"]] for k, v in r["qa"]["accuracy_by_kind"].items()]),
               "", f"Set answers (before/after/between), micro P/R/F1: {r['qa']['set_answers_micro']['precision']:.3f} / "
               f"{r['qa']['set_answers_micro']['recall']:.3f} / {r['qa']['set_answers_micro']['f1']:.3f}", ""]

    p = run_dir / "verification_eval.json"
    if p.exists():
        v = {k: x for k, x in json.loads(p.read_text(encoding="utf-8")).items() if isinstance(x, dict) and "three_way" in x}
        md += ["## Claim verification (39 claims over real passages)", "",
               _table(["Method", "Accuracy (3-way)", "Macro-F1", "Unsupported P", "Unsupported R", "Unsupported F1",
                       "Supported F1", "ms / claim"],
                      [[k, x["three_way"]["accuracy"], x["three_way"]["macro_f1"], x["unsupported_detection"]["precision"],
                        x["unsupported_detection"]["recall"], x["unsupported_detection"]["f1"],
                        x["supported_detection"]["f1"], x["latency_ms_per_claim"]] for k, x in v.items()]), "",
               "Accuracy by perturbation type:", "",
               _table(["Perturbation", "n", "NLI", "Lexical"],
                      [[k, x["n"], x["accuracy"], v["lexical"]["accuracy_by_perturbation"][k]["accuracy"]]
                       for k, x in v["nli"]["accuracy_by_perturbation"].items()]), ""]
        (charts / "verification.svg").write_text(bar_chart(
            "Claim verification: NLI vs lexical", ["Accuracy", "Macro-F1", "Unsupported F1", "Supported F1"],
            {k: [x["three_way"]["accuracy"], x["three_way"]["macro_f1"], x["unsupported_detection"]["f1"],
                 x["supported_detection"]["f1"]] for k, x in v.items()}), encoding="utf-8")
        md += ["![verification](charts/verification.svg)", ""]

    p = run_dir / "ablation_eval.json"
    if p.exists():
        a = json.loads(p.read_text(encoding="utf-8"))
        s = a["summary"]
        cats = sorted({c for x in s.values() for c in x["accuracy_by_category"]})
        md += [f"## End-to-end ablation ({a['questions']} questions, LLM {a['llm']})", "",
               _table(["Configuration", "Accuracy", *[f"acc. {c}" for c in cats], "Claims", "Claim support rate",
                       "Unsupported claim rate", "Citation correctness", "Median latency (ms)"],
                      [[k, x["accuracy"], *[x["accuracy_by_category"].get(c) for c in cats], x["claims"],
                        x["claim_support_rate"], x["unsupported_claim_rate"], x["citation_correctness"],
                        x["latency_ms_median"]] for k, x in s.items()]), "",
               "Claim support, unsupported-claim rate and citation correctness are measured by the NLI verifier; "
               "for C4/C5 that is the same component that removed unsupported claims, so those three columns are "
               "not independent evidence for C4/C5. Accuracy is scored from the answer text against the expected facts.", "",
               f"Label status when this run was computed: {a.get('annotation_status', 'not recorded')}.", ""]
        (charts / "ablation.svg").write_text(bar_chart(
            "End-to-end accuracy by configuration", cats + ["overall"],
            {k.split("_", 1)[0]: [x["accuracy_by_category"].get(c) for c in cats] + [x["accuracy"]] for k, x in s.items()}),
            encoding="utf-8")
        md += ["![ablation](charts/ablation.svg)", ""]
    out = run_dir / "RESULTS.md"
    out.write_text("\n".join(md), encoding="utf-8")
    return out
