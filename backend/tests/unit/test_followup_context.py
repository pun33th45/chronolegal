"""Follow-up chat questions and conversation context.

Regression (browser QA, 2026-12-03): after "What safeguards must the police
follow when arresting a person?", the follow-up "Which judgment laid down
these requirements, and in which year?" was answered "The uploaded legal
corpus does not contain sufficient evidence to answer this question." — 3 of
3 times.

Root cause: history reached only the final answer prompt. Rewriting,
retrieval, reranking and the evidence gate saw the bare follow-up ("these
requirements" refers to nothing); its best reranker score was 0.254 against a
0.6 gate (0.976 with the previous question), so the gate refused before the
history was used.

Fix: rewrite_query(..., history=...) makes the follow-up self-contained in
the same LLM call, and retrieval / reranking use that rewrite. The answer
prompt and claim verification keep the user's own question.

These tests run the real rewrite_query and RAGPipeline.stream()/run() with
the LLMs, the vector store and the cross-encoder replaced by stubs. The
stub reranker scores a passage high only when the query names the topic
(as the real scores above did), so the gate decides as it did in the browser.
"""

import hashlib
from types import SimpleNamespace

import pytest

from app.services.ai import query_rewriter as qr
from app.services.ai import rag_pipeline as rp

REFUSAL = "The uploaded legal corpus does not contain sufficient evidence to answer this question."

ARREST_Q = "What safeguards must the police follow when arresting a person?"
ARREST_A = (
    "The police must prepare a memo of arrest attested by a witness [1] and inform a "
    "relative or friend of the arrest [2]."
)
WHICH_JUDGMENT = "Which judgment laid down these requirements, and in which year?"
DK_BASU_A = "These requirements were laid down in D.K. Basu v. State of West Bengal (1996) [1]."

PASSAGES = {
    "arrest": (
        "The police personnel carrying out the arrest shall prepare a memo of arrest at the time "
        "of arrest, attested by at least one witness.",
        {"case_id": "dk", "case_name": "D.K. Basu v. State of West Bengal", "chunk_index": 36,
         "court": "Supreme Court of India", "date": "1996-12-18"},
    ),
    "detention": (
        "The petitioner was detained in jail for over 14 years after his acquittal; the State was "
        "directed to pay compensation.",
        {"case_id": "rs", "case_name": "Rudul Sah v. State of Bihar", "chunk_index": 4,
         "court": "Supreme Court of India", "date": "1983-08-01"},
    ),
}

# What a rewriting LLM does with each follow-up once it can see the
# conversation (the live model's behaviour is checked in the isolated browser
# re-test; here only the plumbing is under test).
RESOLVED = {
    WHICH_JUDGMENT: "Indian Supreme Court judgment that laid down police arrest safeguards memo of arrest, year",
    "When was that case decided?": "date of decision D.K. Basu v. State of West Bengal arrest safeguards",
    "What happened next?": "Rudul Sah v. State of Bihar detention after acquittal subsequent events compensation",
    "Did it also require informing a relative?": "D.K. Basu arrest safeguards requirement to inform relative or friend of arrest",
}


def msg(role, content):
    return SimpleNamespace(role=role, content=content)


ARREST_HISTORY = [msg("user", ARREST_Q), msg("assistant", ARREST_A)]


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value
        return True


