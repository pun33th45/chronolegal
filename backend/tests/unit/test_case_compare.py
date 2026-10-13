"""Grounded case comparison and research-stage statuses (mocked Chroma,
retrieval, reranker and LLM — no database, no network).

Regression: a broad question ("how do these cases differ from each other")
matches no single passage, so question-only retrieval + an evidence gate
refused it. Each judgment is now represented by passages chosen for what
they are (title page, facts, issue, reasoning, decision, directions), with
question-matched passages added on top."""

from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

import pytest

from app.services.ai.prompt_templates import COMPARE_TRY_SPECIFIC
from app.services.ai.rag_pipeline import RAGPipeline

CASE_A = {"case_id": "case-a", "case_name": "Arnesh Kumar v. State of Bihar"}
CASE_B = {"case_id": "case-b", "case_name": "D.K. Basu v. State of West Bengal"}

CHUNKS = {
    cid: [
        f"{cid} title page: IN THE SUPREME COURT OF INDIA",
        f"{cid} facts: the petitioner apprehends his arrest",
        f"{cid} more facts about the complaint",
        f"{cid} the question that arises for consideration is whether arrest was necessary",
        f"{cid} in our view the power of arrest must be exercised with care",
        f"{cid} we give the following directions: (1) Police shall record reasons (2) Magistrate shall peruse",
        f"{cid} (3) Copies shall be sent to the Magistrate",
        f"{cid} In the result, we allow this appeal with the directions aforesaid",
        f"{cid} we record our appreciation for counsel",
        f"{cid} the arrest memo must be attested by a witness",
    ]
    for cid in ("case-a", "case-b")
}
# For the question, chunk 9 (no aspect picks it) is relevant; chunk 8 is not.
QUESTION_HITS = {"how do the arrest safeguards differ?": {9: 0.9, 8: 0.05}}
PROBES = {probe for _, probe in __import__("app.services.ai.compare_evidence", fromlist=["ASPECTS"]).ASPECTS}


def _case_of(where):
    v = where["case_id"]
    return v["$eq"] if isinstance(v, dict) else v


class FakeCollection:
    def __init__(self, chunks):
        self.chunks = chunks

    def get(self, where, include):
        docs = self.chunks.get(where["case_id"], [])
        return {"documents": docs, "metadatas": [{"case_id": where["case_id"], "chunk_index": i, "page_number": i + 1} for i in range(len(docs))]}


def _pipeline(chunks=CHUNKS, answers=("### Case A\nArrest needs reasons [2].\n### Case B\nRequirements issued [9].",)):
    p = RAGPipeline()
    p._embedder = AsyncMock()
    p._embedder.collection = FakeCollection(chunks)

    async def similarity_search(query, n_results, where=None):
        cid = _case_of(where)
        docs = chunks.get(cid, [])
        order = list(range(len(docs)))[::-1][:n_results]
        return {
            "ids": [[f"{cid}__chunk_{i}" for i in order]],
            "documents": [[docs[i] for i in order]],
            "metadatas": [[{"case_id": cid, "chunk_index": i} for i in order]],
            "distances": [[0.1] * len(order)],
        }

    p._embedder.similarity_search.side_effect = similarity_search

    async def rerank(query, documents, top_k=None):
        if query in PROBES:  # aspect probes: first candidate wins
            scored = [(i, 0.9 - 0.01 * i) for i in range(len(documents))]
        else:  # questions: only listed chunks are relevant; a broad question matches nothing
            hits = QUESTION_HITS.get(query, {})
            scored = [(i, hits.get(int(d.split("#")[-1]) if "#" in d else _idx(d), 0.01)) for i, d in enumerate(documents)]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k] if top_k else scored

    p._reranker = AsyncMock()
    p._reranker.rerank.side_effect = rerank
    stack = ExitStack()
    stack.enter_context(patch("app.services.ai.rag_pipeline.rewrite_query", new=AsyncMock(side_effect=lambda q, case_name=None: q)))
    gen = stack.enter_context(patch("app.services.ai.rag_pipeline.generate_text", new=AsyncMock(side_effect=list(answers))))
    return p, gen, stack


def _idx(doc: str) -> int:
    cid = doc.split(" ")[0]
    return CHUNKS[cid].index(doc)


async def test_broad_question_produces_a_comparison_from_both_judgments():
    p, gen, stack = _pipeline()
    with stack:
        res = await p.compare(CASE_A, CASE_B, "how do these cases differ from each other")
    assert res.sufficient_context is True
    by_case = {c.case_id for c in res.citations}
    assert by_case == {"case-a", "case-b"}
    prompt = gen.await_args.args[0]
    for label in ("Case A: Arnesh Kumar v. State of Bihar — title page", "— facts", "— issue",
                  "— reasoning", "— decision", "— directions", "Case B: D.K. Basu v. State of West Bengal"):
        assert label in prompt


async def test_no_question_still_compares():
    p, gen, stack = _pipeline()
    with stack:
        res = await p.compare(CASE_A, CASE_B, None)
    assert res.sufficient_context is True
    assert "your question" not in gen.await_args.args[0]


