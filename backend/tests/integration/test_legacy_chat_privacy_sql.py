"""Stored chat history on real PostgreSQL (Phase 1B; test 11 of
docs/security/LEGACY_CHAT_HISTORY_AUDIT.md section 8).

User A's conversation holds: their own question (citations stored as JSON
null, as the app saves user messages), an answer that quotes B's private
upload, an answer citing A's own upload, and an answer citing an upload that
was deleted. The audit's count query must run on that data without error and
count what it should; the read-time filter must hide exactly the answers
that cite B's upload or the deleted one.
Runs only against the isolated test database (tests/conftest.py guard).
"""

import uuid
from datetime import date

import pytest
from sqlalchemy import text

from app.models.case import LegalCase
from app.models.conversation import Conversation, Message
from app.models.user import User
from app.services.legal.access import hidden_message_ids, visible_history

A = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
B = uuid.UUID("bbbbbbbb-0000-4000-8000-000000000002")
A_CASE, B_CASE = f"upload_{A}_a1a1a1a1", f"upload_{B}_b2b2b2b2"
GONE = f"upload_{A}_deadbeef"

# The corrected query of the audit, section 3.2.
AUDIT_SQL = text("""
SELECT count(*) AS citation_rows, count(DISTINCT m.id) AS messages,
       count(DISTINCT c.id) AS conversations, count(DISTINCT c.user_id) AS affected_users
FROM messages m
JOIN conversations c ON c.id = m.conversation_id,
     jsonb_array_elements(CASE WHEN jsonb_typeof(m.citations) = 'array'
                               THEN m.citations ELSE '[]'::jsonb END) cit
WHERE cit->>'case_id' ~ '^upload_[0-9a-fA-F-]{36}_'
  AND lower(substring(cit->>'case_id' from 8 for 36)) <> c.user_id::text
""")


def _cit(case_id):
    return {"case_id": case_id, "case_name": "X v. State", "chunk_id": f"{case_id}_0",
            "content": "passage", "similarity_score": 0.9}


@pytest.mark.asyncio
async def test_audit_query_and_read_time_filter(db):
    db.add_all([
        User(id=A, email="a@test.invalid", username="user_a", hashed_password="x"),
        User(id=B, email="b@test.invalid", username="user_b", hashed_password="x"),
        LegalCase(case_id=A_CASE, case_name="A v. State", judgment_date=date(2001, 1, 1), full_text="A text."),
        LegalCase(case_id=B_CASE, case_name="B v. State", judgment_date=date(2002, 1, 1), full_text="B text."),
    ])
    conv = Conversation(id=uuid.uuid4(), user_id=A, title="A's research")
    db.add(conv)
    await db.flush()
    question = Message(conversation_id=conv.id, role="user", content="q", citations=None)
    leaked = Message(conversation_id=conv.id, role="assistant", content="leaked", citations=[_cit(B_CASE)])
    own = Message(conversation_id=conv.id, role="assistant", content="own", citations=[_cit(A_CASE)])
    gone = Message(conversation_id=conv.id, role="assistant", content="gone", citations=[_cit(GONE)])
    db.add_all([question, leaked, own, gone])
    await db.commit()
    # The ORM stores a Python None in a JSONB column as JSON null, as in production.
    assert await db.scalar(text("SELECT jsonb_typeof(citations) FROM messages WHERE role = 'user'")) == "null"

    row = (await db.execute(AUDIT_SQL)).one()
    assert (row.citation_rows, row.messages, row.conversations, row.affected_users) == (1, 1, 1, 1)

    before = (await db.execute(text("SELECT count(*), md5(string_agg(m::text, ',' ORDER BY id)) FROM messages m"))).one()
    messages = [question, leaked, own, gone]
    assert await hidden_message_ids(db, messages, A) == {leaked.id, gone.id}
    assert [m.content for m in await visible_history(db, messages, A)] == ["q", "own"]
    after = (await db.execute(text("SELECT count(*), md5(string_agg(m::text, ',' ORDER BY id)) FROM messages m"))).one()
    assert tuple(after) == tuple(before)  # nothing stored changed