def _instrument(monkeypatch, *, verification=False):
    seen = {"rewrite_prompts": [], "retrieve": [], "rerank_queries": [], "answer_prompts": [], "verify": []}
    cache = FakeCache()
    monkeypatch.setattr(qr, "cache", cache)
    monkeypatch.setattr(rp, "cache", cache)

    async def fake_rewrite_llm(prompt, *a, **k):
        seen["rewrite_prompts"].append(prompt)
        question = prompt.rsplit("Original question: ", 1)[1].split("\n", 1)[0]
        if "Earlier in this conversation" in prompt and question in RESOLVED:
            conversation = prompt.split("Earlier in this conversation", 1)[1].split("Original question:", 1)[0]
            if question == WHICH_JUDGMENT and "Rudul Sah" in conversation:
                return "judgment Rudul Sah v. State of Bihar detention after acquittal compensation year"
            return RESOLVED[question]
        return f"{question} Indian law"  # self-contained: only the usual legal expansion

    async def fake_retrieve(self, query, rewritten, filters):
        seen["retrieve"].append((query, rewritten))
        text = f"{query} {rewritten}".lower()
        keys = [k for k in PASSAGES if k in text or (k == "detention" and "rudul" in text)] or list(PASSAGES)
        return [PASSAGES[k][0] for k in keys], [PASSAGES[k][1] for k in keys]

    class FakeReranker:
        async def rerank(self, query, documents, top_k=None):
            seen["rerank_queries"].append(query)
            q = query.lower()
            scored = [
                (i, 0.95 if ("arrest" in q and "arrest" in d) or (("rudul" in q or "detention" in q) and "detained" in d) else 0.25)
                for i, d in enumerate(documents)
            ]
            return sorted(scored, key=lambda s: s[1], reverse=True)[: top_k or len(scored)]

    async def fake_answer_stream(prompt, system_prompt=None):
        seen["answer_prompts"].append(prompt)
        yield DK_BASU_A

    async def fake_answer(prompt, system_prompt=None):
        seen["answer_prompts"].append(prompt)
        return DK_BASU_A

    async def fake_verify(self, answer, passages, temporal=None):
        seen["verify"].append((answer, [doc for _, doc, _ in passages]))
        return {"verified_answer": answer, "claims": []}

    async def no_temporal(self, *a, **k):
        return None

    monkeypatch.setattr(qr, "generate_text", fake_rewrite_llm)
    monkeypatch.setattr(rp, "stream_text", fake_answer_stream)
    monkeypatch.setattr(rp, "generate_text", fake_answer)
    monkeypatch.setattr(rp.RAGPipeline, "_retrieve_candidates", fake_retrieve)
    monkeypatch.setattr(rp.RAGPipeline, "reranker", property(lambda self: FakeReranker()))
    monkeypatch.setattr(rp.RAGPipeline, "_fuse_results", lambda self, q, docs, order: order)
    monkeypatch.setattr(rp.RAGPipeline, "_rerank_pool", lambda self, d, m, f: (d, m))
    monkeypatch.setattr(rp.RAGPipeline, "_temporal_analysis", no_temporal)
    monkeypatch.setattr(rp.RAGPipeline, "_verify", fake_verify)
    features = rp.PipelineFeatures(temporal_graph=False, temporal_reasoning=False, verification=verification)
    return rp.RAGPipeline(features=features), seen, cache


async def _stream(pipeline, query, history):
    return [c async for c in pipeline.stream(query=query, conversation_history=history)]


def _text(chunks):
    return "".join(c.content for c in chunks if c.type == "text")


def _question_line(prompt):
    return prompt.rsplit("USER QUESTION: ", 1)[1].split("\n", 1)[0]


# --- the reported failure ------------------------------------------------

async def test_followup_retrieval_sees_conversation_context(monkeypatch):
    """Formerly a strict xfail: retrieval for the follow-up now carries the
    topic of the previous turn."""
    pipeline, seen, _ = _instrument(monkeypatch)
    await _stream(pipeline, WHICH_JUDGMENT, ARREST_HISTORY)
    query, rewritten = seen["retrieve"][0]
    # Searched as the previous question + the follow-up (not its bare words),
    # alongside the history-aware rewrite; reranking uses the same pair.
    assert query == f"{ARREST_Q} {WHICH_JUDGMENT}"
    assert "arrest" in rewritten.lower()
    assert seen["rerank_queries"][:2] == [query, rewritten]


async def test_followup_about_previous_requirements_is_answered_not_refused(monkeypatch):
    pipeline, seen, _ = _instrument(monkeypatch)
    chunks = await _stream(pipeline, WHICH_JUDGMENT, ARREST_HISTORY)
    assert _text(chunks) == DK_BASU_A
    assert REFUSAL not in _text(chunks)
    # The rewriter was shown the earlier question and answer (citation markers removed).
    prompt = seen["rewrite_prompts"][0]
    assert f"USER: {ARREST_Q}" in prompt
    assert "ASSISTANT: The police must prepare a memo of arrest attested by a witness and inform" in prompt
    assert "[1]" not in prompt.split("Earlier in this conversation", 1)[1].split("Original question:", 1)[0]


async def test_same_followup_without_history_is_still_refused(monkeypatch):
    """The fix does not lower the bar: alone, the follow-up has no topic and
    the gate refuses it as before."""
    pipeline, seen, _ = _instrument(monkeypatch)
    chunks = await _stream(pipeline, WHICH_JUDGMENT, [])
    assert _text(chunks) == REFUSAL
    assert seen["answer_prompts"] == []
    assert "Earlier in this conversation" not in seen["rewrite_prompts"][0]


