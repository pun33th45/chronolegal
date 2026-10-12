"""In-memory cache of GET /search/filters (distinct courts, judges, acts,
decision types). The lists only change when judgments are uploaded, edited
or deleted, yet the first query on each pooled connection costs 2.5-3 s.

Invalidation: any COMMITTED insert, update or delete of a LegalCase through
this process (upload, delete, backfills run in-process) clears the cache.
It is cleared after the commit, not on flush, so a request that reads in
between can't re-cache data that is about to change. Writes made by other
processes (scripts, other workers) are picked up after FILTER_CACHE_TTL_SECONDS.
"""

import copy
import time

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models.case import LegalCase

FILTER_CACHE_TTL_SECONDS = 600.0
_FLAG = "legal_cases_changed"

_value: dict[str, list[str]] | None = None
_expires_at = 0.0


def get() -> dict[str, list[str]] | None:
    if _value is None or time.monotonic() > _expires_at:
        return None
    return copy.deepcopy(_value)  # callers can't mutate the cached lists


def put(value: dict[str, list[str]]) -> None:
    global _value, _expires_at
    _value = copy.deepcopy(value)
    _expires_at = time.monotonic() + FILTER_CACHE_TTL_SECONDS


# Other caches of legal_cases-derived data (the Analytics insights corpus
# block) register here to be cleared on the same committed changes.
_on_invalidate: list = []


def on_invalidate(callback) -> None:
    _on_invalidate.append(callback)


def invalidate() -> None:
    global _value
    _value = None
    for callback in _on_invalidate:
        callback()


@event.listens_for(Session, "after_flush")
def _note_case_changes(session: Session, flush_context) -> None:
    if any(isinstance(o, LegalCase) for o in (*session.new, *session.dirty, *session.deleted)):
        session.info[_FLAG] = True


@event.listens_for(Session, "after_commit")
def _invalidate_after_commit(session: Session) -> None:
    if session.info.pop(_FLAG, False):
        invalidate()


@event.listens_for(Session, "after_rollback")
def _forget_rolled_back_changes(session: Session) -> None:
    session.info.pop(_FLAG, None)
