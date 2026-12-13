from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from app.core.config import BACKEND, Settings
from app.services.storage_service import cloudinary_key, storage_key


def test_existing_provider_variable_names_are_mapped(monkeypatch, tmp_path):
    values = {
        "APP_ENV": "test",
        "SECRET_KEY": "random-test-secret-with-many-characters-90210",
        "ALLOWED_ORIGINS": "http://localhost:3000",
        "DATABASE_URL": f"sqlite:///{tmp_path / 'app.db'}",
        "MEDIA_STORAGE": "cloudinary",
        "CLOUDINARY_CLOUD_NAME": "cloud",
        "CLOUDINARY_API_KEY": "api-key",
        "CLOUDINARY_SECRET": "cloudinary-secret",
        "OTP_PROVIDER": "smtp",
        "SMTP_HOST": "smtp.gmail.com",
        "SMTP_PORT": "587",
        "SMTP_USER": "sender@example.com",
        "SMTP_PASS": "mail secret",
        "SMTP_FROM": "sender@example.com",
        "TURN_URLS": "turn:relay.example.com:3478",
        "TURN_USER_NAME": "turn-user",
        "TURN_PASS": "turn-password",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)

    configured = Settings.from_env()

    assert configured.database_url.startswith("sqlite:")
    assert configured.media_storage == "cloudinary"
    assert configured.cloudinary_api_secret == "cloudinary-secret"
    assert configured.otp_credentials["SMTP_USERNAME"] == "sender@example.com"
    assert configured.otp_credentials["SMTP_PASSWORD"] == "mailsecret"
    assert configured.otp_credentials["EMAIL_FROM"] == "sender@example.com"
    assert configured.turn_username == "turn-user"
    assert configured.turn_credential == "turn-password"


def test_cloudinary_storage_key_round_trip():
    key = storage_key("raw", "pdf", "signal/attachments/chat/file.pdf")

    assert cloudinary_key(key) == (
        "raw",
        "pdf",
        "signal/attachments/chat/file.pdf",
    )


def test_postgres_urls_are_normalized_and_migrations_can_use_a_separate_role(
    monkeypatch,
):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "random-production-secret-with-many-characters-90210")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://signal.example.com")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://signal_runtime:runtime-secret@db.example.com/signal?sslmode=require",
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql://signal_admin:admin-secret@db.example.com/signal?sslmode=require",
    )
    monkeypatch.setenv("MEDIA_STORAGE", "database")
    monkeypatch.setenv("OTP_PROVIDER", "demo")

    configured = Settings.from_env()

    assert configured.database_url.startswith("postgresql+psycopg://")
    assert configured.migration_database_url.startswith("postgresql+psycopg://")
    assert "signal_runtime" in configured.database_url
    assert "signal_admin" in configured.migration_database_url


def test_relative_sqlite_paths_resolve_from_backend_for_local_development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SECRET_KEY", "random-development-secret-with-many-characters-90210")
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://localhost:3000")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///data/local.db")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "")
    monkeypatch.setenv("MEDIA_STORAGE", "database")
    monkeypatch.setenv("OTP_PROVIDER", "demo")

    configured = Settings.from_env()

    expected = (BACKEND / "data/local.db").resolve()
    assert Path(make_url(configured.database_url).database).resolve() == expected
    assert configured.migration_database_url == configured.database_url


def test_production_rejects_relative_sqlite_database_paths(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "random-production-secret-with-many-characters-90210")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://signal.example.com")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./signal.db")
    monkeypatch.setenv("MIGRATION_DATABASE_URL", "")
    monkeypatch.setenv("MEDIA_STORAGE", "database")
    monkeypatch.setenv("OTP_PROVIDER", "demo")

    with pytest.raises(RuntimeError, match="absolute SQLite file path"):
        Settings.from_env()