# --- answer generation, citations and verification keep the user's question

async def test_answer_prompt_and_verification_use_the_original_question(monkeypatch):
    pipeline, seen, _ = _instrument(monkeypatch, verification=True)
    chunks = await _stream(pipeline, WHICH_JUDGMENT, ARREST_HISTORY)
    prompt = seen["answer_prompts"][0]
    assert _question_line(prompt) == WHICH_JUDGMENT  # not the rewrite
    assert RESOLVED[WHICH_JUDGMENT] not in prompt
    assert ARREST_Q in prompt  # history still given to the answer model, as before
    # Citations are the retrieved evidence, and verification checks the
    # answer against exactly the passages that were cited.
    citations = next(c.citations for c in chunks if c.type == "citation")
    assert [c.case_name for c in citations] == ["D.K. Basu v. State of West Bengal"]
    assert citations[0].similarity_score >= 0.6
    answer, verified_against = seen["verify"][0]
    assert answer == DK_BASU_A
    assert verified_against == [PASSAGES["arrest"][0]]
    assert any(c.type == "verification" for c in chunks)


# --- kinds of reference ---------------------------------------------------

async def test_that_case_resolves_from_the_judgment_named_in_the_previous_answer(monkeypatch):
    history = ARREST_HISTORY + [msg("user", WHICH_JUDGMENT), msg("assistant", DK_BASU_A)]
    pipeline, seen, _ = _instrument(monkeypatch)
    chunks = await _stream(pipeline, "When was that case decided?", history)
    prompt = seen["rewrite_prompts"][0]
    assert "ASSISTANT: These requirements were laid down in D.K. Basu v. State of West Bengal (1996)." in prompt
    assert "d.k. basu" in seen["retrieve"][0][1].lower()
    assert REFUSAL not in _text(chunks)


async def test_what_happened_next_resolves_from_the_earlier_topic(monkeypatch):
    history = [
        msg("user", "Why was Rudul Sah kept in jail after his acquittal?"),
        msg("assistant", "He remained in detention for over 14 years after acquittal because he was said to be insane [1]."),
    ]
    pipeline, seen, _ = _instrument(monkeypatch)
    chunks = await _stream(pipeline, "What happened next?", history)
    assert "Rudul Sah" in seen["rewrite_prompts"][0]
    assert "rudul sah" in seen["retrieve"][0][1].lower()
    assert REFUSAL not in _text(chunks)


async def test_pronoun_refers_back_across_several_turns(monkeypatch):
    """Three earlier questions are shown, so a reference to the first topic
    still resolves after an intervening turn."""
    history = [
        msg("user", ARREST_Q), msg("assistant", ARREST_A),
        msg("user", WHICH_JUDGMENT), msg("assistant", DK_BASU_A),
        msg("user", "Is a memo of arrest mandatory?"), msg("assistant", "Yes, the memo must be prepared at the time of arrest [1]."),
    ]
    pipeline, seen, _ = _instrument(monkeypatch)
    await _stream(pipeline, "Did it also require informing a relative?", history)
    prompt = seen["rewrite_prompts"][0]
    for q in (ARREST_Q, WHICH_JUDGMENT, "Is a memo of arrest mandatory?"):
        assert f"USER: {q}" in prompt
    # Only the latest answer is shown, not every answer.
    assert "ASSISTANT: Yes, the memo must be prepared at the time of arrest." in prompt
    assert DK_BASU_A.split(" [", 1)[0] not in prompt
    assert "relative" in seen["retrieve"][0][1].lower()


async def test_self_contained_question_after_a_conversation_is_not_dragged_back(monkeypatch):
    """A new, self-contained question keeps its own topic (the rewriter is
    told to ignore the conversation then)."""
    pipeline, seen, _ = _instrument(monkeypatch)
    q = "Why was Rudul Sah detained after his acquittal?"
    chunks = await _stream(pipeline, q, ARREST_HISTORY)
    assert seen["retrieve"][0] == (q, f"{q} Indian law")
    assert "arrest" not in seen["retrieve"][0][1].lower()
    citations = next(c.citations for c in chunks if c.type == "citation")
    assert [c.case_name for c in citations] == ["Rudul Sah v. State of Bihar"]
    assert "If the question is already self-contained or changes topic, ignore the conversation" in seen["rewrite_prompts"][0]


# --- single-turn behaviour is unchanged -------------------------------------

