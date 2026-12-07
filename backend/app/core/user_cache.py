"""Short-lived in-process cache of signed-in users, so most requests skip the
users-table lookup in get_current_user (one ~0.45 s round trip to Supabase).

* Entries live USER_CACHE_TTL_SECONDS (60 s) and the cache holds at most
  USER_CACHE_MAX_ENTRIES users (least recently used evicted first).
* What is cached is a plain copy of the user's column values — never a live
  ORM object — minus hashed_password, which therefore always comes from the
  database when a request needs it. On a hit, a fresh User is built from the
  copy and attached to the request's own session without a query
  (Session.merge(load=False)), so requests never share an object and any
  changes a request makes are saved normally.
* Any change to a user made through this process drops them from the cache:
  ORM flushes of a User (is_admin, is_active, profile …) and bulk
  UPDATE/DELETE statements against users (which clear the whole cache).
  Other processes/workers can serve a cached copy for up to the TTL.
"""

import time
from collections import OrderedDict
from typing import Any

from sqlalchemy import event, inspect
from sqlalchemy.orm import ORMExecuteState, Session, make_transient_to_detached

from app.models.user import User

USER_CACHE_TTL_SECONDS = 60.0
USER_CACHE_MAX_ENTRIES = 1024
_EXCLUDED = {"hashed_password"}

# user id -> (expiry, column values, credential stamp). The stamp
# (security.credential_stamp of the password hash) is kept instead of the
# hash itself, so token checks never need the excluded column.
_entries: "OrderedDict[str, tuple[float, dict[str, Any], str]]" = OrderedDict()


def _columns() -> list[str]:
    return [a.key for a in inspect(User).column_attrs if a.key not in _EXCLUDED]


def put(user: User) -> None:
    """Cache `user`, which must have been loaded with its password hash."""
    from app.core.security import credential_stamp

    values = {k: getattr(user, k) for k in _columns()}
    key = str(user.id)
    _entries[key] = (
        time.monotonic() + USER_CACHE_TTL_SECONDS,
        values,
        credential_stamp(user.hashed_password),
    )
    _entries.move_to_end(key)
    while len(_entries) > USER_CACHE_MAX_ENTRIES:
        _entries.popitem(last=False)


async def get_attached_with_stamp(user_id: str, session) -> tuple[User, str] | None:
    """The cached user, attached to `session` without a query, and their
    credential stamp; or None."""
    entry = _entries.get(str(user_id))
    if entry is None:
        return None
    expires_at, values, stamp = entry
    if time.monotonic() > expires_at:
        _entries.pop(str(user_id), None)
        return None
    _entries.move_to_end(str(user_id))
    user = User(**values)
    make_transient_to_detached(user)
    return await session.merge(user, load=False), stamp


async def get_attached(user_id: str, session) -> User | None:
    """The cached user, attached to `session` without a query, or None."""
    hit = await get_attached_with_stamp(user_id, session)
    return hit[0] if hit else None


def invalidate(user_id: Any) -> None:
    _entries.pop(str(user_id), None)


def clear() -> None:
    _entries.clear()


@event.listens_for(Session, "after_flush")
def _drop_flushed_users(session: Session, flush_context) -> None:
    for obj in list(session.dirty) + list(session.deleted):
        if isinstance(obj, User):
            invalidate(obj.id)


@event.listens_for(Session, "do_orm_execute")
def _drop_on_bulk_user_write(state: ORMExecuteState) -> None:
    if (state.is_update or state.is_delete) and state.bind_mapper is not None and state.bind_mapper.class_ is User:
        clear()
