"""Auth contract and lifecycle checks against the isolated fixture database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_urlsafe
from threading import Barrier

import jwt
import pytest
from sqlalchemy import select, update
from starlette.websockets import WebSocketDisconnect

from app.core.config import SECRET_KEY
from app.core.database import SessionLocal
from app.core.rate_limit import SlidingWindow
from app.core.security import digest
from app.models import OTPChallenge, RefreshSession, User, WebSocketTicket, now

from .conftest import (
    DEMO_CODE,
    DEMO_PIN,
    auth,
    bearer,
    begin_demo_pin,
    login,
    login_identifier,
    register_demo,
    ws_url,
)
from .test_websocket import receive_type

ROOT = "/api/auth/"


def rotate(client, tokens):
    return client.post(
        ROOT + "refresh", json={"refresh_token": tokens["refresh_token"]}
    )


def me(client, tokens):
    return client.get(ROOT + "me", headers=bearer(tokens))


def request_otp(client, number):
    return client.post(ROOT + "demo-otp/request", json={"phone_number": number})


def redeem_otp(client, number, code=DEMO_CODE):
    return client.post(ROOT + "demo-otp", json={"phone_number": number, "code": code})


def verify_pin(client, challenge, pin):
    return client.post(ROOT + "demo-pin", json={"challenge": challenge, "pin": pin})


def test_demo_otp_does_not_claim_a_legacy_phone_identity(client):
    legacy_phone = "+12025550118"
    with SessionLocal.begin() as db:
        db.add(
            User(
                phone_number=legacy_phone,
                username="legacy",
                display_name="Legacy Contact",
                avatar_initials="LC",
            )
        )
    assert request_otp(client, legacy_phone).status_code == 409
    authenticated = auth(client, "alice")
    listed = client.get(
        "/api/users/search", params={"q": legacy_phone}, headers=authenticated
    ).json()
    assert [(user["username"], user["phone_number"]) for user in listed] == [
        ("legacy", legacy_phone)
    ]
    new_phone = "+12025550119"
    fresh = register_demo(client, new_phone, "Demo Visitor")
    assert fresh.status_code == 201
    session = fresh.json()
    assert session["requires_pin_setup"]
    assert me(client, session).status_code == 200
    assert client.get("/api/contacts", headers=bearer(session)).status_code == 403
    assert request_otp(client, new_phone).status_code == 409
    with SessionLocal() as db:
        user = db.get(User, session["user"]["id"])
        assert user.demo_phone_number == new_phone and user.phone_number is None


def test_demo_profile_completion_requires_pin_and_preserves_avatar(client):
    number = "+12025550129"
    assert request_otp(client, number).json() == {"requires_profile": True}
    profile = redeem_otp(client, number).json()
    assert "access_token" not in profile
    payload = {
        "profile_token": profile["profile_token"],
        "display_name": "Returning Demo",
        "avatar_color": "#abcdef",
    }
    created = client.post(ROOT + "complete-profile", json=payload)
    assert created.status_code == 200
    assert created.json()["user"]["avatar_color"] == "#abcdef"
    assert created.json()["requires_pin_setup"]
    assert client.post(ROOT + "complete-profile", json=payload).status_code == 400
    assert request_otp(client, number).status_code == 409


def test_demo_otp_hash_expiry_and_attempt_limits(client):
    number = "+12025550129"
    assert redeem_otp(client, number).status_code == 400
    assert request_otp(client, number).status_code == 200
    with SessionLocal.begin() as db:
        row = db.scalar(select(OTPChallenge))
        assert row.identifier == "demo:" + number
        assert len(row.otp_hash) == 64 and row.otp_hash != digest(DEMO_CODE)
        row.expires_at = now() - timedelta(seconds=1)
    assert redeem_otp(client, number).json()["detail"]["code"] == "OTP_EXPIRED"
    assert request_otp(client, number).status_code == 200
    wrong = redeem_otp(client, number, "654321")
    assert (
        wrong.status_code == 400 and wrong.json()["detail"]["remaining_attempts"] == 4
    )
    for _ in range(3):
        assert redeem_otp(client, number, "654321").status_code == 400
    assert redeem_otp(client, number, "654321").status_code == 429
    assert redeem_otp(client, number).status_code == 429
    assert request_otp(client, number).status_code == 200
    assert redeem_otp(client, number).json()["requires_profile"]


def test_demo_pin_reopens_account_and_lock_persists_across_challenges(client):
    number = "+12025550139"
    initial = register_demo(client, number, "Cross-device Demo").json()
    headers = bearer(initial)
    uid = initial["user"]["id"]
    assert (
        client.post(ROOT + "pin", headers=headers, json={"pin": DEMO_CODE}).status_code
        == 400
    )
    pin = "795068"
    assert (
        client.post(ROOT + "pin", headers=headers, json={"pin": pin}).status_code == 200
    )
    with SessionLocal.begin() as db:
        db.execute(
            update(RefreshSession).values(expires_at=now() - timedelta(seconds=1))
        )
    assert me(client, initial).status_code == 401
    assert rotate(client, initial).status_code == 401

    for remaining in range(4, 0, -1):
        ticket = begin_demo_pin(client, number)
        invalid = verify_pin(client, ticket, "795069")
        assert invalid.status_code == 400
        assert invalid.json()["detail"]["remaining_attempts"] == remaining
    assert (
        verify_pin(client, begin_demo_pin(client, number), "795069").status_code == 429
    )
    limited = verify_pin(client, begin_demo_pin(client, number), pin)
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 30

    with SessionLocal.begin() as db:
        db.execute(
            update(OTPChallenge)
            .where(OTPChallenge.identifier == "demo-pin:" + uid)
            .values(expires_at=now() - timedelta(seconds=1))
        )
    ticket = begin_demo_pin(client, number)
    signed_in = verify_pin(client, ticket, pin)
    assert signed_in.status_code == 200 and signed_in.json()["user"]["id"] == uid
    assert verify_pin(client, ticket, pin).status_code == 400


def test_pin_change_invalidates_existing_challenge(client):
    headers = auth(client, "alice")
    number = login_identifier("alice")
    ticket = begin_demo_pin(client, number)
    assert me(client, {"access_token": ticket}).status_code == 401
    assert (
        client.post(ROOT + "pin", headers=headers, json={"pin": "795068"}).status_code
        == 400
    )
    changed = client.post(
        ROOT + "pin", headers=headers, json={"pin": "795068", "current_pin": DEMO_PIN}
    )
    assert changed.status_code == 200 and changed.json()["user"]["has_pin"]
    assert verify_pin(client, ticket, "795068").status_code == 401
    new_ticket = begin_demo_pin(client, number)
    assert verify_pin(client, new_ticket, DEMO_PIN).status_code == 400
    assert verify_pin(client, new_ticket, "795068").status_code == 200
    assert client.delete(ROOT + "pin", headers=headers).status_code == 405


def test_rate_limits_and_headers(client):
    for _ in range(10):
        assert request_otp(client, login_identifier("alice")).status_code == 200
    blocked = request_otp(client, login_identifier("bob"))
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
    for _ in range(20):
        assert rotate(client, {"refresh_token": "invalid"}).status_code == 401
    assert rotate(client, {"refresh_token": "invalid"}).status_code == 429
    assert blocked.headers["x-frame-options"] == "DENY"
    assert blocked.headers["x-content-type-options"] == "nosniff"
    assert blocked.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_window_cleanup_and_thread_safety():
    clock = [0]
    limiter = SlidingWindow(clock=lambda: clock[0])
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert (
            list(pool.map(lambda _: limiter.retry_after("a", 5), range(20))).count(0)
            == 5
        )
    clock[0] = 61
    assert limiter.retry_after("b", 1) == 0 and "a" not in limiter.entries


def test_invalid_jwts(client):
    raw = login(client)["access_token"]
    payload = jwt.decode(raw, SECRET_KEY, algorithms=["HS256"])
    invalid = [
        raw + "bad",
        jwt.encode(payload, key=None, algorithm="none"),
        jwt.encode(payload, token_urlsafe(48), algorithm="HS256"),
    ]
    for changes in (
        {"exp": 1},
        {"type": "pin"},
        {"tv": 2},
        {"demo": True},
        {"iat": int(now().timestamp()) + 3600},
    ):
        invalid.append(
            jwt.encode({**payload, **changes}, SECRET_KEY, algorithm="HS256")
        )
    for key in ("sub", "exp", "iat", "jti", "type", "tv", "sid"):
        invalid.append(
            jwt.encode(
                {k: v for k, v in payload.items() if k != key},
                SECRET_KEY,
                algorithm="HS256",
            )
        )
    for token in invalid:
        assert me(client, {"access_token": token}).status_code == 401
    old_token = jwt.encode({**payload, "demo": False}, SECRET_KEY, algorithm="HS256")
    assert me(client, {"access_token": old_token}).status_code == 200


def test_refresh_replay_isolated_to_family(client):
    original = login(client)
    independent = login(client)
    successor = rotate(client, original).json()
    assert successor["access_token"] != original["access_token"]
    assert successor["refresh_token"] != original["refresh_token"]
    with SessionLocal() as db:
        lookup = select(RefreshSession).where(
            RefreshSession.token_hash == digest(original["refresh_token"])
        )
        row = db.scalar(lookup)
        renewed = db.scalar(
            select(RefreshSession).where(
                RefreshSession.token_hash == digest(successor["refresh_token"])
            )
        )
        assert row.revoked_at and row.token_family_id == renewed.token_family_id
    assert rotate(client, original).status_code == 401
    assert rotate(client, successor).status_code == 401
    assert me(client, successor).status_code == 401
    assert me(client, independent).status_code == 200


def test_simultaneous_refresh_serialized(client):
    tokens = login(client)
    barrier = Barrier(2)

    def renew(_):
        barrier.wait(timeout=5)
        return rotate(client, tokens)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(renew, range(2)))
    assert sorted(r.status_code for r in results) == [200, 401]
    assert (
        rotate(
            client, next(r.json() for r in results if r.status_code == 200)
        ).status_code
        == 401
    )


def test_current_logout_spares_other_sessions_and_device_routes_are_retired(client):
    one, two, other = login(client), login(client), login(client, "bob")
    headers = bearer(one)
    for method, path in (
        ("GET", "sessions"),
        ("DELETE", "sessions/obsolete-id"),
        ("POST", "logout-all"),
    ):
        assert client.request(method, ROOT + path, headers=headers).status_code == 404
    with client.websocket_connect(ws_url(client, headers)) as socket:
        receive_type(socket, "presence:update")
        assert client.post(ROOT + "logout", headers=headers).status_code == 200
        with pytest.raises(WebSocketDisconnect) as exc:
            receive_type(socket, "never")
        assert exc.value.code == 4401
    assert me(client, one).status_code == 401
    assert rotate(client, one).status_code == 401
    assert me(client, two).status_code == 200
    assert rotate(client, two).status_code == 200
    assert me(client, other).status_code == 200


def test_ticket_single_use_and_expiry(client):
    headers = auth(client, "alice")
    used = ws_url(client, headers)
    with client.websocket_connect(used) as ws:
        receive_type(ws, "presence:update")
        with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(used):
            pytest.fail("reused a valid ticket")
        assert exc.value.code == 1008
    expired = ws_url(client, headers)
    with SessionLocal.begin() as db:
        db.execute(
            update(WebSocketTicket).values(expires_at=now() - timedelta(seconds=1))
        )
    for url in [used, expired, "/ws?ticket=unknown", "/ws", "/ws?token=invalid"]:
        with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(url):
            pytest.fail("Invalid socket accepted")
        assert exc.value.code == 1008
    pending = ws_url(client, headers)
    client.post(ROOT + "logout", headers=headers)
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(pending):
        pytest.fail("Revoked session connected")
    assert exc.value.code == 1008


def test_preflight_and_cookie_free_auth(client):
    headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization,Content-Type",
    }
    result = client.options(ROOT + "ws-ticket", headers=headers)
    assert result.status_code == 200
    assert result.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-credentials" not in result.headers
    assert "authorization" in result.headers["access-control-allow-headers"].lower()
    assert (
        client.options(
            ROOT + "ws-ticket", headers={**headers, "Origin": "https://other.example"}
        ).status_code
        == 400
    )
    assert client.post(ROOT + "ws-ticket").status_code == 401


def test_live_devices_and_offline_transition(client):
    first, other = login(client), login(client)
    with (
        client.websocket_connect(ws_url(client, bearer(first))) as a,
        client.websocket_connect(ws_url(client, bearer(other))) as b,
    ):
        receive_type(a, "presence:update")
        assert client.post(ROOT + "logout", headers=bearer(first)).status_code == 200
        with pytest.raises(WebSocketDisconnect):
            receive_type(a, "never")
        assert me(client, other).json()["is_online"] is True
        assert client.post(ROOT + "logout", headers=bearer(other)).status_code == 200
        with pytest.raises(WebSocketDisconnect):
            receive_type(b, "never")
        with SessionLocal() as db:
            assert not db.get(User, first["user"]["id"]).is_online


def test_simultaneous_code_redemption(client):
    number = login_identifier("alice")
    assert request_otp(client, number).status_code == 200
    barrier = Barrier(2)

    def redeem(_):
        barrier.wait(timeout=5)
        return redeem_otp(client, number).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(redeem, range(2))) == [200, 400]
