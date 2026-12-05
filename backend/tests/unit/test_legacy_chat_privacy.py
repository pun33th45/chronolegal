"""Stored chat history is filtered when it is read (Phase 1B).

Answers saved before the Phase 1 privacy fix may quote another user's private
judgment, and any answer may quote a judgment that has since been deleted.
Such an answer is shown to its owner as a notice, without citations or
analysis, and it is left out of the history sent to the language model on
follow-up questions. Each answer is judged on its own. Nothing stored is
changed. See docs/security/LEGACY_CHAT_HISTORY_AUDIT.md (sections 6 and 8).

Fakes only: no database, vector store, model or LLM. The numbered comments
refer to the tests listed in the audit's section 8.
"""

import copy
import json
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import WebSocketDisconnect

from app.api import websocket as ws_mod
from app.api.v1.endpoints import chat as chat_ep
from app.core.config import settings
from app.schemas.chat import ChatRequest, StreamChunk
from app.services.ai.query_rewriter import history_context
from app.services.ai.rag_pipeline import RAGPipeline
from app.services.legal import access
from app.services.legal.access import HIDDEN_ANSWER_NOTICE

A = SimpleNamespace(id=uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001"), is_admin=False)
B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")
P = uuid.UUID("dddddddd-0000-4000-8000-000000000004")  # a publishable uploader

A_CASE = f"upload_{A.id}_a1a1a1a1"
B_CASE = f"upload_{B}_b2b2b2b2"
PUB_CASE = f"upload_{P}_p3p3p3p3"
CORPUS = "sc-1996-dk-basu"

SECRET = "B-PRIVATE-PASSAGE-7f3e"  # would only appear if B's text leaked
SECRET_ANSWER = "B-PRIVATE-ANSWER-91c2"
NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)


def _citation(case_id, text="passage text"):
    return {"case_id": case_id, "case_name": f"{case_id} v. State", "chunk_id": f"{case_id}_c0",
            "content": text, "similarity_score": 0.9, "page_number": 1, "court": "Court", "date": "2001"}


def _msg(role, content, citations=None, metadata=None, conv=None):
    return SimpleNamespace(
        id=uuid.uuid4(), conversation_id=conv or uuid.uuid4(), role=role, content=content,
        citations=citations, metadata_=metadata, token_count=None, latency_ms=None, created_at=NOW,
    )


def _leaked_answer():
    return _msg("assistant", f"The court held ... {SECRET_ANSWER} [1]",
                citations=[_citation(B_CASE, SECRET)],
                metadata={"verification": {"claims": [{"evidence": [{"case_id": B_CASE, "text": SECRET}]}]}})


def _conversation(messages, title="My question"):
    return SimpleNamespace(
        id=uuid.uuid4(), user_id=A.id, title=title, is_archived=False, message_count=len(messages),
        created_at=NOW, updated_at=NOW, messages=messages,
    )


