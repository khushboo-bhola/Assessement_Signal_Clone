import io
import struct
import zlib
from dataclasses import replace
from datetime import timedelta

from app.core.config import UPLOAD_DIR, settings
from app.core.database import SessionLocal
from app.models import Message, MessageAttachment, MessageAttachmentContent, now
from app.routers import messages as message_routes
from app.services import expiration_worker
from app.services.storage_service import CloudinaryDownload

from .conftest import auth, ws_url
from .test_websocket import receive_type


def png():
    def box(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + box(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + box(b"IDAT", zlib.compress(b"\x00\x55\x66\x77"))
        + box(b"IEND", b"")
    )


def upload(client, headers, chat_id, name, data, kind, mime="image/png", **fields):
    return client.post(
        f"/api/conversations/{chat_id}/messages/media",
        headers=headers,
        data={"attachment_type": kind, **fields},
        files={"file": (name, io.BytesIO(data), mime)},
    )


def chat(client, headers):
    return next(
        c
        for c in client.get("/api/conversations", headers=headers).json()
        if c["name"] == "Bob Rivera"
    )


def test_cloudinary_upload_download_range_and_expiry(client, monkeypatch):
    class InMemoryCloudinary:
        def __init__(self):
            self.objects = {}

        async def upload_file(self, public_id, path, content_type):
            assert public_id.startswith("signal/attachments/") and content_type
            key = f"cloudinary:image:png:{public_id}"
            self.objects[key] = path.read_bytes()
            return key

        async def download_file(self, key, range_header=None):
            data = self.objects[key]
            headers = {"accept-ranges": "bytes", "content-length": str(len(data))}
            status_code = 200
            if range_header:
                assert range_header == "bytes=0-3"
                headers["content-range"] = f"bytes 0-3/{len(data)}"
                data = data[:4]
                headers["content-length"] = str(len(data))
                status_code = 206
            return CloudinaryDownload(data, status_code, headers)

        async def delete_file(self, key):
            self.objects.pop(key, None)

    memory = InMemoryCloudinary()
    monkeypatch.setattr(
        message_routes, "settings", replace(settings, media_storage="cloudinary")
    )
    monkeypatch.setattr(message_routes, "get_cloudinary_storage", lambda: memory)
    monkeypatch.setattr(expiration_worker, "get_cloudinary_storage", lambda: memory)
    alice, bob, elena = (auth(client, user) for user in ("alice", "bob", "elena"))
    chat_id = chat(client, alice)["id"]
    for name in (
        "file.pdf",
        "file.zip",
        "file.customext",
        "file.svg",
        "file.html",
        "file.mp4",
        "file",
    ):
        result = upload(
            client,
            alice,
            chat_id,
            name,
            b"arbitrary data",
            "file",
            mime="application/octet-stream",
        )
        assert result.status_code == 201, result.text
        attachment = result.json()["attachments"][0]
        assert attachment["attachment_type"] == "file"
        response = client.get(attachment["url"], headers=bob)
        assert response.content == b"arbitrary data"
        assert response.headers["content-disposition"].startswith("attachment")
        if name.endswith((".svg", ".html")):
            assert response.headers["content-type"] == "application/octet-stream"
            assert response.headers["content-security-policy"] == "default-src 'none'"
            assert response.headers["x-content-type-options"] == "nosniff"
    result = upload(client, alice, chat_id, "photo.png", png(), "image")
    url = result.json()["attachments"][0]["url"]
    assert (
        client.get(url, headers=bob).headers["content-disposition"].startswith("inline")
    )
    assert client.get(url, headers=elena).status_code == 403
    photo = result.json()
    attachment = photo["attachments"][0]
    partial = client.get(url, headers={**bob, "Range": "bytes=0-3"})
    assert partial.status_code == 206 and partial.content == png()[:4]
    assert partial.headers["content-type"] == "image/png"
    with SessionLocal.begin() as db:
        key = db.get(MessageAttachment, attachment["id"]).storage_key
        db.get(Message, photo["id"]).expires_at = now() - timedelta(seconds=2)
    assert client.portal.call(expiration_worker.expire_messages) >= 1
    assert key not in memory.objects


def test_database_image_preserves_authorization_and_range(client, monkeypatch):
    monkeypatch.setattr(
        message_routes, "settings", replace(settings, media_storage="database")
    )
    alice, bob, elena = (auth(client, user) for user in ("alice", "bob", "elena"))
    payload = png()
    chat_id = chat(client, alice)["id"]
    result = upload(client, alice, chat_id, "image.png", payload, "image")
    assert result.status_code == 201
    message = result.json()
    history = client.get(f"/api/conversations/{chat_id}/messages", headers=bob).json()
    assert history[-1] == message
    attachment = message["attachments"][0]
    with SessionLocal() as db:
        assert db.get(MessageAttachmentContent, attachment["id"]).data == payload

    assert client.get(attachment["url"]).status_code == 401
    assert client.get(attachment["url"], headers=elena).status_code == 403
    served = client.get(attachment["url"], headers=bob)
    assert served.content == payload
    assert served.headers["content-type"] == "image/png"
    assert served.headers["content-disposition"].startswith("inline")
    partial = client.get(
        attachment["url"],
        headers={**alice, "Range": "bytes=0-3", "If-Range": served.headers["etag"]},
    )
    assert partial.status_code == 206
    assert partial.content == payload[:4]


def test_png_broadcast_history_and_duplicate(client):
    alice, bob = auth(client, "alice"), auth(client, "bob")
    conversation = chat(client, alice)
    identifier = "photo-test-1"
    with client.websocket_connect(ws_url(client, bob)) as socket:
        receive_type(socket, "presence:update")
        result = upload(
            client,
            alice,
            conversation["id"],
            "photo.png",
            png(),
            "image",
            content="A picture",
            client_temp_id=identifier,
        )
        assert result.status_code == 201, result.text
        message = result.json()
        assert (
            message["message_type"] == "image"
            and message["client_temp_id"] == identifier
        )
        assert len(message["attachments"]) == 1
        attachment = message["attachments"][0]
        assert attachment["url"] == "/api/attachments/" + attachment["id"]
        assert "storage_key" not in attachment
        broadcast = receive_type(socket, "message:new")["message"]
        assert (
            broadcast["id"] == message["id"]
            and broadcast["attachments"] == message["attachments"]
        )
        retry = upload(
            client,
            alice,
            conversation["id"],
            "photo.png",
            png(),
            "image",
            client_temp_id=identifier,
        )
        assert retry.json()["id"] == message["id"]
    history = client.get(
        f"/api/conversations/{conversation['id']}/messages", headers=alice
    ).json()
    assert sum(m["id"] == message["id"] for m in history) == 1
    latest = client.get("/api/conversations", headers=alice).json()
    assert (
        next(c for c in latest if c["id"] == conversation["id"])["last_message"][
            "attachments"
        ][0]["id"]
        == attachment["id"]
    )
    with SessionLocal() as db:
        assert db.get(Message, message["id"])
        assert db.get(MessageAttachment, attachment["id"])
    served = client.get(attachment["url"], headers=bob)
    assert served.content == png() and served.headers["content-type"].startswith(
        "image/png"
    )
    assert served.headers["content-disposition"].startswith("inline")
    assert served.headers["content-security-policy"] == "default-src 'none'"
    assert (
        client.get(attachment["url"] + "?download=1", headers=alice)
        .headers["content-disposition"]
        .startswith("attachment")
    )


def test_voice_upload_is_rejected_and_regular_files_download(client):
    alice = auth(client, "alice")
    conversation = chat(client, alice)
    voice = upload(
        client,
        alice,
        conversation["id"],
        "memo.wav",
        b"retired voice upload",
        "voice",
        mime="audio/wav",
        duration_ms="100",
        waveform="[0.5]",
    )
    assert voice.status_code == 400
    pdf = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"
    document = upload(client, alice, conversation["id"], "report.pdf", pdf, "file")
    assert document.status_code == 201
    data = client.get(document.json()["attachments"][0]["url"], headers=alice)
    assert data.content == pdf and data.headers["content-disposition"].startswith(
        "attachment"
    )
    assert data.headers["x-content-type-options"] == "nosniff"


def test_spoof_block_size_and_traversal(client):
    alice = auth(client, "alice")
    conversation = chat(client, alice)
    identifier = conversation["id"]
    for name, body in [
        ("fake.png", b"<html><script>alert(1)</script></html>"),
        ("evil.svg", png()),
        ("index.html", png()),
        ("program.js", png()),
    ]:
        result = upload(client, alice, identifier, name, body, "image")
        assert result.status_code == 201
        attachment = result.json()["attachments"][0]
        assert attachment["attachment_type"] == "file"
        download = client.get(attachment["url"], headers=alice)
        assert download.headers["content-disposition"].startswith("attachment")
    assert (
        upload(
            client,
            alice,
            identifier,
            "huge.png",
            png() + b"0" * (25 * 1024 * 1024),
            "image",
        ).status_code
        == 413
    )
    result = upload(client, alice, identifier, "../../etc/passwd.png", png(), "image")
    assert result.status_code == 201
    attachment = result.json()["attachments"][0]
    assert attachment["original_filename"] == "passwd.png"
    with SessionLocal() as db:
        stored = db.get(MessageAttachment, attachment["id"])
        assert (
            (UPLOAD_DIR / stored.storage_key)
            .resolve()
            .is_relative_to(UPLOAD_DIR.resolve())
        )
        assert "/" not in stored.storage_key


def test_idor_and_missing(client):
    alice, elena = auth(client, "alice"), auth(client, "elena")
    group = next(
        c
        for c in client.get("/api/conversations", headers=alice).json()
        if c["type"] == "group"
    )
    assert (
        upload(client, elena, group["id"], "image.png", png(), "image").status_code
        == 403
    )
    result = upload(client, alice, group["id"], "image.png", png(), "image")
    url = result.json()["attachments"][0]["url"]
    assert client.get(url, headers=elena).status_code == 403
    assert client.get(url).status_code == 401
    assert client.get("/api/attachments/missing", headers=alice).status_code == 404
    assert client.get(url, headers=alice).status_code == 200
    with SessionLocal() as db:
        key = db.get(
            MessageAttachment, result.json()["attachments"][0]["id"]
        ).storage_key
    (UPLOAD_DIR / key).unlink()
    assert client.get(url, headers=alice).status_code == 404
