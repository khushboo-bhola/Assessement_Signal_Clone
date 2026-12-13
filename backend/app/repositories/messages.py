from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Message, MessageAttachment, MessageReceipt, now


@dataclass(slots=True)
class MessageHistoryRows:
    messages: list[Message]
    receipts_by_message: dict[str, list[str]]
    attachments_by_message: dict[str, list[MessageAttachment]]


def get_message(db: Session, message_id: str) -> Message | None:
    return db.get(Message, message_id)


def list_history(
    db: Session, conversation_id: str, before: Message | None, limit: int = 200
) -> MessageHistoryRows:
    query = select(Message).where(
        Message.conversation_id == conversation_id,
        (Message.expires_at.is_(None)) | (Message.expires_at > now()),
    )
    if before is not None:
        query = query.where(
            (Message.created_at < before.created_at)
            | ((Message.created_at == before.created_at) & (Message.id < before.id))
        )
    messages = list(
        db.scalars(
            query.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit)
        ).all()
    )
    messages.reverse()
    message_ids = [message.id for message in messages]
    receipts: dict[str, list[str]] = {}
    attachments: dict[str, list[MessageAttachment]] = {}
    if message_ids:
        for receipt in db.scalars(
            select(MessageReceipt).where(MessageReceipt.message_id.in_(message_ids))
        ).all():
            receipts.setdefault(receipt.message_id, []).append(receipt.status)
        for attachment in db.scalars(
            select(MessageAttachment).where(
                MessageAttachment.message_id.in_(message_ids)
            )
        ).all():
            attachments.setdefault(attachment.message_id, []).append(attachment)
    return MessageHistoryRows(messages, receipts, attachments)
