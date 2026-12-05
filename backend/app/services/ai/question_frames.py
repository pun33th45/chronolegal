"""Attribution questions: "Which judgment laid down X, and in which year?".

The case name and year are answered from the passages' metadata (the
document headers; verification/attribution.py). The question's own frame
("which judgment", "in which year") appears in no passage, and it pulled the
cross-encoder's score for the right D.K. Basu passages from 0.99 (the topic
alone) to 0.51, under the 0.6 relevance gate, so the question was refused
although the judgment was retrieved (docs/research/PHASE_2_ACCURACY.md).

attribution_topic() returns the question without that frame. It is used as
one more reranking query, next to the question and its rewrite (the best
score counts), so the gate checks whether the corpus covers the topic. A
question whose topic the corpus does not cover is still refused. No LLM call.
"""

from __future__ import annotations

import re

_FRAME = re.compile(
    r"\b(?:which|what)\s+(?:supreme\s+court\s+|high\s+court\s+|court\s+)?(?:judgments?|cases?|decisions?|rulings?)"
    r"(?:\s+of\s+the\s+[\w\s]+?court)?(?:\s+(?:first|has|have|had))?(?:\s+(?:that|which))?\b"
    r"|\bin\s+which\s+(?:judgments?|cases?|decisions?)\b"
    r"|,?\s*(?:and\s+)?(?:in\s+)?(?:which|what)\s+year\b"
    r"|,?\s*and\s+when\b"
    r"|\bwhen\s+was\s+(?:it|this|that)\s+(?:decided|delivered|laid\s+down)\b",
    re.I,
)
_ATTRIBUTION = re.compile(r"\b(?:which|what)\s+(?:\w+\s+){0,2}(?:judgments?|cases?|decisions?|rulings?)\b|\bwhich\s+year\b", re.I)


def attribution_topic(question: str | None) -> str | None:
    """The topic of an attribution question, or None for any other question."""
    if not question or not _ATTRIBUTION.search(question):
        return None
    topic = _FRAME.sub(" ", question)
    topic = re.sub(r"\s+([,?.])", r"\1", " ".join(topic.split())).strip(" ,?.")
    if topic == question.strip(" ,?.") or len(topic.split()) < 3:
        return None
    return topic
