"""Results chart from comparisons.csv (the measured values only).

Two small multiples on one shared 0-1 axis: Experiment A (end-to-end
pipelines) and Experiment B1 (ranking over identical candidates = all
passages). Palette: categorical slots 1-2 of the reference palette, validated
(light surface, CVD and normal-vision separation pass). Writes
results_chart.png and results_chart.svg.
"""
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BM25, HYBRID = "#2a78d6", "#eb6834"
PANELS = [
    ("A_end_to_end_no_rewrite", "A. End-to-end retrieval\n(each system's own candidates; hybrid sees 12)"),
    ("B1_matched_all_passages", "B1. Ranking only\n(both rank the same 238 passages)"),
]
METRICS = ["Recall@5", "Recall@10", "MRR@10"]

rows = list(csv.DictReader(open(ROOT / "comparisons.csv", encoding="utf-8")))
val = {(r["experiment"], r["metric"]): (float(r["bm25"]), float(r["hybrid"])) for r in rows}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True, facecolor=SURFACE)
w, gap = 0.36, 0.02
for ax, (exp, title) in zip(axes, PANELS):
    ax.set_facecolor(SURFACE)
    for i, m in enumerate(METRICS):
        b, h = val[(exp, m)]
        for x, v, color in ((i - w / 2 - gap / 2, b, BM25), (i + w / 2 + gap / 2, h, HYBRID)):
            ax.bar(x, v, width=w, color=color, edgecolor=SURFACE, linewidth=1)
            ax.text(x, v + 0.015, f"{v:.2f}", ha="center", va="bottom", fontsize=9, color=INK2)
    ax.set_xticks(range(len(METRICS)), METRICS, color=INK)
    ax.set_title(title, fontsize=10.5, color=INK, loc="left", pad=10)
    ax.set_ylim(0, 1.0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="both", colors=INK2, length=0)
axes[0].set_ylabel("Score (0-1, higher is better)", color=INK2)
handles = [plt.Rectangle((0, 0), 1, 1, color=BM25), plt.Rectangle((0, 0), 1, 1, color=HYBRID)]
fig.legend(handles, ["BM25 (keyword)", "ChronoLegal hybrid (dense + BM25 RRF + rerank)"], loc="upper center",
           ncol=2, frameon=False, bbox_to_anchor=(0.5, 1.0), labelcolor=INK)
fig.text(0.01, 0.01, "30 questions, 2 judgments (238 passages); query rewrite off. Preliminary: small corpus, AI-assigned labels.",
         fontsize=8.5, color=INK2)
fig.tight_layout(rect=(0, 0.04, 1, 0.92))
for ext in ("png", "svg"):
    fig.savefig(ROOT / f"results_chart.{ext}", dpi=200, facecolor=SURFACE)
print("wrote results_chart.png and results_chart.svg")
