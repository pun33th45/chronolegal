"""
Query rewriter — expands and clarifies legal queries before retrieval.
"""

import hashlib
import re

from app.core.redis import cache
from app.services.ai.llm_provider import generate_text

REWRITE_PROMPT = (
    "You are a legal search query specialist. Your task is to rewrite the "
    "user's question into a precise legal search query that will retrieve "
    "the most relevant passages from Indian legal judgments.\n"
    "\n"
    "Rules:\n"
    "- Expand abbreviations (e.g., IPC → Indian Penal Code)\n"
    "- Add relevant legal terminology\n"
    "- Preserve every entity, case reference, Article, Act, section, date, "
    "and name already present in the question — never drop or generalize them\n"
    "- Keep the query concise (under 100 words)\n"
    "- Preserve the original intent\n"
    '- If the question refers to "this case", "this judgment", "here", '
    "or similar, and no specific case name is given below or in the "
    'question itself, keep that same generic reference (e.g. "this case") '
    "in your rewrite — do NOT invent, guess, or insert a case name\n"
    "- NEVER output a placeholder such as [case name], [Case Name], [X], "
    "___, or similar bracketed/blank filler for information you don't "
    "actually have — if you don't know it, omit it instead\n"
    "- Output ONLY the rewritten query, nothing else\n"
    "{case_context}"
    "{history_context}"
    "\n"
    "Original question: {query}\n"
    "\n"
    "Rewritten query:"
)

# Catches leftover template filler the rewriter LLM occasionally invents
# when a question refers to "this case" without naming it (e.g. "[case
# name]", "[Case Name]", "[X]") — a real, observed failure mode, not a
# hypothetical one: such a rewrite embeds as near-meaningless text and
# collapses retrieval scores for an otherwise perfectly valid question.
_PLACEHOLDER_RE = re.compile(r"\[[^\]]{1,40}\]|\b___+\b")

# Follow-up questions ("Which judgment laid down these requirements?", "What
# happened next in that case?") only make sense with the earlier turns, but
# retrieval, reranking and the evidence gate see nothing except the search
# query. Given the conversation so far, the same single rewrite call also
# makes the question self-contained. Without history the prompt, the cache
# key and the result are exactly what they were before.
_HISTORY_USER_TURNS = 3  # previous user questions shown to the rewriter
_HISTORY_USER_CHARS = 300
_HISTORY_ANSWER_CHARS = 300  # of the most recent (non-refusal) assistant answer
_CITATION_MARKER_RE = re.compile(r"\s*\[\d+(?:\s*[,\-–]\s*\d+)*\]")
# Both refusals end with this sentence: the evidence gate's, and the claim
# verifier's ("The retrieved passages do not establish ... The uploaded legal
# corpus does not contain sufficient evidence to answer this question.").
_REFUSAL_MARK = "does not contain sufficient evidence to answer this question"

_HISTORY_RULES = (
    "\nEarlier in this conversation (oldest first):\n{turns}\n"
    "The question below may be a follow-up to this conversation. If it "
    'refers to something earlier ("these requirements", "that case", "the '
    'judgment", "what happened next", "he", "it"), rewrite it as a '
    "self-contained search query by stating what it refers to, using only "
    "names, topics and facts that appear in the conversation above — never "
    "add ones that do not. Spell the topic out in words: the search engine "
    'cannot see the conversation, so never write "the previous answer", '
    '"as described above", "mentioned earlier" or similar. If the question '
    "is already self-contained or changes topic, ignore the conversation.\n"
)

# A rewrite that still points at the conversation instead of naming the
# topic ("…the safeguards (as described in the previous answer)", "…the
# safeguards described above") searches for nothing, and so does the
# follow-up returned word for word; either is replaced by the deterministic
# fallback below. All three were observed with the live model on the same
# follow-up.
_UNRESOLVED_RE = re.compile(
    r"\b(?:previous|prior|earlier|above|last)\s+(?:answer|response|reply|question|message|conversation|turn)s?\b"
    r"|\b(?:described|mentioned|discussed|stated|listed|explained|outlined|referred\s+to)\s+"
    r"(?:above|earlier|before|previously|in\s+the\s+(?:conversation|previous))"
    r"|\bthe\s+conversation\b",
    re.I,
)


def _unresolved(rewritten: str, query: str) -> bool:
    same = re.sub(r"\W+", " ", rewritten).strip().lower() == re.sub(r"\W+", " ", query).strip().lower()
    return same or bool(_UNRESOLVED_RE.search(rewritten))


