import os
import subprocess
import sys
import tempfile
from pathlib import Path
from secrets import token_hex

from sqlalchemy import create_engine, text

from app.core.database import database_engine


def test_sqlite_engine_creates_directory_and_reopens_existing_data(tmp_path):
    database = tmp_path / "render-data" / "nested" / "signal.db"
    url = f"sqlite:///{database.as_posix()}"

    first = database_engine(url)
    try:
        assert database.parent.is_dir()
        with first.begin() as connection:
            assert connection.scalar(text("SELECT 1")) == 1
            connection.exec_driver_sql(
                "CREATE TABLE persistence_probe (value TEXT NOT NULL)"
            )
            connection.exec_driver_sql(
                "INSERT INTO persistence_probe (value) VALUES ('preserved')"
            )
    finally:
        first.dispose()

    second = database_engine(url)
    try:
        with second.connect() as connection:
            assert (
                connection.scalar(text("SELECT value FROM persistence_probe"))
                == "preserved"
            )
    finally:
        second.dispose()


def test_local_app_starts_with_relative_sqlite_url():
    backend = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(dir=backend, prefix=".sqlite-path-test-") as temp:
        database = Path(temp) / "local-data" / "nested" / "signal.db"
        relative = os.path.relpath(database, backend).replace("\\", "/")
        environment = os.environ | {
            "APP_ENV": "development",
            "SECRET_KEY": token_hex(32),
            "ALLOWED_ORIGINS": "http://127.0.0.1:3000",
            "DATABASE_URL": f"sqlite:///{relative}",
            "MIGRATION_DATABASE_URL": "",
            "MEDIA_STORAGE": "database",
            "UPLOAD_DIR": str(Path(temp) / "uploads"),
        }
        source = """
from fastapi.testclient import TestClient
from app.core.database import engine
from app.main import app
with TestClient(app) as client:
    response = client.get('/health')
    assert response.status_code == 200, response.text
    assert response.json()['db'] == 'ok'
assert engine.url.database
"""

        subprocess.run(
            [sys.executable, "-c", source],
            cwd=backend,
            env=environment,
            check=True,
            timeout=30,
            capture_output=True,
            text=True,
        )
        assert database.parent.is_dir()
        assert database.is_file()


def test_local_seed_supports_demo_phone_login(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    environment = os.environ | {
        "APP_ENV": "development",
        "SECRET_KEY": token_hex(32),
        "ALLOWED_ORIGINS": "http://127.0.0.1:3000",
        "DATABASE_URL": f"sqlite:///{tmp_path / 'signal.db'}",
        "MIGRATION_DATABASE_URL": "",
        "MEDIA_STORAGE": "database",
        "UPLOAD_DIR": str(tmp_path / "uploads"),
    }
    source = """
from fastapi.testclient import TestClient
from app.core.seed import main
from app.main import app

main()
main()
with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 54321)) as client:
    for phone in ("+12025550101", "+12025550102"):
        response = client.post("/api/auth/demo-otp/request", json={"phone_number": phone})
        assert response.status_code == 200 and not response.json()["requires_profile"], response.text
        login = client.post("/api/auth/demo-otp", json={"phone_number": phone, "code": "123456"})
        assert login.status_code == 200, login.text
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        pin = client.post("/api/auth/pin", json={"pin": "618507"}, headers=headers)
        assert pin.status_code == 200, pin.text
        chats = client.get("/api/conversations", headers=headers)
        assert chats.status_code == 200, chats.text
        assert {chat["type"] for chat in chats.json()} == {"direct", "group"}
        assert any(chat["last_message"] for chat in chats.json())
"""
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=backend,
        env=environment,
        check=False,
        timeout=30,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_alembic_uses_absolute_database_url_and_preserves_rows(tmp_path):
    database = tmp_path / "render-disk" / "nested" / "alembic.db"
    database_url = f"sqlite:///{database.as_posix()}"
    backend = Path(__file__).resolve().parents[1]
    environment = os.environ | {
        "APP_ENV": "production",
        "SECRET_KEY": token_hex(32),
        "ALLOWED_ORIGINS": "https://signal.example.com",
        "DATABASE_URL": database_url,
        "MIGRATION_DATABASE_URL": database_url,
        "MEDIA_STORAGE": "database",
    }

    def upgrade():
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=backend,
            env=environment,
            check=True,
            timeout=60,
            capture_output=True,
            text=True,
        )

    upgrade()
    assert database.parent.is_dir()
    assert database.is_file()
    with create_engine(database_url).begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE persistence_probe (value TEXT NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO persistence_probe (value) VALUES ('preserved')"
        )

    upgrade()

    with create_engine(database_url).connect() as connection:
        assert (
            connection.scalar(text("SELECT value FROM persistence_probe"))
            == "preserved"
        )
