import logging
import os
from collections.abc import Generator
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import BACKEND, DATABASE_URL, MIGRATION_DATABASE_URL
from app.db.base import Base


def ensure_sqlite_database_directory(url: str) -> None:
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        return
    database = parsed.database
    if not database or database == ":memory:" or database.startswith("file:"):
        return

    path = Path(database)
    if not path.is_absolute():
        raise RuntimeError("SQLite database path must be absolute")
    directory = path.parent
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"SQLite database directory cannot be created: {directory}"
        ) from exc
    if not directory.is_dir() or not os.access(directory, os.W_OK | os.X_OK):
        raise RuntimeError(
            f"SQLite database directory must be writable by the application: {directory}"
        )
    if path.exists() and (
        not path.is_file() or not os.access(path, os.R_OK | os.W_OK)
    ):
        raise RuntimeError(
            f"SQLite database file must be readable and writable by the application: {path}"
        )


def database_engine(url: str):
    ensure_sqlite_database_directory(url)
    dialect = make_url(url).get_backend_name()
    options = {"pool_pre_ping": True, "hide_parameters": True}
    if dialect == "sqlite":
        options["connect_args"] = {"check_same_thread": False}
    else:
        options.update({"pool_size": 3, "max_overflow": 2, "pool_recycle": 300})
    engine = create_engine(url, **options)

    if dialect == "sqlite":
        @event.listens_for(engine, "connect")
        def configure_sqlite(connection, _record):
            cursor = connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=5000")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    return engine


engine = database_engine(DATABASE_URL)
migration_engine = (
    engine
    if MIGRATION_DATABASE_URL == DATABASE_URL
    else database_engine(MIGRATION_DATABASE_URL)
)


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


logger = logging.getLogger(__name__)


def missing_database_tables(connection: Connection) -> list[str]:
    from app import models  # noqa: F401 - register all model metadata

    return sorted(
        set(Base.metadata.tables) - set(inspect(connection).get_table_names())
    )


def repair_orphans(connection: Connection) -> None:
    # Dropping a parent with foreign-key enforcement disabled can strand
    # descendants. Defer checks until the entire graph has been repaired.
    connection.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
    for _ in range(len(Base.metadata.tables)):
        if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is None:
            return
        for child in reversed(Base.metadata.sorted_tables):
            for foreign in child.foreign_key_constraints:
                parent = foreign.referred_table.alias()
                missing_parent = ~(
                    select(1)
                    .select_from(parent)
                    .where(
                        *(
                            parent.c[item.column.key] == item.parent
                            for item in foreign.elements
                        )
                    )
                    .correlate(child)
                    .exists()
                )
                orphan = [item.parent.is_not(None) for item in foreign.elements]
                if (foreign.ondelete or "").upper() == "SET NULL":
                    statement = child.update().values(
                        {item.parent: None for item in foreign.elements}
                    )
                else:
                    statement = child.delete()
                connection.execute(statement.where(*orphan, missing_parent))
    if connection.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
        raise RuntimeError("Database recovery could not reconcile foreign keys")


def ensure_database_schema(target: Engine) -> None:
    from app import models  # noqa: F401 - register all model metadata

    if target.dialect.name != "sqlite":
        config = Config(str(BACKEND / "alembic.ini"))
        scripts = ScriptDirectory.from_config(config)
        expected_heads = set(scripts.get_heads())
        with migration_engine.begin() as connection:
            tables = set(inspect(connection).get_table_names())
            versioned = "alembic_version" in tables
            if tables and not versioned:
                raise RuntimeError(
                    "PostgreSQL database has an unversioned schema; refusing to modify it"
                )
            current_heads = (
                set(MigrationContext.configure(connection).get_current_heads())
                if versioned
                else set()
            )
            if current_heads != expected_heads:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
        with target.connect() as connection:
            remaining = missing_database_tables(connection)
        if remaining:
            raise RuntimeError(
                "PostgreSQL schema is missing tables: " + ", ".join(remaining)
            )
        return

    with target.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        tables = set(inspect(connection).get_table_names())
        config = Config(str(BACKEND / "alembic.ini"))
        config.attributes["connection"] = connection
        versioned = "alembic_version" in tables and bool(
            MigrationContext.configure(connection).get_current_heads()
        )
        bootstrap = not tables
        if versioned:
            command.upgrade(config, "head")
        elif tables and "alembic_version" in tables:
            # An empty or partially created schema can be completed after
            # confirming it contains no app rows and matches the current model.
            inspector = inspect(connection)
            for name in sorted(tables - {"alembic_version"}):
                table = Base.metadata.tables.get(name)
                if table is None or {
                    column["name"] for column in inspector.get_columns(name)
                } != set(table.c.keys()):
                    raise RuntimeError("Unversioned database has an incompatible table")
                if connection.scalar(select(1).select_from(table).limit(1)) is not None:
                    raise RuntimeError(
                        "Unversioned database contains data; schema adoption requires verification"
                    )
            bootstrap = True
        elif "messages" in tables:
            columns = {
                item["name"] for item in inspect(connection).get_columns("messages")
            }
            for column, declaration in (
                ("is_encrypted", "BOOLEAN DEFAULT 0 NOT NULL"),
                ("encryption_metadata", "TEXT"),
                ("story_reply_preview", "TEXT"),
            ):
                if column not in columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE messages ADD COLUMN {column} {declaration}"
                    )
        missing = missing_database_tables(connection)
        if missing and tables:
            logger.warning("Recreating missing database tables: %s", ", ".join(missing))
        Base.metadata.create_all(bind=connection)
        remaining = missing_database_tables(connection)
        if remaining:
            raise RuntimeError(
                "Database schema is missing tables: " + ", ".join(remaining)
            )
        if (
            tables
            and connection.exec_driver_sql("PRAGMA foreign_key_check").first()
            is not None
        ):
            logger.warning("Repairing orphaned database references")
            repair_orphans(connection)
        if bootstrap:
            command.stamp(config, "head")


def initialize_sqlite_schema() -> None:
    ensure_database_schema(engine)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db
