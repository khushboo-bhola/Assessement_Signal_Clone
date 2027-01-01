"""Add public key bundles, encrypted envelopes and stories."""

import sqlalchemy as sa
from alembic import op

revision = "c802f44a691c"
down_revision = "a6b9ab5cd010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "messages",
        sa.Column(
            "is_encrypted", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column("messages", sa.Column("encryption_metadata", sa.Text()))
    op.add_column("messages", sa.Column("story_reply_preview", sa.Text()))
    op.create_table(
        "user_key_bundles",
        sa.Column(
            "user_id",
            sa.String(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        *(
            sa.Column(name, sa.Text(), nullable=False)
            for name in (
                "identity_public_key",
                "signing_public_key",
                "signed_pre_key",
                "signed_pre_key_signature",
            )
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "one_time_pre_keys",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("public_key", sa.Text(), nullable=False),
        sa.Column("consumed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "key_id"),
    )
    op.create_table(
        "stories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "author_id",
            sa.String(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("story_type", sa.String(10), nullable=False),
        sa.Column("text_content", sa.Text()),
        sa.Column("background_style", sa.String(64)),
        sa.Column("font_style", sa.String(32), nullable=False),
        sa.Column("storage_key", sa.String(255)),
        sa.Column("mime_type", sa.String(100)),
        sa.Column("privacy_mode", sa.String(20), nullable=False),
        sa.Column("target_user_ids_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("story_type IN ('text', 'image', 'video')"),
        sa.CheckConstraint("privacy_mode IN ('contacts', 'except', 'only')"),
    )
    op.create_table(
        "story_views",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "story_id",
            sa.String(36),
            sa.ForeignKey("stories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "viewer_id",
            sa.String(36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("viewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("story_id", "viewer_id"),
    )
    for table, columns in (
        ("one_time_pre_keys", ("user_id",)),
        ("stories", ("author_id", "created_at", "expires_at")),
        ("story_views", ("story_id", "viewer_id")),
    ):
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])


def downgrade():
    for table in ("story_views", "stories", "one_time_pre_keys", "user_key_bundles"):
        op.drop_table(table)
    op.drop_column("messages", "story_reply_preview")
    op.drop_column("messages", "encryption_metadata")
    op.drop_column("messages", "is_encrypted")
