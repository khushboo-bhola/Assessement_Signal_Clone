from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UTCDateTime, now, uid


class Story(Base):
    __tablename__ = "stories"
    __table_args__ = (
        CheckConstraint("story_type IN ('text', 'image', 'video')"),
        CheckConstraint("privacy_mode IN ('contacts', 'except', 'only')"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    author_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    story_type: Mapped[str] = mapped_column(String(10))
    text_content: Mapped[str | None] = mapped_column(Text)
    background_style: Mapped[str | None] = mapped_column(String(64))
    font_style: Mapped[str] = mapped_column(String(32), default="sans")
    storage_key: Mapped[str | None] = mapped_column(String(255))
    mime_type: Mapped[str | None] = mapped_column(String(100))
    privacy_mode: Mapped[str] = mapped_column(String(20), default="contacts")
    target_user_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)


class StoryView(Base):
    __tablename__ = "story_views"
    __table_args__ = (UniqueConstraint("story_id", "viewer_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    story_id: Mapped[str] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), index=True
    )
    viewer_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    viewed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