async def test_specific_question_adds_matching_passages_above_the_floor_only():
    chunks = {cid: [f"{d} #{i}" for i, d in enumerate(docs)] for cid, docs in CHUNKS.items()}
    # Case A: 8 aspect passages + 1 question passage = documents 1-9; Case B starts at 10.
    p, gen, stack = _pipeline(chunks=chunks, answers=("### Case A\nMemo [9].\n### Case B\nMemo [10].",))
    with stack:
        res = await p.compare(CASE_A, CASE_B, "how do the arrest safeguards differ?")
    prompt = gen.await_args.args[0]
    assert res.sufficient_context is True
    # chunk 9 scores 0.9 for the question and no aspect chose it -> added
    # (each passage is a fenced <document> block: header line, "---", then the text)
    assert "— your question\n---\ncase-a the arrest memo must be attested by a witness #9" in prompt
    # chunk 8 scores 0.05 (< floor) and no aspect picks it -> not added;
    # exactly one question passage (chunk 9) per judgment
    assert "#8" not in prompt
    assert prompt.count("— your question\n") == 2


async def test_every_retrieval_is_filtered_to_its_own_case():
    p, _, stack = _pipeline()
    with stack:
        res = await p.compare(CASE_A, CASE_B, "how do these cases differ?")
    cases = {_case_of(c.kwargs["where"]) for c in p._embedder.similarity_search.call_args_list}
    assert cases == {"case-a", "case-b"}
    for c in res.citations:
        assert c.chunk_id.startswith(f"{c.case_id}__chunk_") and c.content.startswith(c.case_id)
    assert [c.rank for c in res.citations] == list(range(1, len(res.citations) + 1))


async def test_judgment_without_text_is_named_and_no_llm_call_is_made():
    p, gen, stack = _pipeline(chunks={"case-a": CHUNKS["case-a"], "case-b": []})
    with stack:
        res = await p.compare(CASE_A, CASE_B, None)
    assert res.sufficient_context is False and res.citations == []
    assert "D.K. Basu v. State of West Bengal" in res.answer and "no indexed text" in res.answer
    gen.assert_not_awaited()


async def test_one_sided_citations_trigger_a_retry():
    p, gen, stack = _pipeline(answers=("Case A only [1].", "### Case A\nX [1].\n### Case B\nY [9]."))
    with stack:
        res = await p.compare(CASE_A, CASE_B, None)
    assert gen.await_count == 2
    assert "REMINDER" in gen.await_args_list[1].args[0]
    assert res.sufficient_context is True and "[9]" in res.answer


async def test_model_declining_twice_gives_guidance_not_a_dead_end():
    no = "I couldn't find enough evidence in the selected judgments to make a reliable comparison."
    p, gen, stack = _pipeline(answers=(no, no))
    with stack:
        res = await p.compare(CASE_A, CASE_B, None)
    assert res.sufficient_context is False and res.answer == COMPARE_TRY_SPECIFIC
    assert "more specific question" in res.answer


async def test_out_of_range_citation_markers_are_dropped():
    p, _, stack = _pipeline(answers=("Case A held X [1]. Case B held Y [9]. Bogus [99].",))
    with stack:
        res = await p.compare(CASE_A, CASE_B, None)
    assert "[99]" not in res.answer and "[1]" in res.answer


@pytest.mark.asyncio
async def test_stream_emits_real_stage_statuses_in_order():
    async def fake_stream(*_args, **_kwargs):
        yield "Answer [1]."

    with (
        patch("app.services.ai.rag_pipeline.rewrite_query", new=AsyncMock(return_value="q")),
        patch("app.services.ai.rag_pipeline.EmbeddingService") as MockEmbed,
        patch("app.services.ai.rag_pipeline.Reranker") as MockReranker,
        patch("app.services.ai.rag_pipeline.stream_text", new=fake_stream),
    ):
        MockEmbed.return_value.similarity_search = AsyncMock(
            return_value={
                "documents": [["passage"]],
                "metadatas": [[{"case_id": "c", "case_name": "C", "chunk_index": 3}]],
                "distances": [[0.1]],
            }
        )
        MockReranker.return_value.rerank = AsyncMock(return_value=[(0, 0.9)])
        events = [e async for e in RAGPipeline().stream("question")]

    statuses = [e.content for e in events if e.type == "status"]
    assert statuses == ["understanding", "retrieving", "reranking", "generating"]
    kinds = [e.type for e in events]
    assert kinds.index("citation") < kinds.index("text")
    citation = next(e for e in events if e.type == "citation").citations[0]
    assert citation.chunk_id == "c__chunk_3"


def test_structural_picks_follow_the_judgment_layout():
    from app.services.ai.compare_evidence import structural_picks

    chunks = [(d, {"chunk_index": i}) for i, d in enumerate(CHUNKS["case-a"])]
    picks = structural_picks(chunks)
    assert picks[0] == "title page"
    assert picks[1] == picks[2] == "facts"
    assert picks[3] == "issue"            # "the question that arises for consideration"
    assert picks[5] == picks[6] == "directions"  # list introduction + the next passage
    assert picks[7] == "decision"         # last passage with operative wording, not the closing remarks
    assert 8 not in picks and 9 not in picks


def test_no_directions_aspect_without_a_directions_list():
    from app.services.ai.compare_evidence import structural_picks

    chunks = [(d, {"chunk_index": i}) for i, d in enumerate(["title", "facts", "more", "we dismiss this appeal"])]
    assert "directions" not in structural_picks(chunks).values()


async def test_citation_ranges_are_expanded_and_roles_recorded():
    # en-dash and non-breaking hyphen ranges, as the model writes them
    p, _, stack = _pipeline(answers=("### Case A\nHeld X [1‑3].\n### Case B\nHeld Y [9–10, 12].",))
    with stack:
        res = await p.compare(CASE_A, CASE_B, None)
    assert "[1,2,3]" in res.answer and "[9,10,12]" in res.answer
    roles = {c.selected_for for c in res.citations}
    assert {"title page", "facts", "issue", "reasoning", "decision", "directions"} <= roles
