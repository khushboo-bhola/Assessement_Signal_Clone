from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UTCDateTime, now, uid


class UserKeyBundle(Base):
    __tablename__ = "user_key_bundles"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    identity_public_key: Mapped[str] = mapped_column(Text)
    signing_public_key: Mapped[str] = mapped_column(Text)
    signed_pre_key: Mapped[str] = mapped_column(Text)
    signed_pre_key_signature: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class OneTimePreKey(Base):
    __tablename__ = "one_time_pre_keys"
    __table_args__ = (UniqueConstraint("user_id", "key_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    key_id: Mapped[str] = mapped_column(String(64))
    public_key: Mapped[str] = mapped_column(Text)
    consumed: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
