from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.repositories.messages import get_message, list_history
from app.services.chat import member_or_403, message_dict
from app.services.message_state import message_details


def get_history(
    db: Session, conversation_id: str, user_id: str, before_id: str | None
) -> list[dict]:
    member_or_403(db, conversation_id, user_id)
    cursor = get_message(db, before_id) if before_id else None
    if before_id and (cursor is None or cursor.conversation_id != conversation_id):
        raise HTTPException(400, "Invalid history cursor")

    rows = list_history(db, conversation_id, cursor)
    details = message_details(db, rows.messages)
    return [
        message_dict(
            db,
            message,
            rows.receipts_by_message.get(message.id, []),
            rows.attachments_by_message.get(message.id, []),
            details[message.id],
        )
        for message in rows.messages
    ]
