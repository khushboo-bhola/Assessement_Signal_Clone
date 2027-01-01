"""Remove retired feature tables and columns from the assignment schema."""

import sqlalchemy as sa
from alembic import op

revision = "da2b71e564af"
down_revision = "c802f44a691c"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    for table in (
        "call_participants",
        "call_logs",
        "story_views",
        "stories",
        "one_time_pre_keys",
        "user_key_bundles",
    ):
        op.drop_table(table)

    messages = sa.table(
        "messages",
        sa.column("id"),
        sa.column("message_type"),
        sa.column("is_encrypted"),
    )
    attachments = sa.table(
        "message_attachments", sa.column("message_id"), sa.column("attachment_type")
    )
    op.execute(
        messages.delete().where(
            sa.or_(
                messages.c.is_encrypted,
                messages.c.message_type.in_(("call", "voice")),
                messages.c.id.in_(
                    sa.select(attachments.c.message_id).where(
                        attachments.c.attachment_type == "voice"
                    )
                ),
            )
        )
    )
    sessions = sa.table("refresh_sessions", sa.column("demo"))
    op.execute(sessions.delete().where(sessions.c.demo))

    op.drop_index("ix_users_verified_email", table_name="users")
    for table, columns in (
        ("users", ("verified_email", "auth_kind", "password_hash", "bio")),
        ("messages", ("is_encrypted", "encryption_metadata", "story_reply_preview")),
        (
            "refresh_sessions",
            ("demo", "user_agent", "ip_address", "replaced_by_id", "last_used_at"),
        ),
    ):
        for column in columns:
            op.drop_column(table, column)

    if connection.dialect.name == "sqlite":
        # Rebuilding the parent cascades BLOB rows even when their files are retained.
        connection.exec_driver_sql(
            "CREATE TEMP TABLE retained_attachment_bytes AS SELECT * FROM message_attachment_content"
        )
        table = sa.Table("message_attachments", sa.MetaData(), autoload_with=connection)
        old_check = next(
            check
            for check in table.constraints
            if isinstance(check, sa.CheckConstraint)
            and "attachment_type" in str(check.sqltext)
        )
        table.constraints.remove(old_check)
        with op.batch_alter_table("message_attachments", copy_from=table) as batch:
            batch.drop_column("duration_ms")
            batch.drop_column("waveform_json")
            batch.create_check_constraint(
                "ck_attachment_type", "attachment_type IN ('image','file')"
            )
        connection.exec_driver_sql(
            "INSERT OR IGNORE INTO message_attachment_content (attachment_id, data) "
            "SELECT attachment_id, data FROM retained_attachment_bytes"
        )
        connection.exec_driver_sql("DROP TABLE retained_attachment_bytes")
    else:
        checks = sa.inspect(connection).get_check_constraints("message_attachments")
        old_check = next(
            check["name"] for check in checks if "attachment_type" in check["sqltext"]
        )
        op.drop_constraint(old_check, "message_attachments", type_="check")
        op.drop_column("message_attachments", "duration_ms")
        op.drop_column("message_attachments", "waveform_json")
        op.create_check_constraint(
            "ck_attachment_type",
            "message_attachments",
            "attachment_type IN ('image','file')",
        )


def downgrade():
    raise RuntimeError(
        "Retired data cannot be restored by downgrade; restore a database backup."
    )
