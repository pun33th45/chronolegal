"""Who may read which judgment: the one place this is decided.

Rule:
  * A judgment uploaded through the app (case id ``upload_{user id}_{task}``,
    set by the server from the authenticated uploader, see provenance.py) is
    readable only by its uploader, unless the uploader is listed in
    settings.PUBLIC_UPLOADER_IDS (published judgments).
  * Any other judgment (seeded or imported corpus) is readable by every
    signed-in user.
  * Administrators get no read bypass. They may still delete (cases.py).

Everything derived from a judgment (passages, vectors, the original file,
summaries, timelines, the event graph, entities, answers and citations) follows
the judgment. A judgment the user may not read is reported exactly like one
that does not exist (404), so its existence is not revealed.

Three forms of the same rule:
  * can_read(case_id, user): one id, in Python;
  * visible_to(user): an SQLAlchemy condition on LegalCase, and
    VISIBLE_SQL plus visible_params(user) for raw SQL;
  * Scope: the readable case ids, for the vector store and BM25 (which have
    no owner field), with a fingerprint for cache keys.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.case import LegalCase
from app.services.legal.provenance import uploader_id

UPLOAD_ID_PATTERN = r"^upload_[0-9a-fA-F-]{36}_"
NOT_FOUND = "Case not found"


def _user_id(user: Any) -> str | None:
    uid = getattr(user, "id", user)
    return str(uid).lower() if uid else None


def readers(user: Any) -> list[str]:
    """Uploader ids whose uploads this user may read: their own plus the
    published ones."""
    own = _user_id(user)
    return sorted(({own} if own else set()) | set(settings.public_uploader_ids))


def can_read(case_id: str | None, user: Any) -> bool:
    if not case_id or user is None:
        return False
    owner = uploader_id(case_id)
    return owner is None or owner in readers(user)


def visible_to(user: Any):
    """SQLAlchemy condition: LegalCase rows this user may read."""
    return or_(
        ~LegalCase.case_id.regexp_match(UPLOAD_ID_PATTERN),
        func.lower(func.substr(LegalCase.case_id, 8, 36)).in_(readers(user) or [""]),
    )


# The same rule for raw SQL over legal_cases (alias-free); bind
# visible_params(user). "upload_" is 7 characters, so the uploader id is the
# 36 characters from position 8.
VISIBLE_SQL = (
    "(case_id !~ '^upload_[0-9a-fA-F-]{36}_' "
    "OR lower(substr(case_id, 8, 36)) = ANY(CAST(:vis_readers AS text[])))"
)


def visible_params(user: Any) -> dict[str, list[str]]:
    return {"vis_readers": readers(user) or [""]}


async def readable_case(
    db: AsyncSession, case_id: str, user: Any, *, full_text: bool = True, svc: Any = None
) -> LegalCase:
    """The judgment, or 404 if it does not exist or this user may not read
    it (the same response either way). `svc`: the caller's CaseService
    (default: a new one on `db`)."""
    from app.services.legal.case_service import CaseService

    if not can_read(case_id, user):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    svc = svc or CaseService(db)
    case = await (svc.get_by_case_id(case_id) if full_text else svc.get_summary_by_case_id(case_id))
    if case is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return case


async def readable_db_id(db: AsyncSession, case_id: str, user: Any, svc: Any = None):
    """Primary key of a readable judgment, or 404 (see readable_case)."""
    from app.services.legal.case_service import CaseService

    if not can_read(case_id, user):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    db_id = await (svc or CaseService(db)).get_db_id(case_id)
    if db_id is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return db_id


# ─── Retrieval scope ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Scope:
    """The judgments one user's retrieval may draw on.

    The vector store and the BM25 index cover every user's passages and have
    no owner field, so retrieval is limited to these case ids. `allows` is
    also applied to every candidate afterwards (defence in depth)."""

    user_id: str
    case_ids: frozenset[str]

    @property
    def fingerprint(self) -> str:
        """Part of every cache key for data built from retrieval: users who
        can read the same judgments share entries; the key changes when the
        set changes."""
        h = hashlib.sha256("\n".join(sorted(self.case_ids)).encode()).hexdigest()
        return h[:16]

    @property
    def empty(self) -> bool:
        return not self.case_ids

    def allows(self, meta: dict | None) -> bool:
        return (meta or {}).get("case_id") in self.case_ids

    def where(self) -> dict:
        return {"case_id": {"$in": sorted(self.case_ids)}}

    def combine(self, where: dict | None) -> dict:
        """`where` (vector-store filter, may be None) AND the scope."""
        if not where:
            return self.where()
        parts = [{k: v} for k, v in where.items()] if "$and" not in where else list(where["$and"])
        return {"$and": [*parts, self.where()]}


SCOPE_TTL_SECONDS = 30.0
_scope_cache: dict[str, tuple[float, Scope]] = {}


def invalidate_scopes() -> None:
    _scope_cache.clear()


def _register_invalidation() -> None:
    from app.services.legal import filter_cache

    filter_cache.on_invalidate(invalidate_scopes)


_register_invalidation()


async def retrieval_scope(db: AsyncSession, user: Any) -> Scope:
    """The readable case ids of this user, from Postgres. Cached briefly per
    user and cleared on any committed upload or delete in this process."""
    uid = _user_id(user) or ""
    hit = _scope_cache.get(uid)
    if hit and time.monotonic() < hit[0]:
        return hit[1]
    scope = Scope(user_id=uid, case_ids=await _readable_case_ids(db, user))
    _scope_cache[uid] = (time.monotonic() + SCOPE_TTL_SECONDS, scope)
    return scope


async def _readable_case_ids(db: AsyncSession, user: Any) -> frozenset[str]:
    rows = await db.execute(select(LegalCase.case_id).where(visible_to(user)))
    return frozenset(r[0] for r in rows)


def filter_candidates(documents: list, metadatas: list, scope: Scope | None, *extra: list):
    """Drop candidates outside the scope (no-op without one). Parallel lists
    in `extra` (e.g. distances) are filtered the same way."""
    if scope is None:
        return (documents, metadatas, *extra)
    keep = [i for i, m in enumerate(metadatas) if scope.allows(m)]
    pick = lambda xs: [xs[i] for i in keep if i < len(xs)]  # noqa: E731
    return (pick(documents), pick(metadatas), *(pick(x) for x in extra))


# ---------------------------------------------------------------------------
# Stored chat history (Phase 1B, docs/security/LEGACY_CHAT_HISTORY_AUDIT.md)
#
# Answers saved before the Phase 1 fix may quote judgments the reader cannot
# read now, and an answer can quote a judgment that has since been deleted.
# Such an answer is hidden when history is read: it is shown as a notice, and
# it is left out of the history sent to the language model. Each answer is
# judged on its own. Nothing stored is changed: callers get copies or a
# shorter list, never edited rows.
# ---------------------------------------------------------------------------

HIDDEN_ANSWER_NOTICE = (
    "This answer is hidden because it was based on a judgment that is no "
    "longer available to you."
)
# An upload's case id inside the stored temporal/verification details.
_UPLOAD_ID_IN_TEXT = re.compile(r"upload_[0-9a-fA-F-]{36}_[0-9A-Za-z]+")


def cited_case_ids(message: Any) -> set[str]:
    """Judgments an assistant message drew on: its citations, plus any upload
    named in its stored analysis (temporal events, verification evidence)."""
    if getattr(message, "role", None) != "assistant":
        return set()
    ids: set[str] = set()
    for c in getattr(message, "citations", None) or []:
        cid = c.get("case_id") if isinstance(c, dict) else getattr(c, "case_id", None)
        if cid:
            ids.add(str(cid))
    meta = getattr(message, "metadata_", None)
    if meta:
        ids.update(_UPLOAD_ID_IN_TEXT.findall(json.dumps(meta, default=str)))
    return ids


async def _existing_case_ids(db: AsyncSession, case_ids: set[str]) -> frozenset[str]:
    rows = await db.execute(
        select(LegalCase.case_id).where(LegalCase.case_id.in_(sorted(case_ids)))
    )
    return frozenset(r[0] for r in rows)


async def hidden_message_ids(db: AsyncSession, messages: list, user: Any) -> set:
    """Ids of the assistant messages `user` must not see: a judgment they cite
    is unreadable by `user` or no longer exists. One read-only query, made
    only when something is cited."""
    cited = {m.id: ids for m in messages if (ids := cited_case_ids(m))}
    if not cited:
        return set()
    existing = await _existing_case_ids(db, set().union(*cited.values()))
    return {
        mid for mid, ids in cited.items()
        if any(cid not in existing or not can_read(cid, user) for cid in ids)
    }


async def visible_history(db: AsyncSession, messages: list, user: Any) -> list:
    """Conversation history for the language model, without hidden answers."""
    hidden = await hidden_message_ids(db, messages, user)
    return [m for m in messages if m.id not in hidden] if hidden else messages
