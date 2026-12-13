from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UTCDateTime, now, uid


class CallLog(Base):
    __tablename__ = "call_logs"
    __table_args__ = (
        CheckConstraint("call_type IN ('voice','video')", name="ck_call_logs_type"),
        CheckConstraint(
            "status IN ('ringing','connected','completed','missed','declined','canceled','busy')"
        ),
        CheckConstraint("caller_id != callee_id"),
        CheckConstraint(
            "(is_group AND callee_id IS NULL) OR (NOT is_group AND callee_id IS NOT NULL)",
            name="ck_call_logs_scope",
        ),
        CheckConstraint("duration_seconds >= 0"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    caller_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    callee_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    is_group: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )
    call_type: Mapped[str] = mapped_column(
        String(10), default="voice", server_default="voice"
    )
    status: Mapped[str] = mapped_column(String(10))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    answered_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duration_seconds: Mapped[int] = mapped_column(default=0, server_default="0")


class CallParticipant(Base):
    __tablename__ = "call_participants"
    __table_args__ = (CheckConstraint("status IN ('joined','left','declined')"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    call_id: Mapped[str] = mapped_column(
        ForeignKey("call_logs.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    left_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    status: Mapped[str] = mapped_column(String(10))
