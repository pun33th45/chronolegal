"""
WebSocket endpoint for real-time bidirectional chat.
Clients connect once, then send/receive JSON messages.

NOT MOUNTED (app/main.py): the frontend chats over HTTP + SSE
(/api/v1/chat/ and /api/v1/chat/stream) and nothing uses this route. It
lacked the REST route's per-user LLM limit, top_k clamp and message-size cap,
and took the access token in the query string (logged by proxies), so it is
disabled rather than left exposed. The module stays because unit tests call
ws_chat directly. Do not mount it again without adding those protections.
"""

import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from loguru import logger

from app.core.database import AsyncSessionLocal
from app.core.security import access_token_payload, credential_stamp, stamp_matches
from app.schemas.conversation import ConversationCreate
from app.services.ai.rag_pipeline import RAGPipeline
from app.services.legal.access import retrieval_scope, visible_history
from app.services.legal.conversation_service import ConversationService
from app.services.legal.user_service import UserService

router = APIRouter()


class ConnectionManager:
    def __init__(self) -> None:
        # Multiple tabs/devices for the same user each get their own
        # WebSocket, so each user_id maps to a *set* of connections rather
        # than a single one — otherwise a second connection silently
        # overwrites the first, and that first connection's eventual
        # disconnect pops the (still-open) second one out of the map.
        self._connections: dict[str, set[WebSocket]] = {}

    async def connect(self, user_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.setdefault(user_id, set()).add(ws)
        logger.info(f"WS connected: user_id={user_id}")

    def disconnect(self, user_id: str, ws: WebSocket) -> None:
        conns = self._connections.get(user_id)
        if conns:
            conns.discard(ws)
            if not conns:
                self._connections.pop(user_id, None)
        logger.info(f"WS disconnected: user_id={user_id}")

    async def send(self, user_id: str, data: dict[str, Any]) -> None:
        for ws in list(self._connections.get(user_id, ())):
            await ws.send_text(json.dumps(data))


manager = ConnectionManager()


async def _ws_user_id(token: str) -> str | None:
    """The user id for a websocket access token, or None. Same rules as
    get_current_user: a valid access token, an existing active account, and
    the account's current credential stamp (a password change ends the
    session)."""
    try:
        claims = access_token_payload(token)
    except ValueError:
        return None
    async with AsyncSessionLocal() as db:
        user = await UserService(db).get_by_id(claims["sub"])
        if (
            user is None
            or not user.is_active
            or not stamp_matches(claims, credential_stamp(user.hashed_password))
        ):
            return None
    return claims["sub"]


@router.websocket("/ws/chat")
async def ws_chat(websocket: WebSocket, token: str | None = None):
    # Authenticate via query-param token
    if not token:
        await websocket.close(code=4001, reason="Token required")
        return
    user_id = await _ws_user_id(token)
    if user_id is None:
        await websocket.close(code=4001, reason="Invalid token")
        return

    await manager.connect(user_id, websocket)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await manager.send(user_id, {"type": "error", "error": "Invalid JSON"})
                continue

            msg_type = msg.get("type")

            if msg_type == "ping":
                await manager.send(user_id, {"type": "pong"})

            elif msg_type == "chat":
                query = msg.get("message", "").strip()
                conversation_id = msg.get("conversation_id")

                if not query:
                    continue

                # The connection outlives the checks made when it opened:
                # re-check the token before each question, so a password
                # change or deactivation ends this session too.
                if await _ws_user_id(token) is None:
                    await websocket.send_text(
                        json.dumps({"type": "error", "error": "Session expired"})
                    )
                    manager.disconnect(user_id, websocket)
                    await websocket.close(code=4001, reason="Session expired")
                    return

                # Stream back chunks
                await manager.send(
                    user_id, {"type": "start", "conversation_id": conversation_id}
                )

                full_answer = ""
                try:
                    async with AsyncSessionLocal() as db:
                        conv_svc = ConversationService(db)
                        if conversation_id:
                            import uuid

                            conv = await conv_svc.get(
                                uuid.UUID(conversation_id), uuid.UUID(user_id)
                            )
                            if conv is None:
                                await manager.send(
                                    user_id,
                                    {
                                        "type": "error",
                                        "error": "Conversation not found",
                                        "conversation_id": conversation_id,
                                    },
                                )
                                continue
                        else:
                            conv = await conv_svc.create(
                                ConversationCreate(), uuid.UUID(user_id)
                            )
                            conversation_id = str(conv.id)

                        history = await visible_history(
                            db, await conv_svc.get_messages(conv.id, limit=10), user_id
                        )
                        await conv_svc.add_message(conv.id, role="user", content=query)
                        await db.commit()
                        # Per message: the user's readable judgments can
                        # change between messages (uploads, deletions).
                        rag = RAGPipeline(scope=await retrieval_scope(db, user_id))

                    async for chunk in rag.stream(
                        query=query,
                        conversation_history=history,
                        top_k=msg.get("top_k", 5),
                    ):
                        payload = chunk.model_dump()
                        payload["conversation_id"] = conversation_id
                        await manager.send(user_id, payload)
                        if chunk.type == "text":
                            full_answer += chunk.content or ""

                    # Persist answer
                    async with AsyncSessionLocal() as db:
                        conv_svc = ConversationService(db)
                        import uuid

                        await conv_svc.add_message(
                            uuid.UUID(conversation_id),
                            role="assistant",
                            content=full_answer,
                        )
                        await db.commit()

                except Exception as e:
                    logger.error(f"WS chat error: {e}")
                    await manager.send(
                        user_id,
                        {
                            "type": "error",
                            "error": "An internal error occurred while processing your message.",
                        },
                    )

            else:
                await manager.send(
                    user_id, {"type": "error", "error": f"Unknown type: {msg_type}"}
                )

    except WebSocketDisconnect:
        manager.disconnect(user_id, websocket)
