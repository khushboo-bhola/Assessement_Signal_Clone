from .conftest import auth, conversation, ws_url
from .test_media_security import png, upload
from .test_websocket import receive_type


def test_retired_chat_routes_and_events_are_unavailable(client):
    alice = auth(client, "alice")
    direct = conversation(client, alice, "Bob Rivera")
    group = conversation(client, alice, "Engineering Team")
    for method, path in (
        ("GET", "/api/calls/ice-servers"),
        ("GET", "/api/stories/feed"),
        ("GET", f"/api/conversations/{group}/active-call"),
        ("POST", "/api/stories"),
        ("POST", "/api/keys/bundles/batch"),
    ):
        assert client.request(method, path, headers=alice).status_code == 404

    with client.websocket_connect(ws_url(client, alice)) as socket:
        for kind, target in (("call:invite", direct), ("group_call:start", group)):
            socket.send_json({"type": kind, "conversation_id": target})
            assert receive_type(socket, "error")["message"] == "Invalid event"


def test_plaintext_chat_rejects_retired_fields_without_writing(client):
    alice = auth(client, "alice")
    direct = conversation(client, alice, "Bob Rivera")
    text = {
        "type": "message:send",
        "conversation_id": direct,
        "client_temp_id": "plaintext-only",
        "content": "Visible reply",
    }
    with client.websocket_connect(ws_url(client, alice)) as socket:
        socket.send_json({**text, "is_encrypted": True, "encryption_metadata": {}})
        error = receive_type(socket, "error")
        assert error["message"] == "Invalid event"
        assert error["client_temp_id"] == text["client_temp_id"]
        socket.send_json(text)
        message = receive_type(socket, "message:new")["message"]
        assert message["content"] == text["content"]
        assert (
            not {"is_encrypted", "encryption_metadata", "story_reply_preview"}
            & message.keys()
        )

    rejected = upload(
        client, alice, direct, "picture.png", png(), "image", encryption_metadata="{}"
    )
    assert rejected.status_code == 400
    posted = upload(client, alice, direct, "picture.png", png(), "image").json()
    assert not {"duration_ms", "waveform"} & posted["attachments"][0].keys()
    history = client.get(f"/api/conversations/{direct}/messages", headers=alice).json()
    assert history[-2:] == [message, posted]
