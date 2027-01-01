from .conftest import auth, register_demo


def test_auth(client):
    assert client.get("/api/auth/demo-users").status_code == 404
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.get(
            "/api/auth/me", headers={"Authorization": "Bearer invalid"}
        ).status_code
        == 401
    )
    h = auth(client, "alice")
    assert client.get("/api/auth/me", headers=h).json()["username"] == "alice"
    assert (
        client.patch(
            "/api/auth/me", headers=h, json={"display_name": "Alice Updated"}
        ).status_code
        == 200
    )
    assert (
        client.get("/api/auth/me", headers=h).json()["display_name"] == "Alice Updated"
    )


def test_profile_avatar_updates_keep_generated_initials(client):
    h = auth(client, "alice")
    path = "/api/auth/me"
    updated = client.patch(path, headers=h, json={"avatar_color": "#0C8AaF"})
    assert updated.status_code == 200
    assert updated.json()["avatar_color"] == "#0C8AaF"
    assert updated.json()["avatar_initials"] == "AC"
    assert (
        client.patch(path, headers=h, json={"avatar_color": "#ABC"}).status_code == 422
    )
    renamed = client.patch(path, headers=h, json={"display_name": "Alice Rivera"})
    assert renamed.json()["avatar_initials"] == "AR"
    assert client.get(path, headers=h).json()["avatar_color"] == "#0C8AaF"


def test_contacts_and_direct_dedup(client):
    h = auth(client, "alice")
    bob = client.get("/api/users/search?q=bob", headers=h).json()[0]
    assert (
        client.post("/api/contacts", headers=h, json={"user_id": bob["id"]}).status_code
        == 409
    )
    new = register_demo(client, "+12025550178", "New Person").json()["user"]
    assert (
        client.post("/api/contacts", headers=h, json={"user_id": new["id"]}).status_code
        == 201
    )
    assert (
        client.post("/api/contacts", headers=h, json={"user_id": new["id"]}).status_code
        == 409
    )
    first = client.post(
        "/api/conversations/direct", headers=h, json={"user_id": new["id"]}
    ).json()
    second = client.post(
        "/api/conversations/direct", headers=h, json={"user_id": new["id"]}
    ).json()
    assert first["id"] == second["id"]


def test_group_idor(client):
    alice = auth(client, "alice")
    bob = auth(client, "bob")
    elena = auth(client, "elena")
    users = client.get("/api/contacts", headers=alice).json()
    ids = {u["username"]: u["id"] for u in users}
    group = next(
        c
        for c in client.get("/api/conversations", headers=alice).json()
        if c["type"] == "group"
    )
    path = f"/api/conversations/{group['id']}"
    assert client.get(path + "/messages", headers=elena).status_code == 403
    assert client.post(path + "/read", headers=elena).status_code == 403
    assert (
        client.post(
            path + "/members", headers=bob, json={"user_id": ids["elena"]}
        ).status_code
        == 403
    )
    assert (
        client.delete(path + "/members/" + ids["maya"], headers=bob).status_code == 403
    )
    assert (
        client.post(
            path + "/members", headers=alice, json={"user_id": ids["elena"]}
        ).status_code
        == 200
    )
    assert (
        client.delete(path + "/members/" + ids["elena"], headers=alice).status_code
        == 200
    )
    system = [
        m
        for m in client.get(path + "/messages", headers=alice).json()
        if m["message_type"] == "system"
    ]
    assert len(system) == 2


def test_last_admin_and_message_limits(client):
    alice = auth(client, "alice")
    group = next(
        c
        for c in client.get("/api/conversations", headers=alice).json()
        if c["type"] == "group"
    )
    me = client.get("/api/auth/me", headers=alice).json()
    assert (
        client.delete(
            f"/api/conversations/{group['id']}/members/{me['id']}", headers=alice
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/conversations/group",
            headers=alice,
            json={"name": " ", "member_ids": [me["id"]]},
        ).status_code
        == 400
    )


def test_seed_is_idempotent(client):
    from sqlalchemy import func, select

    from app.core.database import SessionLocal
    from app.core.seed import seed
    from app.models import Message, User

    messages = select(func.count()).select_from(Message)
    with SessionLocal() as db:
        users = select(func.count()).select_from(User)
        assert db.scalar(users) == 5
        assert db.scalar(messages) == 26
        seed(db)
        assert db.scalar(users) == 5
        assert db.scalar(messages) == 26
