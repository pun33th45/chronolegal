"""POST /chat/stream saves the answer with invalid [N] citation markers
removed, as RAGPipeline.run() does. Fakes only — no database, model or LLM."""

import uuid
from types import SimpleNamespace

import pytest

from app.api.v1.endpoints import chat as chat_ep
from app.schemas.chat import ChatRequest, StreamChunk

SAVED: list[dict] = []
CONV_ID = uuid.uuid4()


class FakeConversations:
    def __init__(self, db):
        pass

    async def get(self, conversation_id, user_id):
        return SimpleNamespace(id=CONV_ID, message_count=0)

    async def create(self, data, user_id):
        return SimpleNamespace(id=CONV_ID, message_count=0)

    async def get_messages(self, conversation_id, limit=10):
        return []

    async def add_message(self, conversation_id, role, content, citations=None):
        SAVED.append({"role": role, "content": content, "citations": citations})

    async def update(self, *args, **kwargs):
        return None


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        return None


def _citation(rank):
    return {"case_id": "a", "case_name": "Arnesh Kumar v. State of Bihar", "chunk_id": f"a__chunk_{rank}",
            "content": "passage", "similarity_score": 0.9, "rank": rank}


class FakeRAG:
    def __init__(self, scope=None):
        self.scope = scope

    _strip_invalid_citations = staticmethod(chat_ep.RAGPipeline._strip_invalid_citations)

    async def stream(self, **kwargs):
        yield StreamChunk(type="citation", citations=[_citation(1), _citation(2)])
        yield StreamChunk(type="text", content="Notice under Section 41A is required [1]")
        yield StreamChunk(type="text", content=", and reasons must be recorded [2][7]. See [1994] 3 SCR 1.")


@pytest.fixture(autouse=True)
def _fakes(monkeypatch):
    SAVED.clear()
    monkeypatch.setattr(chat_ep, "ConversationService", FakeConversations)
    monkeypatch.setattr(chat_ep, "AsyncSessionLocal", FakeSession)
    monkeypatch.setattr(chat_ep, "RAGPipeline", FakeRAG)

    async def no_case_name(filters, db, user):
        return None

    monkeypatch.setattr(chat_ep, "_resolve_case_name", no_case_name)


@pytest.mark.asyncio
async def test_saved_stream_answer_drops_citations_to_missing_passages():
    resp = await chat_ep.chat_stream(ChatRequest(message="What is required before arrest?"),
                                     current_user=SimpleNamespace(id=uuid.uuid4()), db=None)
    body = "".join([part if isinstance(part, str) else part.decode() async for part in resp.body_iterator])
    assert '"type":"done"' in body.replace(" ", "")
    answer = next(s for s in SAVED if s["role"] == "assistant")
    # [7] points at no retrieved passage (only 2 were returned) -> removed;
    # valid markers and a real law-report citation ([1994] 3 SCR 1) are kept.
    assert answer["content"] == ("Notice under Section 41A is required [1], and reasons must be recorded [2]. "
                                 "See [1994] 3 SCR 1.")
    assert len(answer["citations"]) == 2