def _clean(text: str, limit: int) -> str:
    text = " ".join(_CITATION_MARKER_RE.sub("", text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def history_context(history: list | None) -> str:
    """The conversation as the rewriter sees it: the last few user questions
    and the start of the latest assistant answer (where a judgment named in
    reply to "which case…?" appears). Citation markers are dropped so the
    rewrite cannot copy them; a refusal answer carries nothing to resolve
    and is skipped. Empty string when there is nothing usable.

    Messages are anything with .role and .content (ORM Message objects),
    oldest first, as ConversationService.get_messages returns them."""
    if not history:
        return ""
    msgs = [
        m for m in history
        if getattr(m, "role", None) in ("user", "assistant") and (getattr(m, "content", None) or "").strip()
    ]
    user_idx = [i for i, m in enumerate(msgs) if m.role == "user"][-_HISTORY_USER_TURNS:]
    answer_idx = next(
        (i for i in range(len(msgs) - 1, -1, -1)
         if msgs[i].role == "assistant" and _REFUSAL_MARK not in msgs[i].content),
        None,
    )
    if answer_idx is not None and user_idx and answer_idx < user_idx[0]:
        answer_idx = None  # older than every question shown: no longer the topic
    keep = sorted(set(user_idx) | ({answer_idx} if answer_idx is not None else set()))
    return "\n".join(
        f"USER: {_clean(msgs[i].content, _HISTORY_USER_CHARS)}" if msgs[i].role == "user"
        else f"ASSISTANT: {_clean(msgs[i].content, _HISTORY_ANSWER_CHARS)}"
        for i in keep
    )


def _previous_questions(turns: str) -> list[str]:
    return [ln[len("USER: "):] for ln in turns.splitlines() if ln.startswith("USER: ")]


def _fallback_with_history(query: str, turns: str) -> str:
    """No usable LLM rewrite: put the latest earlier question in front of the
    follow-up, so retrieval still sees the topic it refers to."""
    previous = _previous_questions(turns)
    return f"{previous[-1]} {query}" if previous else query


_WORD_RE = re.compile(r"[a-z]{4,}")
_GENERIC_WORDS = {
    "which", "what", "when", "where", "whom", "whose", "that", "this", "these", "those", "there", "their",
    "with", "from", "into", "about", "after", "before", "under", "were", "have", "been", "does", "year",
    "judgment", "judgement", "case", "court", "supreme", "indian", "india", "legal", "laid", "down",
    "decided", "delivered", "held", "established", "requirement", "requirements", "search", "query",
}


def _terms(text: str) -> set[str]:
    return {w[:6] for w in _WORD_RE.findall(text.lower()) if w not in _GENERIC_WORDS}


# Words by which a question points back at the conversation. Possessives
# ("his acquittal") are left out: they usually refer within the question.
_REFERRING_RE = re.compile(
    r"\b(?:these|those|this|that|it|they|them|he|she|him|the\s+same|such|next|then|above|earlier|"
    r"previous|former|latter|aforesaid)\b",
    re.I,
)


def anchored_query(query: str, rewritten: str, history: list | None) -> str:
    """The user-side query to search with alongside the rewrite.

    A follow-up's own words have no topic ("Which judgment laid down these
    requirements?"), and the rewrite's wording varies from call to call: a
    generic resolution ("the police safeguards during arrest and the year")
    scored 0.4–0.5 with the reranker, under the 0.6 gate, while the previous
    question followed by the follow-up scored 0.98. So a follow-up is searched
    as that previous question + the follow-up, in place of its bare words,
    when both hold:
      * the question points back ("these", "that case", "it", "next" …), and
      * the rewrite took topic words from an earlier question, i.e. the
        rewriter resolved the reference from it.
    Otherwise (a self-contained question, a change of topic, or a reference
    the rewrite resolved from the answer, e.g. a case name) the question is
    searched as written. The legal expansion of a self-contained question
    can share a word with an earlier one ("police"), which is why the first
    condition is needed: seen live, it re-anchored a new-topic question
    without it. No LLM call is made here."""
    turns = history_context(history)
    previous = _previous_questions(turns)
    if not previous:
        return query
    anchor = f"{previous[-1]} {query}"
    if rewritten == anchor:  # the deterministic fallback was used
        return anchor
    if not _REFERRING_RE.search(query):
        return query
    borrowed = (_terms(rewritten) - _terms(query)) & _terms(" ".join(previous))
    return anchor if borrowed else query


async def rewrite_query(query: str, case_name: str | None = None, history: list | None = None) -> str:
    """Rewrite `query` for retrieval. `history` (earlier messages of the
    conversation, oldest first) lets a follow-up be made self-contained in
    the same LLM call; omitted or empty, behaviour is unchanged."""
    turns = history_context(history)
    # hashlib (stable across processes) instead of the builtin hash()
    # (per-process-randomized by PYTHONHASHSEED since Python 3.3) — with
    # unstable keys, a cache entry written by one worker is never found by
    # another, silently defeating this cache under any multi-worker deploy.
    cache_key = (
        "query_rewrite:"
        + hashlib.md5(
            f"{case_name or ''}\x00{query}".encode()
            if not turns
            # The conversation is part of the input, so it is part of the key:
            # the same follow-up in two conversations means different things.
            else f"{case_name or ''}\x00{query}\x00history\x00{turns}".encode()
        ).hexdigest()
    )
    cached = await cache.get(cache_key)
    if cached:
        return cached

    case_context = (
        f'\nThe question is about this specific case: "{case_name}". '
        'Use this exact name if the question refers to "this case" or '
        "similar — never invent a different one.\n"
        if case_name
        else ""
    )

    try:
        rewritten = await generate_text(
            REWRITE_PROMPT.format(
                query=query,
                case_context=case_context,
                history_context=_HISTORY_RULES.format(turns=turns) if turns else "",
            )
        )
        rewritten = rewritten.strip()
        if (
            rewritten
            and len(rewritten) < 500
            and not _PLACEHOLDER_RE.search(rewritten)
            and not (turns and _unresolved(rewritten, query))  # only with history: unchanged otherwise
        ):
            await cache.set(cache_key, rewritten, ttl=3600)
            return rewritten
    except Exception:
        pass

    return _fallback_with_history(query, turns) if turns else query
