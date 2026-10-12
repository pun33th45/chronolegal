"""Evidence for comparing two judgments.

Question-only retrieval failed for broad questions ("how do these cases
differ?"): such a question matches no single passage, so the reranker
scored every passage of a judgment near 0 except its title page, the
comparison either failed the evidence gate or reached the model as a title
page plus noise, and the model refused.

So each judgment is represented by passages chosen for what they ARE, not
for how well they match the question:

  title page · facts · issue · reasoning · decision · directions (if any)

Where the judgment's layout reveals a passage's role, it is used directly:
the opening passages state the facts, the passage introducing "the
following directions/requirements" (and the next) holds the directions, the
last passage with operative wording ("in the result", "we allow this
appeal") holds the decision. Measured on real judgments the cross-encoder
scores generic aspect probes near 0 for every passage, so it only picks the
reasoning passage (and the issue when no passage says "the question that
arises"). Passages that match a specific question are added on top.
"""

import asyncio
import re
from dataclasses import dataclass
from typing import Any

ASPECTS: list[tuple[str, str]] = [
    ("facts", "What are the facts of the case and how did the matter come before the court?"),
    ("issue", "What legal question or issue did the court have to decide?"),
    ("reasoning", "What was the court's reasoning and analysis of the law?"),
    ("decision", "What did the court finally decide and order?"),
    ("directions", "What guidelines, requirements or directions did the court lay down?"),
]
_WORDING = {
    "issue": re.compile(
        r"\bquestions?\s+(?:that\s+)?(?:arises?|falls?|for\s+(?:our\s+)?(?:consideration|determination)|before\s+(?:us|this\s+court))"
        r"|\bissues?\b|\bwhether\b", re.I),
    "reasoning": re.compile(
        r"\bin\s+our\s+(?:view|opinion)|\bwe\s+are\s+of\s+the\s+(?:view|opinion)|\bwe\s+hold\b|\bit\s+is\s+(?:well\s+)?settled", re.I),
    "decision": re.compile(
        r"\bin\s+the\s+result\b|\bwe\s+(?:allow|dismiss|dispose)|\b(?:allowed|dismissed|disposed\s+of)\b|\bwe\s+direct\b|\baccordingly\b", re.I),
    "directions": re.compile(r"following\s+(?:directions?|requirements|guidelines|safeguards)|\(\d{1,2}\)\s+[A-Z]", re.I),
}
_DIRECTIONS_LIST = re.compile(r"following\s+(?:directions?|requirements|guidelines|safeguards)", re.I)
CANDIDATES_PER_ASPECT = 16
DENSE_PER_ASPECT = 8
# A question-matched passage is added only if it is at least this relevant
# (reranker 0-1 score); a broad question then adds nothing, a specific one
# adds the passages that actually address it.
QUESTION_PASSAGE_FLOOR = 0.2
MAX_QUESTION_PASSAGES = 3


@dataclass
class Passage:
    text: str
    meta: dict[str, Any]
    aspect: str          # "title page", "facts", …, "your question"
    score: float | None  # reranker score for its aspect/question probe

    @property
    def chunk_index(self) -> int:
        return int(self.meta.get("chunk_index", 0))


async def load_chunks(collection, case_id: str) -> list[tuple[str, dict]]:
    """All of one judgment's passages, in reading order."""
    got = await asyncio.get_running_loop().run_in_executor(
        None, lambda: collection.get(where={"case_id": case_id}, include=["documents", "metadatas"])
    )
    pairs = list(zip(got.get("documents") or [], got.get("metadatas") or []))
    return sorted(pairs, key=lambda p: int((p[1] or {}).get("chunk_index", 0)))


_ISSUE_STRONG = re.compile(
    r"\bquestions?\s+(?:that\s+)?(?:arises?|falls?|for\s+(?:our\s+)?(?:consideration|determination)|before\s+(?:us|this\s+court))"
    r"|\bissues?\s+(?:that\s+)?(?:arises?|for\s+(?:our\s+)?consideration)|\bthe\s+(?:short|only|main|core)\s+question", re.I)