class RecordingDB:
    """Fails the test on anything that could write."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name in {"add", "add_all", "delete", "flush", "commit", "merge"}:
            raise AssertionError(f"history read attempted db.{name}()")
        raise AttributeError(name)


async def _view(conversation, monkeypatch, db=None):
    class Svc:
        def __init__(self, db):
            pass

        async def get_with_messages(self, conversation_id, user_id):
            assert user_id == A.id
            return conversation

    monkeypatch.setattr(chat_ep, "ConversationService", Svc)
    return await chat_ep.get_conversation(conversation.id, current_user=A, db=db or RecordingDB())


# --------------------------------------------------------------------------
# Conversation view
# --------------------------------------------------------------------------

async def test_01_answer_citing_another_users_upload_is_hidden(monkeypatch):
    question = _msg("user", "What did the court hold?")
    leaked = _leaked_answer()
    result = await _view(_conversation([question, leaked]), monkeypatch)

    shown = result.messages[1]
    assert shown.hidden is True
    assert shown.content == HIDDEN_ANSWER_NOTICE
    assert shown.citations is None and shown.analysis is None
    body = result.model_dump_json()
    assert SECRET not in body and SECRET_ANSWER not in body and B_CASE not in body
    # the user's own question is untouched
    assert result.messages[0].content == "What did the court hold?" and result.messages[0].hidden is False


@pytest.mark.parametrize("case_id", [A_CASE, CORPUS, PUB_CASE], ids=["own-upload", "corpus", "published"])
async def test_02_readable_answers_are_returned_unchanged(monkeypatch, case_id):
    monkeypatch.setattr(settings, "PUBLIC_UPLOADER_IDS", str(P))
    answer = _msg("assistant", "Answer [1]", citations=[_citation(case_id, "visible passage")],
                  metadata={"temporal": {"case_id": case_id}})
    shown = (await _view(_conversation([answer]), monkeypatch)).messages[0]
    assert shown.hidden is False
    assert shown.content == "Answer [1]"
    assert [c.case_id for c in shown.citations] == [case_id]
    assert shown.analysis == {"temporal": {"case_id": case_id}}


async def test_03_unreadable_judgment_only_in_analysis_is_hidden(monkeypatch):
    answer = _msg("assistant", "Answer [1]", citations=[_citation(A_CASE)],
                  metadata={"temporal": {"events": [{"source_passage": {"case_id": B_CASE, "text": SECRET}}]}})
    shown = (await _view(_conversation([answer]), monkeypatch)).messages[0]
    assert shown.hidden is True and SECRET not in shown.model_dump_json()


async def test_04_mixed_citations_hide_the_whole_answer(monkeypatch):
    answer = _msg("assistant", f"{SECRET_ANSWER} [1][2]",
                  citations=[_citation(A_CASE, "mine"), _citation(B_CASE, SECRET)])
    shown = (await _view(_conversation([answer]), monkeypatch)).messages[0]
    assert shown.hidden is True and shown.citations is None
    assert SECRET_ANSWER not in shown.model_dump_json()


async def test_05_each_answer_is_judged_on_its_own(monkeypatch):
    conv = uuid.uuid4()
    before = _msg("assistant", "Earlier answer [1]", citations=[_citation(CORPUS)], conv=conv)
    leaked = _leaked_answer()
    after = _msg("assistant", "Later answer [1]", citations=[_citation(A_CASE)], conv=conv)
    shown = (await _view(_conversation([before, leaked, after]), monkeypatch)).messages
    assert [m.hidden for m in shown] == [False, True, False]
    assert shown[2].content == "Later answer [1]"


# --------------------------------------------------------------------------
# History sent to the language model on follow-up questions
# --------------------------------------------------------------------------

def _history():
    return [_msg("user", "What did the court hold?"), _leaked_answer(),
            _msg("user", "And when?"), _msg("assistant", "Own answer [1]", citations=[_citation(A_CASE)])]


def _assert_history_clean(history):
    assert history, "the readable part of the history must still be sent"
    for m in history:
        assert SECRET_ANSWER not in m.content and SECRET not in json.dumps(m.citations or [])
        assert SECRET not in json.dumps(m.metadata_ or {})
    assert SECRET_ANSWER not in history_context(history)  # rewriter input and cache key
    assert SECRET_ANSWER not in RAGPipeline._format_history(None, history)  # answer prompt (self unused)
    assert [m.content for m in history] == ["What did the court hold?", "And when?", "Own answer [1]"]


class FakeConversations:
    def __init__(self, db):
        pass

    async def get(self, conversation_id, user_id):
        return SimpleNamespace(id=conversation_id, message_count=4)

    async def create(self, *a, **k):
        return SimpleNamespace(id=uuid.uuid4(), message_count=0)

    async def get_messages(self, conversation_id, limit=10):
        return _history()

    async def add_message(self, *a, **k):
        return SimpleNamespace(id=uuid.uuid4())

    async def update(self, *a, **k):
        return None


class RecordingRAG:
    histories: list = []
    _strip_invalid_citations = staticmethod(RAGPipeline._strip_invalid_citations)

    def __init__(self, scope=None):
        pass

    async def run(self, **kwargs):
        RecordingRAG.histories.append(kwargs["conversation_history"])
        return SimpleNamespace(answer="ok", citations=[], related_cases=[], rewritten_query=None,
                               context_used=True, sufficient_context=True, latency_ms=1, token_count=1,
                               temporal=None, verification=None)

    async def stream(self, **kwargs):
        RecordingRAG.histories.append(kwargs["conversation_history"])
        yield StreamChunk(type="text", content="ok")


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        return None


@pytest.fixture
def llm_fakes(monkeypatch):
    RecordingRAG.histories.clear()
    for mod in (chat_ep, ws_mod):
        monkeypatch.setattr(mod, "ConversationService", FakeConversations)
        monkeypatch.setattr(mod, "RAGPipeline", RecordingRAG)
        monkeypatch.setattr(mod, "AsyncSessionLocal", FakeSession)


async def test_06a_chat_history_excludes_hidden_answers(llm_fakes):
    await chat_ep.chat(ChatRequest(message="And why?", conversation_id=uuid.uuid4()), current_user=A, db=FakeSession())
    _assert_history_clean(RecordingRAG.histories[0])


async def test_06b_stream_history_excludes_hidden_answers(llm_fakes):
    resp = await chat_ep.chat_stream(ChatRequest(message="And why?", conversation_id=uuid.uuid4()),
                                     current_user=A, db=FakeSession())
    async for _ in resp.body_iterator:
        pass
    _assert_history_clean(RecordingRAG.histories[0])


async def test_06c_websocket_history_excludes_hidden_answers(llm_fakes, monkeypatch):
    class FakeSocket:
        def __init__(self):
            self.inbox = [json.dumps({"type": "chat", "message": "And why?", "conversation_id": str(uuid.uuid4())})]
            self.sent = []

        async def accept(self):
            return None

        async def receive_text(self):
            if self.inbox:
                return self.inbox.pop(0)
            raise WebSocketDisconnect()

        async def send_text(self, data):
            self.sent.append(data)

        async def close(self, **kw):
            raise AssertionError("closed")

    async def authenticated(token):
        return str(A.id)

    monkeypatch.setattr(ws_mod, "_ws_user_id", authenticated)
    sock = FakeSocket()
    await ws_mod.ws_chat(sock, token="t")
    assert not any('"type": "error"' in s for s in sock.sent), sock.sent
    _assert_history_clean(RecordingRAG.histories[0])


# --------------------------------------------------------------------------
# Reversibility, scope of the change, no writes, deleted judgments
# --------------------------------------------------------------------------

async def test_07_publishing_the_uploader_shows_the_answer_again(monkeypatch):
    conversation = _conversation([_leaked_answer()])
    assert (await _view(conversation, monkeypatch)).messages[0].hidden is True
    monkeypatch.setattr(settings, "PUBLIC_UPLOADER_IDS", str(B))
    shown = (await _view(conversation, monkeypatch)).messages[0]
    assert shown.hidden is False and SECRET_ANSWER in shown.content
    assert shown.citations[0].content == SECRET


async def test_08_user_messages_and_titles_are_never_altered(monkeypatch):
    # A user may paste another judgment's id into their own question.
    question = _msg("user", f"Tell me about {B_CASE}", citations=[_citation(B_CASE)])
    result = await _view(_conversation([question, _leaked_answer()], title=f"About {B_CASE}"), monkeypatch)
    assert result.title == f"About {B_CASE}"
    assert result.messages[0].hidden is False and result.messages[0].content == f"Tell me about {B_CASE}"
    assert result.messages[1].hidden is True


@pytest.mark.real_scope
async def test_09_reading_history_never_writes_or_edits_stored_rows(monkeypatch):
    """The real existence lookup runs one SELECT; stored objects are unchanged."""
    statements = []

    class SelectOnlyDB(RecordingDB):
        async def execute(self, stmt, *a, **k):
            statements.append(stmt)
            assert stmt.is_select, f"non-SELECT statement during a history read: {stmt}"
            return [(A_CASE,)]  # B_CASE: not returned → treated as missing too

    messages = [_msg("user", "q"), _leaked_answer(), _msg("assistant", "Own [1]", citations=[_citation(A_CASE)])]
    snapshot = copy.deepcopy([vars(m) for m in messages])
    result = await _view(_conversation(messages), monkeypatch, db=SelectOnlyDB())
    assert [m.hidden for m in result.messages] == [False, True, False]
    assert [vars(m) for m in messages] == snapshot  # stored rows untouched
    assert len(statements) == 1


@pytest.mark.deleted_case_ids([PUB_CASE, A_CASE + "_gone"])
async def test_10_answers_citing_a_deleted_judgment_are_hidden_even_if_published(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_UPLOADER_IDS", str(P))
    deleted_public = _msg("assistant", "Public [1]", citations=[_citation(PUB_CASE)])
    deleted_own = _msg("assistant", "Mine [1]", citations=[_citation(A_CASE + "_gone")])
    present = _msg("assistant", "Present [1]", citations=[_citation(A_CASE)])
    shown = (await _view(_conversation([deleted_public, deleted_own, present]), monkeypatch)).messages
    assert [m.hidden for m in shown] == [True, True, False]


async def test_no_lookup_when_nothing_is_cited(monkeypatch):
    async def boom(db, ids):
        raise AssertionError("no lookup expected")

    monkeypatch.setattr(access, "_existing_case_ids", boom)
    history = [_msg("user", "q"), _msg("assistant", "refused", citations=None)]
    assert await access.visible_history(None, history, A) is history
