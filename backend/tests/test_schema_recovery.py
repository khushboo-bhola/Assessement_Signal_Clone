import sqlite3

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core.database import Base, database_engine, engine, ensure_database_schema
from app.models import Conversation, Message, MessageReceipt, User


def test_upgrade_purges_retired_schema_without_losing_active_data(tmp_path):
    db_engine = database_engine(f"sqlite:///{tmp_path / 'upgrade.db'}")
    try:
        with db_engine.begin() as connection:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            config = Config("alembic.ini")
            config.attributes["connection"] = connection
            command.upgrade(config, "c802f44a691c")
            connection.exec_driver_sql(
                "INSERT INTO users (id, username, display_name, avatar_color, "
                "avatar_initials, password_hash, bio, is_online, created_at) "
                "VALUES ('user', 'alice', 'Alice', '#345678', 'A', '!', '', 0, CURRENT_TIMESTAMP)"
            )
            connection.exec_driver_sql(
                "INSERT INTO conversations (id, type, created_by, created_at, updated_at) "
                "VALUES ('chat', 'direct', 'user', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
            connection.exec_driver_sql(
                "INSERT INTO messages (id, conversation_id, sender_id, content, "
                "message_type, created_at, is_encrypted) VALUES "
                "('plain', 'chat', 'user', 'keep', 'file', CURRENT_TIMESTAMP, 0), "
                "('cipher', 'chat', 'user', 'discard', 'text', CURRENT_TIMESTAMP, 1), "
                "('call', 'chat', 'user', 'discard', 'call', CURRENT_TIMESTAMP, 0), "
                "('voice', 'chat', 'user', 'discard', 'voice', CURRENT_TIMESTAMP, 0)"
            )
            connection.exec_driver_sql(
                "INSERT INTO message_attachments (id, message_id, storage_key, "
                "original_filename, mime_type, attachment_type, size_bytes, created_at) "
                "VALUES ('file', 'plain', 'key', 'note.txt', 'text/plain', 'file', 2, CURRENT_TIMESTAMP), "
                "('audio', 'voice', 'audio-key', 'note.webm', 'audio/webm', 'voice', 2, CURRENT_TIMESTAMP)"
            )
            connection.exec_driver_sql(
                "INSERT INTO message_attachment_content (attachment_id, data) "
                "VALUES ('file', X'6f6b'), ('audio', X'6e6f')"
            )
            connection.exec_driver_sql(
                "INSERT INTO message_receipts (id, message_id, user_id, status, updated_at) "
                "VALUES ('receipt', 'plain', 'user', 'read', CURRENT_TIMESTAMP)"
            )
        ensure_database_schema(db_engine)
        with db_engine.connect() as connection:
            inspector = inspect(connection)
            assert set(inspector.get_table_names()) == set(Base.metadata.tables) | {
                "alembic_version"
            }
            for name, table in Base.metadata.tables.items():
                assert {
                    column["name"] for column in inspector.get_columns(name)
                } == set(table.columns.keys()), name
            assert connection.exec_driver_sql("SELECT content FROM messages").all() == [
                ("keep",)
            ]
            assert (
                connection.exec_driver_sql(
                    "SELECT data FROM message_attachment_content"
                ).scalar_one()
                == b"ok"
            )
            assert (
                connection.exec_driver_sql(
                    "SELECT status FROM message_receipts"
                ).scalar_one()
                == "read"
            )
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        db_engine.dispose()


def test_recreates_messages_and_removes_orphaned_receipts(tmp_path):
    path = tmp_path / "recovery.db"
    db_engine = database_engine(f"sqlite:///{path}")
    try:
        ensure_database_schema(db_engine)
        with Session(db_engine) as db, db.begin():
            author = User(
                username="author",
                display_name="Author",
                avatar_initials="A",
            )
            viewer = User(
                username="viewer",
                display_name="Viewer",
                avatar_initials="V",
            )
            db.add_all([author, viewer])
            db.flush()
            chat = Conversation(type="direct", created_by=author.id)
            db.add(chat)
            db.flush()
            message = Message(
                conversation_id=chat.id, sender_id=author.id, content="test"
            )
            db.add(message)
            db.flush()
            db.add(MessageReceipt(message_id=message.id, user_id=viewer.id))
        db_engine.dispose()

        # Simulate an administrative drop on a connection with FK checks disabled.
        with sqlite3.connect(path, autocommit=True) as raw:
            raw.execute("PRAGMA foreign_keys=OFF")
            raw.execute("DROP TABLE messages")
            assert (
                raw.execute("SELECT count(*) FROM message_receipts").fetchone()[0] == 1
            )

        ensure_database_schema(db_engine)
        assert set(Base.metadata.tables) <= set(inspect(db_engine).get_table_names())
        with Session(db_engine) as db:
            assert db.scalars(select(MessageReceipt)).all() == []
            assert len(db.scalars(select(User)).all()) == 2
            assert (
                db.connection().exec_driver_sql("PRAGMA foreign_key_check").first()
                is None
            )
    finally:
        db_engine.dispose()


def test_health_reports_dropped_table_and_recovery(client):
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE message_reactions")
    try:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["missing_tables"] == ["message_reactions"]
    finally:
        ensure_database_schema(engine)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["missing_tables"] == []


def test_completes_empty_partial_sqlite_schema_with_missing_revision(tmp_path):
    db_engine = database_engine(f"sqlite:///{tmp_path / 'partial.db'}")
    try:
        ensure_database_schema(db_engine)
        with db_engine.begin() as connection:
            connection.exec_driver_sql("DELETE FROM alembic_version")
            connection.exec_driver_sql("DROP TABLE message_reactions")
        ensure_database_schema(db_engine)
        with db_engine.connect() as connection:
            assert (
                len(
                    connection.exec_driver_sql(
                        "SELECT version_num FROM alembic_version"
                    ).all()
                )
                == 1
            )
            assert "message_reactions" in inspect(connection).get_table_names()
    finally:
        db_engine.dispose()
