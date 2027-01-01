from datetime import datetime, timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.database import SessionLocal
from app.models import User

from .conftest import auth, ws_url


def receive_type(socket, kind):
    for _ in range(8):
        event = socket.receive_json()
        if event["type"] == kind:
            return event
    raise AssertionError(f"{kind} not received")


def test_presence_broadcasts_last_disconnect_to_chat_peers(client):
    alice, bob = auth(client, "alice"), auth(client, "bob")
    alice_id = client.get("/api/auth/me", headers=alice).json()["id"]
    with client.websocket_connect(ws_url(client, bob)) as observer:
        receive_type(observer, "presence:update")
        with client.websocket_connect(ws_url(client, alice)):
            assert receive_type(observer, "presence:update") == {
                "type": "presence:update",
                "user_id": alice_id,
                "is_online": True,
                "last_seen": None,
            }
        offline = receive_type(observer, "presence:update")
        assert offline["user_id"] == alice_id
        assert offline["is_online"] is False
        when = datetime.fromisoformat(offline["last_seen"])
        assert when.utcoffset() == timedelta(0)
        with SessionLocal() as db:
            assert db.get(User, alice_id).last_seen == when
        with client.websocket_connect(ws_url(client, alice)):
            online = receive_type(observer, "presence:update")
            assert online["user_id"] == alice_id
            assert (
                online["is_online"] is True
                and online["last_seen"] == offline["last_seen"]
            )


def test_websocket_delivery_read_typing_and_auth(client):
    a = auth(client, "alice")
    b = auth(client, "bob")
    h = a
    chat = next(
        c
        for c in client.get("/api/conversations", headers=h).json()
        if c["name"] == "Bob Rivera"
    )
    with (
        client.websocket_connect(ws_url(client, a)) as wa,
        client.websocket_connect(ws_url(client, b)) as wb,
    ):
        receive_type(wa, "presence:update")
        receive_type(wb, "presence:update")
        receive_type(wa, "presence:update")
        wa.send_json(
            {
                "type": "message:send",
                "conversation_id": chat["id"],
                "content": "WebSocket test",
                "client_temp_id": "temp-1",
            }
        )
        own = receive_type(wa, "message:new")["message"]
        other = receive_type(wb, "message:new")["message"]
        assert own["id"] == other["id"] and own["status"] == "delivered"
        assert own["client_temp_id"] == "temp-1"
        wb.send_json({"type": "message:read", "conversation_id": chat["id"]})
        assert receive_type(wa, "receipt:update")["status"] == "read"
        wa.send_json({"type": "typing:start", "conversation_id": chat["id"]})
        assert (
            receive_type(wb, "typing:start")["user_id"]
            == client.get("/api/auth/me", headers=h).json()["id"]
        )
        assert any(
            m["id"] == own["id"]
            for m in client.get(
                f"/api/conversations/{chat['id']}/messages", headers=h
            ).json()
        )
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        client.websocket_connect("/ws?token=invalid") as bad,
    ):
        bad.receive_json()
    assert exc.value.code == 1008


def test_websocket_rejects_idor_and_malformed_payload(client):
    elena = auth(client, "elena")
    alice = auth(client, "alice")
    group = next(
        c
        for c in client.get("/api/conversations", headers=alice).json()
        if c["type"] == "group"
    )
    with client.websocket_connect(ws_url(client, elena)) as socket:
        receive_type(socket, "presence:update")
        socket.send_text("not-json")
        assert receive_type(socket, "error")["type"] == "error"
        socket.send_json(
            {
                "type": "message:send",
                "conversation_id": group["id"],
                "content": "blocked",
            }
        )
        assert receive_type(socket, "error")["message"] == "Not a conversation member"
        socket.send_json({"type": "typing:start", "conversation_id": group["id"]})
        assert receive_type(socket, "error")["message"] == "Not a conversation member"