_OPERATIVE = re.compile(
    r"\bin\s+the\s+result\b|\bwe\s+(?:allow|dismiss|dispose\s+of)\b"
    r"|\b(?:appeals?|petitions?)\s+(?:is|are|stands?)\s+(?:allowed|dismissed|disposed)|\bwe\s+direct\b", re.I)


def structural_picks(chunks: list[tuple[str, dict]]) -> dict[int, str]:
    """Passages whose role the judgment's own layout reveals reliably:
    {chunk position: aspect}. The cross-encoder scores generic aspect probes
    near 0 for every passage, so it is only used where there is no layout
    signal (reasoning, and issue when no "question that arises" passage)."""
    n = len(chunks)
    picks: dict[int, str] = {0: "title page"}
    for i in range(1, min(n, 3)):
        picks.setdefault(i, "facts")
    intro = [i for i, (d, _) in enumerate(chunks) if i > 0 and _DIRECTIONS_LIST.search(d)]
    if intro:
        last = intro[-1]
        picks[last] = "directions"
        if last + 1 < n:
            picks.setdefault(last + 1, "directions")
    for i in range(n - 1, 0, -1):
        if _OPERATIVE.search(chunks[i][0]) and i not in picks:
            picks[i] = "decision"
            break
    else:
        if n > 1 and (n - 1) not in picks:
            picks[n - 1] = "decision"
    for i, (d, _) in enumerate(chunks):
        if i > 0 and i not in picks and _ISSUE_STRONG.search(d):
            picks[i] = "issue"
            break
    return picks


async def representative_passages(
    case_id: str, chunks: list[tuple[str, dict]], embedder, reranker
) -> list[Passage]:
    if not chunks:
        return []
    picks = structural_picks(chunks)
    chosen = {i: Passage(chunks[i][0], chunks[i][1] or {}, aspect, None) for i, aspect in picks.items()}
    index_of = {(m or {}).get("chunk_index", i): i for i, (_, m) in enumerate(chunks)}

    # Aspects without a layout signal: dense retrieval with the aspect probe,
    # plus wording matches, ranked by the cross-encoder.
    for aspect, probe in ASPECTS:
        if aspect in picks.values():
            continue
        raw = await embedder.similarity_search(query=probe, n_results=DENSE_PER_ASPECT, where={"case_id": case_id})
        dense = [index_of[m.get("chunk_index")] for m in (raw.get("metadatas") or [[]])[0]
                 if m and m.get("chunk_index") in index_of]
        pattern = _WORDING.get(aspect)
        wording = [i for i, (d, _) in enumerate(chunks) if pattern and pattern.search(d)]
        cands = [i for i in dict.fromkeys(wording + dense) if i > 0 and i not in chosen][:CANDIDATES_PER_ASPECT]
        if aspect == "directions" or not cands:
            continue  # directions come only from an actual list (see structural_picks)
        ranked = await reranker.rerank(probe, [chunks[i][0] for i in cands])
        pos, score = ranked[0]
        chosen[cands[pos]] = Passage(chunks[cands[pos]][0], chunks[cands[pos]][1] or {}, aspect, round(float(score), 4))
    return [chosen[i] for i in sorted(chosen)]


def question_passages(
    scored: list[tuple[str, dict, float]], already: set[int]
) -> list[Passage]:
    """Question-matched passages worth adding: relevant enough, not the
    title page, not already chosen."""
    out = []
    for doc, meta, score in scored:
        idx = int((meta or {}).get("chunk_index", 0))
        if score < QUESTION_PASSAGE_FLOOR or idx == 0 or idx in already:
            continue
        out.append(Passage(doc, meta or {}, "your question", round(float(score), 4)))
        already.add(idx)
        if len(out) >= MAX_QUESTION_PASSAGES:
            break
    return out
