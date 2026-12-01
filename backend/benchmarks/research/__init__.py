"""Research evaluation for the temporal and verification extensions.

data/            gold annotations (DRAFT, AI-prepared; see each file's header)
synthetic.py     generator of synthetic judgments with known events/relations
metrics.py       P/R/F1, macro-F1, event alignment
eval_temporal.py event extraction, relation classification, temporal QA
eval_verification.py  claim verification (NLI vs lexical)
ablation.py      end-to-end ablation over the five system configurations
report.py        tables (markdown/CSV) and SVG charts from the outputs

Run everything with scripts/run_research_eval.py.
"""
