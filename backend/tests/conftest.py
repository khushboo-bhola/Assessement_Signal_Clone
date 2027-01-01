import os
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

TEST_DIR = TemporaryDirectory(
    prefix=".test-runtime-", dir=Path(__file__).resolve().parents[1]
)
DB_FILE = Path(TEST_DIR.name) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE}"
os.environ["MIGRATION_DATABASE_URL"] = ""
os.environ["UPLOAD_DIR"] = str(DB_FILE.parent / "uploads")
os.environ["MEDIA_STORAGE"] = "filesystem"
os.environ["MAX_FILE_SIZE_MB"] = "25"
os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = token_hex(32)
os.environ["ALLOWED_ORIGINS"] = "http://localhost:3000"
from app.core.database import Base, SessionLocal, engine
from app.core.rate_limit import limiter
from app.core.security import encode_pin
from app.core.seed import PEOPLE, seed
from app.main import app
from app.models import User

DEMO_CODE = "123456"
DEMO_PIN = "493827"
DEMO_PIN_HASH = encode_pin(DEMO_PIN)


@pytest.fixture
def client():
    limiter.clear()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(app, headers={"Origin": "http://localhost:3000"}) as test_client:
        with SessionLocal() as db:
            seed(db)
            db.execute(update(User).values(pin_hash=DEMO_PIN_HASH))
            db.commit()
        yield test_client


def login_identifier(username):
    return next((phone for _, phone, name, _ in PEOPLE if username == name), username)


def login(client, username="alice"):
    challenge = begin_demo_pin(client, login_identifier(username))
    result = client.post(
        "/api/auth/demo-pin", json={"challenge": challenge, "pin": DEMO_PIN}
    )
    assert result.status_code == 200, result.text
    return result.json()


def begin_demo_pin(client, phone):
    body = {"phone_number": phone}
    request = client.post("/api/auth/demo-otp/request", json=body)
    assert request.status_code == 200, request.text
    result = client.post("/api/auth/demo-otp", json={**body, "code": DEMO_CODE})
    assert result.status_code == 200, result.text
    return result.json()["demo_pin_challenge"]


def register_demo(client, phone, display_name, *, username=None):
    body = {"phone_number": phone}
    request = client.post("/api/auth/demo-otp/request", json=body)
    assert request.status_code == 200, request.text
    return client.post(
        "/api/auth/demo-otp",
        json={
            **body,
            "code": DEMO_CODE,
            "display_name": display_name,
            "username": username,
        },
    )


def bearer(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


def auth(client, username):
    return bearer(login(client, username))


def conversation(client, headers, name):
    return next(
        chat["id"]
        for chat in client.get("/api/conversations", headers=headers).json()
        if chat["name"] == name
    )


def ws_url(client, headers):
    result = client.post("/api/auth/ws-ticket", headers=headers)
    assert result.status_code == 200
    return "/ws?ticket=" + result.json()["ticket"]