@pytest.mark.parametrize("history", [None, [], [msg("assistant", "")], [msg("system", "hello")]])
async def test_no_usable_history_calls_rewrite_exactly_as_before(monkeypatch, history):
    pipeline, seen, _ = _instrument(monkeypatch)
    calls = []

    async def spy_rewrite(query, case_name=None, **kwargs):
        calls.append((query, case_name, kwargs))
        return "single-turn rewrite"

    monkeypatch.setattr(rp, "rewrite_query", spy_rewrite)
    await _stream(pipeline, ARREST_Q, history)
    assert calls == [(ARREST_Q, None, {})]  # no history argument at all
    assert seen["retrieve"] == [(ARREST_Q, "single-turn rewrite")]  # searched exactly as before
    assert seen["rerank_queries"][:2] == [ARREST_Q, "single-turn rewrite"]


def test_single_turn_answer_cache_key_is_unchanged():
    """Benchmarks and single-turn chat (no history) keep their exact keys."""
    import json

    old = "rag:" + hashlib.md5(
        json.dumps({"q": ARREST_Q, "k": 5, "f": {"case_id": "dk"}, "x": "g1r1v1"}, sort_keys=True).encode()
    ).hexdigest()
    assert rp.RAGPipeline._cache_key(ARREST_Q, 5, {"case_id": "dk"}, "g1r1v1") == old
    assert rp.RAGPipeline._cache_key(ARREST_Q, 5, {"case_id": "dk"}, "g1r1v1", history="") == old
    assert rp.RAGPipeline._cache_key(ARREST_Q, 5, {"case_id": "dk"}, "g1r1v1", history="USER: x") != old


# --- run() and caches --------------------------------------------------------

async def test_run_answers_follow_up_and_caches_per_conversation(monkeypatch):
    pipeline, seen, cache = _instrument(monkeypatch)
    other_history = [
        msg("user", "Why was Rudul Sah kept in jail after his acquittal?"),
        msg("assistant", "He was detained for over 14 years [1]."),
    ]

    r1 = await pipeline.run(query=WHICH_JUDGMENT, conversation_history=ARREST_HISTORY)
    assert r1.sufficient_context and r1.answer == DK_BASU_A
    assert "arrest" in r1.rewritten_query.lower()
    assert _question_line(seen["answer_prompts"][0]) == WHICH_JUDGMENT

    # Same words in another conversation: its own rewrite and its own answer,
    # never r1's cached ones.
    r2 = await pipeline.run(query=WHICH_JUDGMENT, conversation_history=other_history)
    assert len(seen["rewrite_prompts"]) == 2 and len(seen["answer_prompts"]) == 2
    assert "rudul sah" in r2.rewritten_query.lower() and "arrest" not in r2.rewritten_query.lower()
    assert [c.case_name for c in r2.citations] == ["Rudul Sah v. State of Bihar"]

    # The same conversation again: served from the caches, no further LLM calls.
    r3 = await pipeline.run(query=WHICH_JUDGMENT, conversation_history=ARREST_HISTORY)
    assert r3.answer == r1.answer and r3.rewritten_query == r1.rewritten_query
    assert len(seen["rewrite_prompts"]) == 2 and len(seen["answer_prompts"]) == 2

    assert len([k for k in cache.store if k.startswith("rag:")]) == 2
    assert len([k for k in cache.store if k.startswith("query_rewrite:")]) == 2


async def test_rewrite_is_cached_per_conversation_with_one_llm_call_each(monkeypatch):
    _, seen, cache = _instrument(monkeypatch)
    other = [msg("user", "Why was Rudul Sah kept in jail?"), msg("assistant", "He was detained [1].")]
    a1 = await qr.rewrite_query(WHICH_JUDGMENT, history=ARREST_HISTORY)
    a2 = await qr.rewrite_query(WHICH_JUDGMENT, history=ARREST_HISTORY)
    b = await qr.rewrite_query(WHICH_JUDGMENT, history=other)
    plain = await qr.rewrite_query(WHICH_JUDGMENT)
    assert a1 == a2 and a1 != b and plain == f"{WHICH_JUDGMENT} Indian law"
    assert len(seen["rewrite_prompts"]) == 3  # a2 came from the cache
    # The single-turn key is the one used before this change.
    old_key = "query_rewrite:" + hashlib.md5(f"\x00{WHICH_JUDGMENT}".encode()).hexdigest()
    assert cache.store[old_key] == f"{WHICH_JUDGMENT} Indian law"
