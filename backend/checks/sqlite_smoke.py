"""Exercise fresh SQLite startup via HTTPS test clients."""

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import ALLOWED_ORIGINS, PRODUCTION
from app.core.database import SessionLocal, engine
from app.main import app
from app.models import User


def main():
    assert PRODUCTION
    assert engine.dialect.name == "sqlite"
    origin = ALLOWED_ORIGINS[0]
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        assert client.get("/health").json() == {
            "status": "ok",
            "db": "ok",
            "storage": "ok",
            "missing_tables": [],
        }
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(User)) == 0
        users = []
        for name, phone in (("Alice", "+12025550101"), ("Bob", "+12025550102")):
            result = client.post(
                "/api/auth/demo-otp/request", json={"phone_number": phone}
            )
            assert result.status_code == 200, result.text
            result = client.post(
                "/api/auth/demo-otp",
                json={"phone_number": phone, "display_name": name, "code": "123456"},
            )
            assert result.status_code == 201, result.text
            assert "set-cookie" not in result.headers
            assert result.json()["requires_pin_setup"]
            pin = client.post(
                "/api/auth/pin",
                headers={"Authorization": "Bearer " + result.json()["access_token"]},
                json={"pin": "951847"},
            )
            assert pin.status_code == 200 and pin.json()["has_pin"], pin.text
            rotated = client.post(
                "/api/auth/refresh",
                json={"refresh_token": result.json()["refresh_token"]},
            )
            assert rotated.status_code == 200
            users.append(
                (
                    result.json()["user"]["id"],
                    {"Authorization": "Bearer " + rotated.json()["access_token"]},
                )
            )
        (alice, a), (bob, b) = users
        chat = client.post(
            "/api/conversations/direct", headers=a, json={"user_id": bob}
        ).json()
        assert (
            client.post(
                "/api/conversations/direct", headers=b, json={"user_id": alice}
            ).json()["id"]
            == chat["id"]
        )
        path = f"/api/conversations/{chat['id']}"
        ticket = client.post("/api/auth/ws-ticket", headers=a).json()["ticket"]
        with client.websocket_connect(
            "/ws", subprotocols=["signal", "ticket." + ticket]
        ) as ws:
            assert ws.receive_json()["type"] == "presence:update"
            ws.send_json(
                {
                    "type": "message:send",
                    "conversation_id": chat["id"],
                    "content": "Plaintext message",
                }
            )
            message = ws.receive_json()["message"]
            assert message["content"] == "Plaintext message"
            assert "is_encrypted" not in message
            assert client.post(path + "/read", headers=b).json()["updated"] == 1
            assert ws.receive_json()["status"] == "read"
        upload = client.post(
            path + "/messages/media",
            headers=a,
            data={"attachment_type": "file"},
            files={"file": ("note.txt", b"Plaintext attachment", "text/plain")},
        )
        assert upload.status_code == 201, upload.text
        attachment = upload.json()["attachments"][0]
        assert (
            client.get(attachment["url"], headers=b).content == b"Plaintext attachment"
        )
        history = client.get(path + "/messages", headers=b).json()
        assert [item["content"] for item in history] == ["Plaintext message", ""]
        assert client.post("/api/auth/logout", headers=a).status_code == 200
        assert client.get("/api/auth/me", headers=a).status_code == 401


if __name__ == "__main__":
    main()
