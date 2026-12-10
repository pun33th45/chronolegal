"""The WebSocket chat route is not exposed (audit P1-4).

It had no per-user LLM limit, no top_k clamp, no message-size cap and took
the access token in the query string; nothing in the frontend uses it (chat
is HTTP + SSE). It is therefore not mounted."""

import pytest
from fastapi.testclient import TestClient
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocketDisconnect


def test_app_has_no_websocket_routes():
    from app.main import app

    assert not [r for r in app.routes if isinstance(r, WebSocketRoute)]
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/ws")]


def test_ws_chat_cannot_be_opened():
    from app.main import app

    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/chat?token=anything"):
            pass


def test_rest_chat_routes_are_still_mounted():
    from app.main import app

    paths = {getattr(r, "path", None) for r in app.routes}
    assert {"/api/v1/chat/", "/api/v1/chat/stream"} <= paths
