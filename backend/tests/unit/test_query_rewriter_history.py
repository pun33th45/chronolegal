"""rewrite_query's conversation history: what the rewriter is shown, the
fallbacks, and that a call without history is exactly what it was before."""

from types import SimpleNamespace

import pytest

from app.services.ai import query_rewriter as qr

Q1 = "What safeguards must the police follow when arresting a person?"
FOLLOW = "Which judgment laid down these requirements, and in which year?"


def msg(role, content):
    return SimpleNamespace(role=role, content=content)


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=None):
        self.store[key] = value
        return True


@pytest.fixture
def llm(monkeypatch):
    state = {"prompts": [], "reply": "rewritten query", "raise": None}

    async def fake(prompt, *a, **k):
        state["prompts"].append(prompt)
        if state["raise"]:
            raise state["raise"]
        return state["reply"]

    monkeypatch.setattr(qr, "generate_text", fake)
    monkeypatch.setattr(qr, "cache", FakeCache())
    return state


# --- history_context ---------------------------------------------------------

@pytest.mark.parametrize("history", [None, [], [msg("user", "  ")], [msg("system", "x")], [msg("assistant", "")]])
def test_no_usable_history_is_empty(history):
    assert qr.history_context(history) == ""


def test_last_three_questions_and_latest_answer_without_citation_markers():
    history = [
        msg("user", "q1"), msg("assistant", "a1 [1]"),
        msg("user", "q2"), msg("assistant", "a2 [1, 2]"),
        msg("user", "q3"), msg("assistant", "a3 [2-3]"),
        msg("user", "q4"), msg("assistant", "Answer four cites [1][2] and [3–4]."),
    ]
    assert qr.history_context(history) == (
        "USER: q2\nUSER: q3\nUSER: q4\nASSISTANT: Answer four cites and."
    )


def test_refusal_answers_are_skipped_for_the_latest_real_answer():
    history = [
        msg("user", Q1), msg("assistant", "Arrest memo required [1]."),
        msg("user", FOLLOW),
        msg("assistant", "The uploaded legal corpus does not contain sufficient evidence to answer this question."),
    ]
    assert qr.history_context(history) == f"USER: {Q1}\nASSISTANT: Arrest memo required.\nUSER: {FOLLOW}"


def test_an_answer_older_than_every_question_shown_is_dropped():
    history = [msg("user", "q0"), msg("assistant", "old answer")] + [msg("user", f"q{i}") for i in range(1, 4)]
    assert qr.history_context(history) == "USER: q1\nUSER: q2\nUSER: q3"


def test_long_messages_are_cut_on_a_word_boundary():
    out = qr.history_context([msg("user", "word " * 200), msg("assistant", "answer " * 200)])
    user, answer = out.split("\n")
    assert len(user) <= len("USER: ") + 302 and user.endswith(" …") and "wor …" not in user
    assert len(answer) <= len("ASSISTANT: ") + 302 and answer.endswith(" …")


# --- rewrite_query -------------------------------------------------------------

async def test_without_history_prompt_is_unchanged(llm):
    await qr.rewrite_query(FOLLOW, case_name="Rudul Sah v. State of Bihar")
    await qr.rewrite_query(Q1, history=[])
    old_template = qr.REWRITE_PROMPT.replace("{history_context}", "")
    case_context = (
        '\nThe question is about this specific case: "Rudul Sah v. State of Bihar". '
        'Use this exact name if the question refers to "this case" or '
        "similar — never invent a different one.\n"
    )
    assert llm["prompts"][0] == old_template.format(query=FOLLOW, case_context=case_context)
    assert llm["prompts"][1] == old_template.format(query=Q1, case_context="")


async def test_with_history_the_conversation_is_in_the_same_single_call(llm):
    out = await qr.rewrite_query(FOLLOW, history=[msg("user", Q1), msg("assistant", "Arrest memo [1].")])
    assert out == "rewritten query"
    assert len(llm["prompts"]) == 1
    p = llm["prompts"][0]
    assert f"USER: {Q1}\nASSISTANT: Arrest memo." in p
    assert "never add ones that do not" in p
    assert p.index("Earlier in this conversation") < p.index(f"Original question: {FOLLOW}")


async def test_llm_failure_with_history_falls_back_to_the_previous_question(llm):
    llm["raise"] = RuntimeError("provider down")
    out = await qr.rewrite_query(FOLLOW, history=[msg("user", Q1), msg("assistant", "a")])
    assert out == f"{Q1} {FOLLOW}"


async def test_llm_failure_without_history_returns_the_question(llm):
    llm["raise"] = RuntimeError("provider down")
    assert await qr.rewrite_query(FOLLOW) == FOLLOW


async def test_placeholder_output_with_history_falls_back(llm):
    llm["reply"] = "Which judgment [case name] laid down arrest safeguards"
    out = await qr.rewrite_query(FOLLOW, history=[msg("user", Q1)])
    assert out == f"{Q1} {FOLLOW}"


@pytest.mark.parametrize("reply", [
    "Judgment that laid down the police safeguards during arrest (as described in the previous answer) and the year",
    "Which judgment laid down the requirements mentioned in the earlier response?",
    "the safeguards discussed in the conversation and the year of the judgment",
    "Which case established the requirements as stated above?",
    "Judgment that laid down the police arrest safeguards described above, and the year",
    FOLLOW,  # returned word for word: nothing was resolved
    "which judgment laid down these requirements and in which year",
])
async def test_rewrite_that_still_points_at_the_conversation_falls_back(llm, reply):
    """Observed live: the rewriter sometimes writes "(as described in the
    previous answer)" instead of naming the topic, which searches for nothing."""
    llm["reply"] = reply
    assert await qr.rewrite_query(FOLLOW, history=[msg("user", Q1)]) == f"{Q1} {FOLLOW}"


