from datetime import timedelta

import pytest
from sqlalchemy import select, update
from starlette.websockets import WebSocketDisconnect

from app.core.database import SessionLocal
from app.core.security import digest
from app.models import RefreshSession, User, now

from .conftest import auth, bearer, login, register_demo, ws_url
from .test_websocket import receive_type


def test_registration_and_revocation(client):
    result = register_demo(client, "+12025550159", "New User", username="new_user")
    assert result.status_code == 201
    assert result.json()["user"]["username"] == "new_user"
    assert not {"password", "password_hash", "phone_number", "token"}.intersection(
        result.json()["user"]
    )
    assert "set-cookie" not in result.headers
    token = result.json()["refresh_token"]
    headers = bearer(result.json())
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "new_user"))
        assert (
            db.scalar(
                select(RefreshSession).where(RefreshSession.token_hash == digest(token))
            ).user_id
            == user.id
        )
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_origin_and_validation(client):
    h = auth(client, "alice")
    foreign = {**h, "Origin": "https://untrusted.example"}
    assert (
        client.patch(
            "/api/auth/me", headers=foreign, json={"display_name": "bad"}
        ).status_code
        == 403
    )
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(ws_url(client, h), headers=foreign),
    ):
        pytest.fail("unexpected connection")
    result = client.post(
        "/api/auth/demo-pin", json={"challenge": "unused", "pin": "short-secret"}
    )
    assert result.status_code == 422 and "short-secret" not in result.text
    assert client.get("/api/users/search", params={"q": "%"}, headers=h).json() == []
    assert (
        client.patch(
            "/api/auth/me", headers=h, json={"display_name": "a" * 33000}
        ).status_code
        == 413
    )


def test_expiry(client):
    h = auth(client, "alice")
    url = ws_url(client, h)
    with SessionLocal.begin() as db:
        db.execute(
            update(RefreshSession).values(expires_at=now() - timedelta(seconds=1))
        )
    assert client.get("/api/auth/me", headers=h).status_code == 401
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(url):
        pytest.fail("unexpected connection")


def test_logout_closes_socket(client):
    h = auth(client, "alice")
    with client.websocket_connect(ws_url(client, h)) as socket:
        receive_type(socket, "presence:update")
        assert client.post("/api/auth/logout", headers=h).status_code == 200
        with pytest.raises(WebSocketDisconnect) as exc:
            receive_type(socket, "never")
        assert exc.value.code == 4401


def test_send_retry(client):
    h = auth(client, "alice")
    chat = client.get("/api/conversations", headers=h).json()[0]
    event = {
        "type": "message:send",
        "conversation_id": chat["id"],
        "content": "once",
        "client_temp_id": "unique",
    }
    with client.websocket_connect(ws_url(client, h)) as socket:
        for _ in range(2):
            socket.send_json(event)
            receive_type(socket, "message:new")
    history = client.get(f"/api/conversations/{chat['id']}/messages", headers=h).json()
    assert sum(m["content"] == "once" for m in history) == 1


def test_session_rotation(client):
    first = login(client)
    h = bearer(first)
    with client.websocket_connect(ws_url(client, h)) as socket:
        receive_type(socket, "presence:update")
        result = client.post(
            "/api/auth/refresh", json={"refresh_token": first["refresh_token"]}
        )
        assert result.status_code == 200
        assert (
            client.get("/api/auth/me", headers=bearer(result.json())).status_code == 200
        )
        assert (
            client.post("/api/auth/logout", headers=bearer(result.json())).status_code
            == 200
        )
        with pytest.raises(WebSocketDisconnect):
            receive_type(socket, "never")
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_history_cursor(client):
    h = auth(client, "alice")
    chats = client.get("/api/conversations", headers=h).json()
    path = f"/api/conversations/{chats[0]['id']}/messages"
    history = client.get(path, headers=h).json()
    assert history[0]["created_at"].endswith(("Z", "+00:00"))
    assert (
        client.get(path, params={"before": history[2]["id"]}, headers=h).json()
        == history[:2]
    )
    assert (
        client.get(
            path, params={"before": chats[1]["last_message"]["id"]}, headers=h
        ).status_code
        == 400
    )
