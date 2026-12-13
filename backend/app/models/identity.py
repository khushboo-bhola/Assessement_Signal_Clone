from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UTCDateTime, now, uid


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    phone_number: Mapped[str | None] = mapped_column(
        String(16), index=True, unique=True
    )
    demo_phone_number: Mapped[str | None] = mapped_column(
        String(16), index=True, unique=True
    )
    verified_email: Mapped[str | None] = mapped_column(
        String(100), index=True, unique=True
    )
    auth_kind: Mapped[str] = mapped_column(
        String(10), default="password", server_default="password"
    )
    pin_hash: Mapped[str | None] = mapped_column(String(256))
    token_version: Mapped[int] = mapped_column(default=1, server_default="1")
    password_hash: Mapped[str] = mapped_column(String(256))
    username: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(60))
    avatar_color: Mapped[str] = mapped_column(String(7), default="#2C6BED")
    avatar_initials: Mapped[str] = mapped_column(String(4))
    bio: Mapped[str] = mapped_column(String(200), default="")
    is_online: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("owner_id", "contact_user_id"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    contact_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    nickname: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