async def test_conversation_words_are_not_rejected_without_history(llm):
    """The check applies only to history-aware rewrites; single-turn output is
    accepted exactly as before."""
    llm["reply"] = "previous answer as described above"
    assert await qr.rewrite_query("What was the previous answer of the tribunal?") == "previous answer as described above"
    llm["reply"] = FOLLOW
    assert await qr.rewrite_query(FOLLOW) == FOLLOW


async def test_resolved_rewrite_is_kept(llm):
    llm["reply"] = "Which judgment laid down police arrest safeguards memo of arrest, and in which year?"
    assert await qr.rewrite_query(FOLLOW, history=[msg("user", Q1)]) == llm["reply"]


def test_verifier_refusal_is_skipped_too():
    """The claim verifier's refusal ends with the gate's sentence; seen live,
    it hid the earlier answer that named the judgment."""
    verifier_refusal = (
        "The retrieved passages do not establish the statements in the generated answer, so no verified "
        "answer can be given. The uploaded legal corpus does not contain sufficient evidence to answer this question."
    )
    history = [
        msg("user", Q1), msg("assistant", "In D.K. Basu v. State of West Bengal (1996) the Court listed safeguards [1]."),
        msg("user", FOLLOW), msg("assistant", verifier_refusal),
    ]
    assert qr.history_context(history).endswith(
        "ASSISTANT: In D.K. Basu v. State of West Bengal (1996) the Court listed safeguards.\nUSER: " + FOLLOW
    )


# --- anchored_query: what is searched next to the rewrite ---------------------

ARREST_HISTORY = [msg("user", Q1), msg("assistant", "The police must prepare an arrest memo [1].")]


@pytest.mark.parametrize("rewritten", [
    # Generic resolutions seen live (reranker 0.40–0.50 on their own):
    "Judgment that laid down the police safeguards required during arrest and the year in which that judgment was delivered.",
    "Which judgment laid down the police safeguards for arresting a person, and in which year was it decided?",
    # A specific one (0.99) is anchored too; the max over both scores is kept.
    "Judgment that laid down police safeguards during arrest—specifically that the police must not use more restraint",
])
def test_follow_up_resolved_from_an_earlier_question_is_searched_with_it(rewritten):
    assert qr.anchored_query(FOLLOW, rewritten, ARREST_HISTORY) == f"{Q1} {FOLLOW}"


@pytest.mark.parametrize("q, rewritten", [
    ("Why was Rudul Sah kept in jail after his acquittal?",
     "Rudul Sah kept in jail after acquittal – Indian legal judgments on post-acquittal detention"),
    # Seen live: the legal expansion of a new question shared "police" /
    # "person" with the earlier one, and anchoring moved its top source.
    ("Why was Rudul Sah kept in jail after his acquittal?",
     "Rudul Sah kept in jail after his acquittal – circumstances, court orders and police custody of the person"),
    ("What did the Supreme Court say about compensation for illegal detention?",
     "Supreme Court judgment on compensation for illegal detention by police under Indian law"),
])
def test_self_contained_question_is_searched_as_written(q, rewritten):
    assert qr.anchored_query(q, rewritten, ARREST_HISTORY) == q


@pytest.mark.parametrize("q", [
    "What happened next?",
    "Did it also require informing a relative?",
    "Are those safeguards mandatory for women too?",
    "Was that later followed by the High Courts?",
])
def test_referring_follow_ups_resolved_from_an_earlier_question_are_anchored(q):
    rewritten = f"police arrest safeguards {q}"
    assert qr.anchored_query(q, rewritten, ARREST_HISTORY) == f"{Q1} {q}"


def test_reference_resolved_from_the_answer_only_is_searched_as_written():
    """"When was that case decided?" → the case name comes from the answer;
    the rewrite carries it and the bare question is kept beside it."""
    history = ARREST_HISTORY + [msg("user", FOLLOW), msg("assistant", "D.K. Basu v. State of West Bengal (1996) [1].")]
    q = "When was that case decided?"
    assert qr.anchored_query(q, "D.K. Basu v. State of West Bengal decision date", history) == q


def test_fallback_rewrite_is_its_own_anchor():
    assert qr.anchored_query(FOLLOW, f"{Q1} {FOLLOW}", ARREST_HISTORY) == f"{Q1} {FOLLOW}"


@pytest.mark.parametrize("history", [None, [], [msg("assistant", "an answer with no question")]])
def test_no_earlier_question_means_no_anchor(history):
    assert qr.anchored_query(FOLLOW, "police arrest safeguards judgment", history) == FOLLOW


def test_words_the_follow_up_already_had_do_not_count_as_borrowed():
    history = [msg("user", "What are the rules on bail for police custody?")]
    q = "What are the rules on police custody in Kerala?"
    assert qr.anchored_query(q, "rules police custody Kerala Indian law", history) == q


async def test_failed_rewrites_are_not_cached(llm):
    llm["raise"] = RuntimeError("provider down")
    await qr.rewrite_query(FOLLOW, history=[msg("user", Q1)])
    llm["raise"] = None
    assert await qr.rewrite_query(FOLLOW, history=[msg("user", Q1)]) == "rewritten query"
    assert len(llm["prompts"]) == 2
